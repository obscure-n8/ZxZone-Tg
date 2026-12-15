"""HTTP upload adapters for the Cloud Link Generator."""
import asyncio
import json
import os
import time
from urllib.parse import quote

import aiohttp
from aiohttp import payload

from bot.helper.common.utils import format_size, format_time
from bot.helper.security.secret_store import decrypt_secret


_HOSTS = {
    "gofile": "Gofile",
    "pixeldrain": "PixelDrain",
    "buzzheavier": "BuzzHeavier",
    "devuploads": "DevUploads",
    "vikingfile": "VikingFile",
    "streamwish": "StreamWish",
}


class _ProgressFilePayload(payload.Payload):
    def __init__(self, path, progress, **kwargs):
        self.path = path
        self.progress = progress
        super().__init__(path, filename=os.path.basename(path), **kwargs)
        self._size = os.path.getsize(path)

    async def write(self, writer):
        sent = 0
        with open(self.path, "rb") as stream:
            while True:
                chunk = await asyncio.to_thread(stream.read, 1024 * 512)
                if not chunk:
                    break
                await writer.write(chunk)
                sent += len(chunk)
                await self.progress(sent)


async def _json_response(response):
    body = await response.text()
    try:
        data = json.loads(body)
    except ValueError:
        data = {}
    if response.status >= 400:
        reason = data.get("message") or data.get("msg") or body[:250] or response.reason
        raise RuntimeError(f"HTTP {response.status}: {reason}")
    return data


async def _multipart(session, url, fields, path, progress, *, headers=None):
    form = aiohttp.MultipartWriter("form-data")
    for key, value in fields.items():
        part = form.append(str(value))
        part.set_content_disposition("form-data", name=key)
    file_payload = _ProgressFilePayload(path, progress)
    file_part = form.append_payload(file_payload)
    file_part.set_content_disposition(
        "form-data", name="file", filename=os.path.basename(path)
    )
    async with session.post(url, data=form, headers=headers) as response:
        return await _json_response(response)


async def _gofile(session, path, credential, folder, progress):
    async with session.get("https://api.gofile.io/servers") as response:
        data = await _json_response(response)
    servers = data.get("data", {}).get("servers", [])
    if not servers:
        raise RuntimeError("Gofile did not return an upload server.")
    server = servers[0].get("name")
    if not server:
        raise RuntimeError("Gofile upload server response was incomplete.")
    url = f"https://{server}.gofile.io/contents"
    fields = {}
    if credential:
        fields["token"] = credential
    if folder:
        fields["folderId"] = folder
    result = await _multipart(session, url, fields, path, progress)
    data = result.get("data", {})
    link = data.get("downloadPage") or data.get("url")
    if not link and data.get("code"):
        link = f"https://gofile.io/d/{data['code']}"
    if not link:
        raise RuntimeError(result.get("message") or "Gofile upload response has no link.")
    return link


async def _pixeldrain(session, path, credential, progress):
    url = "https://pixeldrain.com/api/file/" + quote(os.path.basename(path), safe="")
    auth = aiohttp.BasicAuth("", credential)
    headers = {"Content-Type": "application/octet-stream"}
    async with session.put(url, data=_ProgressFilePayload(path, progress), auth=auth, headers=headers) as response:
        data = await _json_response(response)
    file_id = data.get("id")
    if not file_id:
        raise RuntimeError(data.get("message") or "PixelDrain upload response has no file ID.")
    return f"https://pixeldrain.com/u/{file_id}"


async def _devuploads(session, path, credential, progress):
    base = "https://devuploads.com/api"
    async with session.get(f"{base}/upload/server", params={"key": credential}) as response:
        data = await _json_response(response)
    server = data.get("result")
    if not server:
        raise RuntimeError(data.get("msg") or "DevUploads did not return an upload server.")
    result = await _multipart(session, server, {"sess_id": credential}, path, progress)
    record = result.get("result", result)
    link = record.get("url") or record.get("link")
    code = record.get("filecode") or record.get("file_code")
    if not link and code:
        link = f"https://devuploads.com/{code}"
    if not link:
        raise RuntimeError(result.get("msg") or "DevUploads upload response has no file link.")
    return link


async def _vikingfile(session, path, credential, progress):
    async with session.get("https://vikingfile.com/api/get-server") as response:
        data = await _json_response(response)
    server = data.get("server")
    if not server:
        raise RuntimeError("VikingFile did not return an upload server.")
    result = await _multipart(session, server, {"user": credential}, path, progress)
    link = result.get("url")
    if not link and result.get("hash"):
        link = f"https://vikingfile.com/f/{result['hash']}"
    if not link:
        raise RuntimeError(result.get("error") or "VikingFile upload response has no link.")
    return link


async def _streamwish(session, path, credential, progress):
    base = "https://api.streamwish.com/api/v2"
    async with session.get(f"{base}/upload/server", params={"key": credential}) as response:
        data = await _json_response(response)
    server = data.get("result") or data.get("server")
    if not server:
        raise RuntimeError(data.get("msg") or "StreamWish did not return an upload server.")
    result = await _multipart(session, server, {}, path, progress)
    record = result.get("result", result)
    link = record.get("url") or record.get("link")
    code = record.get("filecode") or record.get("file_code")
    if not link and code:
        link = f"https://streamwish.to/{code}"
    if not link:
        raise RuntimeError(result.get("msg") or "StreamWish upload response has no file link.")
    return link


async def _buzzheavier(session, path, credential, progress):
    url = f"https://w.buzzheavier.com/{quote(os.path.basename(path), safe='')}"
    headers = {"Authorization": f"Bearer {credential}"}
    async with session.put(url, data=_ProgressFilePayload(path, progress), headers=headers) as response:
        data = await _json_response(response)
    link = data.get("url") or data.get("link")
    file_id = data.get("id") or data.get("file_id")
    if not link and file_id:
        link = f"https://buzzheavier.com/{file_id}"
    if not link:
        raise RuntimeError(data.get("message") or "BuzzHeavier upload response has no link.")
    return link


_UPLOADERS = {
    "gofile": _gofile,
    "pixeldrain": _pixeldrain,
    "buzzheavier": _buzzheavier,
    "devuploads": _devuploads,
    "vikingfile": _vikingfile,
    "streamwish": _streamwish,
}


async def upload_files_to_hosts(paths, *, uid, user_data, reporter):
    """Upload files sequentially to each enabled host and retain per-host errors."""
    hosts = [
        key for key in _HOSTS
        if user_data.get(f"clink_{key}_enabled")
        and user_data.get(f"clink_{key}_credential")
    ]
    if not hosts:
        raise RuntimeError("No enabled Cloud Link hosts with credentials. Open /usetting → Tools (Convert).")

    files = []
    for path in paths:
        if os.path.isdir(path):
            files.extend(os.path.join(root, name) for root, _, names in os.walk(path) for name in names)
        else:
            files.append(path)
    if not files:
        raise RuntimeError("There are no files to upload.")

    total = sum(os.path.getsize(path) for path in files) * len(hosts)
    done = 0
    started = time.monotonic()
    outcomes = []
    timeout = aiohttp.ClientTimeout(total=None, connect=30, sock_read=300)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        for host in hosts:
            for path in files:
                host_name = _HOSTS[host]
                file_size = os.path.getsize(path)
                last = [0]

                async def progress(current, *, name=host_name, size=file_size, file_path=path):
                    nonlocal done
                    now = time.monotonic()
                    current_done = done + current
                    elapsed = max(now - started, 0.01)
                    speed = current_done / elapsed
                    remaining = max(total - current_done, 0)
                    reporter.task.update(
                        file_name=os.path.basename(file_path),
                        stage=f"Uploading to {name}",
                        pct=current_done * 100 / total if total else 0,
                        done_size=format_size(current_done),
                        total_size=format_size(total),
                        speed=format_size(speed),
                        eta=format_time(remaining / speed if speed else 0),
                    )
                    if current - last[0] >= 1024 * 1024 or current == size:
                        last[0] = current
                        await reporter.update(f"Uploading to {name}", current_done, total)

                try:
                    link = await _UPLOADERS[host](
                        session,
                        path,
                        decrypt_secret(user_data[f"clink_{host}_credential"]),
                        user_data.get("clink_gofile_folder", "") if host == "gofile" else "",
                        progress,
                    ) if host == "gofile" else await _UPLOADERS[host](
                        session, path,
                        decrypt_secret(user_data[f"clink_{host}_credential"]),
                        progress,
                    )
                    outcomes.append((host_name, link, ""))
                except Exception as exc:
                    outcomes.append((host_name, "", str(exc)[:300]))
                finally:
                    done += file_size

    return outcomes, sum(os.path.getsize(path) for path in files)
