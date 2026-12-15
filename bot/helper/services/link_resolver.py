"""Turn file-host page URLs into direct download URLs with the headers they need."""
import base64
import hashlib
import html
import os
import re
import time
from dataclasses import dataclass, field
from urllib.parse import parse_qs, urlparse

from bot.core.config_manager import ZxConfig

# Gofile's website token is computed from this exact string, so all requests share it.
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)


@dataclass
class RemoteFile:
    url: str
    name: str = ""  # exact name from the host's API; empty = use Content-Disposition
    size: int = 0
    headers: dict = field(default_factory=dict)
    rel_dir: str = ""


@dataclass
class Resolved:
    files: list
    folder: str = ""  # set when the link is a folder/album


class ResolveError(RuntimeError):
    pass


def _host_in(host: str, *domains: str) -> bool:
    return any(host == d or host.endswith("." + d) for d in domains)


def link_type(url: str) -> str:
    parsed = urlparse(url)
    host, path = (parsed.hostname or "").lower(), parsed.path
    if _host_in(host, "drive.google.com", "docs.google.com", "drive.usercontent.google.com"):
        return "gdrive"
    if _host_in(host, "mega.nz", "mega.co.nz"):
        return "mega"
    if _host_in(host, "pixeldrain.com", "pixeldrain.dev", "pixeldrain.net") or (
        host.startswith("pd.") and re.match(r"/(u|l|api/file)/", path)
    ):
        return "pixeldrain"
    if _host_in(host, "mediafire.com") and re.match(r"/(file|file_premium|folder)/", path):
        return "mediafire"
    if _host_in(host, "gofile.io") and path.startswith("/d/"):
        return "gofile"
    if _host_in(host, "vikingfile.com", "vik1ngfile.site") and path.startswith("/f/"):
        return "vikingfile"
    return "direct"


async def _get_json(session, url, method="GET", **kwargs) -> dict:
    async with session.request(method, url, **kwargs) as resp:
        try:
            return await resp.json(content_type=None)
        except ValueError:
            raise ResolveError(f"{urlparse(url).hostname} returned HTTP {resp.status}, not JSON.")


async def _pixeldrain(url, session, user_data) -> Resolved:
    match = re.search(r"/(u|l|api/file)/([A-Za-z0-9_-]+)", urlparse(url).path)
    if not match:
        raise ResolveError("Unsupported Pixeldrain link.")
    kind, file_id = match.groups()
    headers = {}
    if ZxConfig.PIXELDRAIN_API:
        auth = base64.b64encode(f":{ZxConfig.PIXELDRAIN_API}".encode()).decode()
        headers["Authorization"] = f"Basic {auth}"
    api = "https://pixeldrain.com/api"
    endpoint = f"{api}/list/{file_id}" if kind == "l" else f"{api}/file/{file_id}/info"
    info = await _get_json(session, endpoint, headers=headers)
    if not info or info.get("success") is False:
        raise ResolveError(f"Pixeldrain: {(info or {}).get('message', 'file not found')}")

    entries = info.get("files", []) if kind == "l" else [{**info, "id": file_id}]
    files = [
        RemoteFile(f"{api}/file/{e['id']}?download", e.get("name", ""), int(e.get("size", 0)), headers)
        for e in entries
    ]
    return Resolved(files, info.get("title") or file_id if kind == "l" else "")


async def _mediafire(url, session, user_data) -> Resolved:
    if "/folder/" in url:
        raise ResolveError("MediaFire folders are not supported. Send a file link.")
    async with session.get(url) as resp:
        if "mediafire.com/download" not in str(resp.url) and resp.content_disposition \
                and resp.content_disposition.type == "attachment":
            return Resolved([RemoteFile(url)])  # it redirected straight to the file
        if resp.status != 200:
            raise ResolveError(f"MediaFire returned HTTP {resp.status} (removed or blocked).")
        page = await resp.text(errors="replace")

    button = re.search(r"<a\b[^>]*id=\"downloadButton\"[^>]*>", page)
    link = ""
    if button:
        scrambled = re.search(r"data-scrambled-url=\"([^\"]+)\"", button.group(0))
        href = re.search(r"href=\"(https?://[^\"]+)\"", button.group(0))
        if scrambled:
            link = base64.b64decode(scrambled.group(1)).decode(errors="replace")
        elif href:
            link = href.group(1)
    if not link:
        found = re.search(r"https?://download\d*\.mediafire\.com/[^\"'\s<>]+", page)
        link = found.group(0) if found else ""
    if not link:
        raise ResolveError("MediaFire: no download link (file removed, private or captcha).")
    return Resolved([RemoteFile(html.unescape(link))])


def _gofile_headers(token: str) -> dict:
    salt = os.environ.get("GOFILE_WT_SALT", "12af056dacea0b")  # Gofile rotates this
    raw = f"{USER_AGENT}::en-US::{token}::{int(time.time()) // 14400}::{salt}"
    headers = {
        "User-Agent": USER_AGENT, "X-BL": "en-US",
        "X-Website-Token": hashlib.sha256(raw.encode()).hexdigest(),
        "Origin": "https://gofile.io", "Referer": "https://gofile.io/",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


async def _gofile(url, session, user_data) -> Resolved:
    content_id = urlparse(url).path.rstrip("/").split("/")[-1]
    password = parse_qs(urlparse(url).query).get("password", [""])[0]
    token = user_data.get("gofile_token") or ZxConfig.GOFILE_TOKEN
    if not token:
        data = await _get_json(
            session, "https://api.gofile.io/accounts", "POST", headers=_gofile_headers("")
        )
        if data.get("status") != "ok":
            raise ResolveError(f"Gofile guest account failed: {data.get('status')}")
        token = data["data"]["token"]

    files, seen = [], set()

    async def walk(cid, rel_dir, depth):
        if cid in seen or depth > 10 or len(seen) > 200:
            return ""
        seen.add(cid)
        params = {"cache": "true"}
        if password:
            params["password"] = hashlib.sha256(password.encode()).hexdigest()
        data = await _get_json(
            session, f"https://api.gofile.io/contents/{cid}",
            params=params, headers=_gofile_headers(token),
        )
        if data.get("status") != "ok":
            raise ResolveError(f"Gofile: {data.get('status', 'request failed')}")
        node = data["data"]
        if node.get("passwordStatus") not in (None, "passwordOk"):
            raise ResolveError("Gofile: password needed. Add ?password=... to the link.")
        children = [node] if node.get("type") != "folder" else list(node.get("children", {}).values())
        for child in children:
            if child.get("type") == "folder":
                await walk(child["id"], os.path.join(rel_dir, child["name"]), depth + 1)
            elif child.get("link"):
                files.append(RemoteFile(
                    child["link"], child.get("name", ""), int(child.get("size", 0)),
                    {"Cookie": f"accountToken={token}", "User-Agent": USER_AGENT,
                     "Referer": "https://gofile.io/"},
                    rel_dir,
                ))
        return node.get("name", cid) if node.get("type") == "folder" else ""

    folder = await walk(content_id, "", 0)
    if not files:
        raise ResolveError("Gofile: no downloadable files in this link.")
    single = len(files) == 1 and not files[0].rel_dir
    return Resolved(files, "" if single else folder or content_id)


async def _vikingfile(url, session, user_data) -> Resolved:
    async with session.get(url) as resp:
        if resp.status != 200:
            raise ResolveError(f"VikingFile returned HTTP {resp.status}.")
        page = await resp.text(errors="replace")
    found = re.search(r"https://(?:vikingfile\.com|vik1ngfile\.site)/d/[^\"'\s<>]+", page) or \
        re.search(r"id=\"download-link\"[^>]*href=\"(https?://[^\"]+)\"", page)
    if not found:
        raise ResolveError(
            "VikingFile protects this download with a captcha, which the bot cannot pass. "
            "Open the page in a browser and send the final /d/ download link."
        )
    return Resolved([RemoteFile(html.unescape(found.group(found.lastindex or 0)),
                                headers={"Referer": url})])


_RESOLVERS = {
    "pixeldrain": _pixeldrain, "mediafire": _mediafire,
    "gofile": _gofile, "vikingfile": _vikingfile,
}


async def resolve(url: str, session, user_data: dict) -> Resolved:
    """Google Drive and Mega have their own downloaders and are not handled here."""
    resolver = _RESOLVERS.get(link_type(url))
    return await resolver(url, session, user_data) if resolver else Resolved([RemoteFile(url)])
