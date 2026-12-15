"""Google Drive: API with token.pickle, public links without one."""
import asyncio
import io
import os
import pickle
import re
from datetime import datetime
from urllib.parse import parse_qs, urlparse

from google.auth.exceptions import RefreshError
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaIoBaseDownload

from bot import LOGGER
from bot.helper.downloaders.http_downloader import (
    NotAFileError, download_files, safe_join, unique_path,
)
from bot.helper.file_naming import sanitize_filename
from bot.helper.link_resolver import RemoteFile, Resolved
from bot.helper.user_files import GLOBAL_TOKEN, ROOT_TOKEN, user_token_path

_FOLDER = "application/vnd.google-apps.folder"
_SHORTCUT = "application/vnd.google-apps.shortcut"
_OFFICE = "application/vnd.openxmlformats-officedocument."
_EXPORTS = {
    "application/vnd.google-apps.document": (_OFFICE + "wordprocessingml.document", ".docx"),
    "application/vnd.google-apps.spreadsheet": (_OFFICE + "spreadsheetml.sheet", ".xlsx"),
    "application/vnd.google-apps.presentation": (_OFFICE + "presentationml.presentation", ".pptx"),
    "application/vnd.google-apps.drawing": ("image/png", ".png"),
}
_MAX_ITEMS = 10000


# ---------------------------------------------------------------- token.pickle
# Unpickling can run arbitrary code, and any authorized user can upload a token.
# So nothing from the file is ever executed: Google classes are replaced by inert
# stubs, everything else is refused, and fresh Credentials are built from the data.
class _Stub:
    def __new__(cls, *args, **kwargs):
        return object.__new__(cls)

    def __init__(self, *args, **kwargs):
        self.state = {}

    def __setstate__(self, state):
        self.state = state


class _TupleStub(tuple):
    """Stands in for namedtuples, which pickle their fields as separate arguments."""

    def __new__(cls, *args):
        return tuple.__new__(cls, args[0] if len(args) == 1 and isinstance(args[0], tuple) else args)

    def __setstate__(self, state):
        pass


_SAFE_GLOBALS = {
    ("datetime", "datetime"), ("datetime", "timedelta"), ("datetime", "timezone"),
    ("_codecs", "encode"), ("copy_reg", "_reconstructor"), ("copyreg", "_reconstructor"),
    ("__builtin__", "object"), ("builtins", "object"),
    ("__builtin__", "tuple"), ("builtins", "tuple"),
}


class _TokenUnpickler(pickle.Unpickler):
    def find_class(self, module, name):
        if (module, name) in _SAFE_GLOBALS:
            return super().find_class(module, name)
        if module.startswith(("google.auth.", "google.oauth2.")):
            return _TupleStub if name.endswith("Data") else type(name, (_Stub,), {})
        raise pickle.UnpicklingError(f"Blocked object in token file: {module}.{name}")


def load_token(path: str) -> Credentials:
    try:
        if os.path.getsize(path) > 64 * 1024:
            raise ValueError("file is too large")
        with open(path, "rb") as file:
            loaded = _TokenUnpickler(io.BytesIO(file.read())).load()
        if type(loaded).__name__ != "Credentials":
            raise ValueError("not a user OAuth token")
        state = loaded.state
        expiry = state.get("expiry")
        creds = Credentials(
            token=state.get("token"),
            refresh_token=state.get("_refresh_token"),
            client_id=state.get("_client_id"),
            client_secret=state.get("_client_secret"),
            token_uri="https://oauth2.googleapis.com/token",  # never trust the file's URL
        )
        creds.expiry = expiry if isinstance(expiry, datetime) else None
        if not creds.refresh_token and not creds.token:
            raise ValueError("no token inside")
        return creds
    except Exception as e:
        raise RuntimeError(f"Invalid token.pickle: {e}") from None


def pick_token(uid: int):
    """The user's own token first, then the owner's. A broken user token is an error."""
    for path, fix in ((user_token_path(uid), "Upload it again in /usetting."),
                      (GLOBAL_TOKEN, "The owner must upload it again in /bsetting."),
                      (ROOT_TOKEN, "The owner must replace token.pickle on the server.")):
        if os.path.isfile(path):
            try:
                return load_token(path)
            except RuntimeError as e:
                raise RuntimeError(f"{e}. {fix}") from None
    return None


# ------------------------------------------------------------------ links
def parse_drive_url(url: str):
    """Return (file_id, resource_key, kind)."""
    parsed = urlparse(url)
    query = parse_qs(parsed.query)
    match = re.search(r"/(folders|file/d|document/d|spreadsheets/d|presentation/d)/([\w-]+)", parsed.path)
    if match:
        kind, file_id = match.group(1).split("/")[0], match.group(2)
    else:
        kind, file_id = "unknown", query.get("id", [""])[0]
    if not re.fullmatch(r"[\w-]+", file_id):
        raise RuntimeError("Could not find a file or folder ID in this Google Drive link.")
    return file_id, query.get("resourcekey", [""])[0], kind


# ------------------------------------------------------------------ API
def _execute(request, file_id="", key=""):
    if key:
        request.headers["X-Goog-Drive-Resource-Keys"] = f"{file_id}/{key}"
    return request.execute(num_retries=3)


def _metadata(service, file_id, key=""):
    return _execute(service.files().get(
        fileId=file_id, supportsAllDrives=True,
        fields="id,name,mimeType,size,shortcutDetails",
    ), file_id, key)


async def _collect(service, meta, reporter):
    """Flatten a file or folder into [(metadata, relative_folder)]."""
    items, visited = [], set()

    async def walk(node, rel_dir):
        if reporter.cancelled:
            raise asyncio.CancelledError
        if node["mimeType"] == _SHORTCUT:
            node = await asyncio.to_thread(_metadata, service, node["shortcutDetails"]["targetId"])
        if node["mimeType"] != _FOLDER:
            if not node["mimeType"].startswith("application/vnd.google-apps.") or node["mimeType"] in _EXPORTS:
                items.append((node, rel_dir))
            return
        if node["id"] in visited:  # shortcut loops
            return
        visited.add(node["id"])
        page = None
        while True:
            request = service.files().list(
                q=f"'{node['id']}' in parents and trashed=false", pageSize=1000, pageToken=page,
                supportsAllDrives=True, includeItemsFromAllDrives=True,
                fields="nextPageToken,files(id,name,mimeType,size,shortcutDetails)",
            )
            response = await asyncio.to_thread(_execute, request)
            for child in response.get("files", []):
                is_folder = child["mimeType"] == _FOLDER
                await walk(child, os.path.join(rel_dir, sanitize_filename(child["name"])) if is_folder else rel_dir)
                if len(items) > _MAX_ITEMS:
                    raise RuntimeError(f"Folder has more than {_MAX_ITEMS} files.")
            page = response.get("nextPageToken")
            if not page:
                return

    await walk(meta, "")
    return items


async def _api_download(creds, file_id, key, dest, reporter, check_size) -> str:
    service = await asyncio.to_thread(build, "drive", "v3", credentials=creds, cache_discovery=False)
    meta = await asyncio.to_thread(_metadata, service, file_id, key)
    is_folder = meta["mimeType"] == _FOLDER
    name = sanitize_filename(meta["name"], file_id)
    reporter.task["file_name"] = name
    items = await _collect(service, meta, reporter)
    if not items:
        raise RuntimeError("Nothing downloadable in this Drive link.")
    total = sum(int(item.get("size", 0)) for item, _ in items)
    check_size(total)

    root = os.path.join(dest, name) if is_folder else dest
    os.makedirs(root, exist_ok=True)
    done, path = 0, ""
    for item, rel_dir in items:
        export = _EXPORTS.get(item["mimeType"])
        filename = sanitize_filename(item["name"], item["id"])
        if export and not filename.lower().endswith(export[1]):
            filename += export[1]
        folder = safe_join(root, rel_dir)
        os.makedirs(folder, exist_ok=True)
        path = unique_path(folder, filename)
        if export:
            request = service.files().export_media(fileId=item["id"], mimeType=export[0])
        else:
            request = service.files().get_media(fileId=item["id"], supportsAllDrives=True)
        if key and item["id"] == file_id:
            request.headers["X-Goog-Drive-Resource-Keys"] = f"{file_id}/{key}"

        with open(path, "wb") as file:
            if export or int(item.get("size", 0)):  # empty files need no request
                downloader = MediaIoBaseDownload(file, request, chunksize=8 * 1024 * 1024)
                finished = False
                while not finished:
                    if reporter.cancelled:
                        raise asyncio.CancelledError
                    status, finished = await asyncio.to_thread(downloader.next_chunk, num_retries=3)
                    current = done + (status.resumable_progress if status else 0)
                    await reporter.update("Downloading", min(current, total or current), total, engine="GDrive API")
        done += os.path.getsize(path)
    check_size(done)
    return root if is_folder else path


# ------------------------------------------------------------------ public
def _public_url(file_id: str, key: str, kind: str) -> str:
    exports = {"document": "docx", "spreadsheets": "xlsx", "presentation": "pptx"}
    if kind in exports:
        return f"https://docs.google.com/{kind}/d/{file_id}/export?format={exports[kind]}"
    url = f"https://drive.usercontent.google.com/download?id={file_id}&export=download&confirm=t"
    return url + (f"&resourcekey={key}" if key else "")


async def _public_folder(file_id, dest, session, reporter, check_size) -> str:
    import gdown  # only used to list public folders

    entries = await asyncio.to_thread(
        gdown.download_folder, id=file_id, skip_download=True, quiet=True, use_cookies=False
    )
    if not entries:
        raise RuntimeError("Public folder is empty or not accessible.")
    files = [
        RemoteFile(_public_url(e.id, "", "file"), os.path.basename(e.path), rel_dir=os.path.dirname(e.path))
        for e in entries
    ]
    return await download_files(
        Resolved(files, f"drive_{file_id}"), dest, session, reporter, check_size, engine="GDrive"
    )


async def _public_download(file_id, key, kind, dest, session, reporter, check_size) -> str:
    try:
        if kind == "folders":
            return await _public_folder(file_id, dest, session, reporter, check_size)
        try:
            return await download_files(
                Resolved([RemoteFile(_public_url(file_id, key, kind))]), dest, session,
                reporter, check_size, engine="GDrive", fallback=f"drive_{file_id}",
            )
        except NotAFileError:
            if kind != "unknown":
                raise
            return await _public_folder(file_id, dest, session, reporter, check_size)
    except NotAFileError:
        raise RuntimeError(
            "Drive file is private or over its download quota. Add a token.pickle in /usetting."
        ) from None
    except Exception as e:
        if type(e).__module__.startswith("gdown"):
            raise RuntimeError(f"Public Drive folder failed: {str(e)[:300]}") from None
        raise


async def download_gdrive(url, dest, uid, session, reporter, check_size) -> str:
    file_id, key, kind = parse_drive_url(url)
    creds = pick_token(uid)
    if not creds:
        return await _public_download(file_id, key, kind, dest, session, reporter, check_size)
    try:
        return await _api_download(creds, file_id, key, dest, reporter, check_size)
    except RefreshError:
        raise RuntimeError("token.pickle is expired or revoked. Upload a new one.") from None
    except HttpError as e:
        if e.resp.status != 404:
            raise RuntimeError(f"Google Drive API {e.resp.status}: {e.reason}") from None
        LOGGER.info(f"Token cannot see {file_id}; trying it as a public link")
        return await _public_download(file_id, key, kind, dest, session, reporter, check_size)
