"""Google Drive upload engine using OAuth tokens or service accounts."""
import asyncio
import configparser
import os
import re
import shutil
import time

from google.oauth2.credentials import Credentials
from google.oauth2 import service_account
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

from bot.core.config_manager import ZxConfig
from bot.helper.common.utils import format_size, format_time
from bot.helper.downloaders.gdrive_downloader import pick_token
from bot.helper.files.user_files import GLOBAL_ACCOUNTS_DIR, USER_FILES_DIR


_FOLDER = "application/vnd.google-apps.folder"


class DriveCredentialsMissing(RuntimeError):
    pass


def _rclone_config(uid: int):
    candidates = (
        os.path.join(USER_FILES_DIR, str(uid), "rclone.conf"),
        os.path.abspath("rclone.conf"),
    )
    return next((path for path in candidates if os.path.isfile(path)), None)


def _rclone_remote(config_path: str) -> tuple[str, str]:
    config = configparser.RawConfigParser()
    config.read(config_path, encoding="utf-8")
    remotes = config.sections()
    if not remotes:
        raise RuntimeError("The uploaded rclone.conf has no configured remotes.")
    configured = str(ZxConfig.RCLONE_DEST or "").strip()
    if configured and ":" not in configured:
        configured += ":"
    remote = configured.split(":", 1)[0] if ":" in configured else remotes[0]
    if remote not in remotes:
        raise RuntimeError(f"RCLONE_DEST remote '{remote}' is not in rclone.conf.")
    return remote, configured


async def _rclone_upload(paths, *, uid, user_data, reporter, destination_name):
    binary = shutil.which("rclone")
    config_path = _rclone_config(uid)
    if not binary or not config_path:
        raise DriveCredentialsMissing(
            "Google Drive upload requires an OAuth token or service-account access, "
            "or both the rclone executable and an authenticated rclone.conf. "
            "A GDrive folder ID only selects the destination; it cannot authenticate uploads."
        )
    remote, configured = _rclone_remote(config_path)
    config = configparser.RawConfigParser()
    config.read(config_path, encoding="utf-8")
    if config.get(remote, "type", fallback="").lower() != "drive":
        raise RuntimeError("The rclone.conf remote selected for mirroring must use the Drive backend.")

    folder_name = os.path.basename(
        str(destination_name or os.path.basename(os.path.abspath(paths[0])) or "ZxZone Upload")
        .replace("\\", "/")
    )
    folder_name = re.sub(r"[<>:\"|?*]", "_", folder_name).strip(". ") or "ZxZone Upload"
    if configured:
        target = f"{configured.rstrip('/')}\\{folder_name}"
        target = target.replace("\\", "/")
    else:
        target = f"{remote}:{folder_name}"
    folder_id = str(
        user_data.get("gdrive_id") or ZxConfig.GDRIVE_ID or ZxConfig.CLOUD_FOLDER_ID or ""
    ).strip()
    base_args = ["--config", config_path]
    if folder_id:
        base_args += ["--drive-root-folder-id", folder_id]

    async def run(*args):
        process = await asyncio.create_subprocess_exec(
            binary, *base_args, *args,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            stdout, stderr = await process.communicate()
        except asyncio.CancelledError:
            if process.returncode is None:
                process.kill()
            await process.wait()
            raise
        if process.returncode:
            error = stderr.decode(errors="replace").strip()
            raise RuntimeError(error[-500:] or "rclone upload failed.")
        return stdout.decode(errors="replace").strip()

    files = []
    for path in paths:
        if os.path.isdir(path):
            files.extend(
                (os.path.join(root, name), os.path.relpath(os.path.join(root, name), path))
                for root, _, names in os.walk(path)
                for name in names
            )
        elif os.path.isfile(path):
            files.append((path, os.path.basename(path)))
    if not files:
        raise RuntimeError("There are no files to upload to Google Drive.")

    total = sum(os.path.getsize(path) for path, _ in files)
    if reporter:
        reporter.task["engine"] = "rclone"
        await reporter.update("Uploading to GDrive", 0, total)
    await run("mkdir", target)
    done = 0
    started = time.monotonic()
    for path, relative in files:
        if reporter and reporter.cancelled:
            raise asyncio.CancelledError
        destination = f"{target.rstrip('/')}/{relative.replace(os.sep, '/')}"
        await run("copyto", path, destination)
        done += os.path.getsize(path)
        if reporter:
            await reporter.update("Uploading to GDrive", done, total)
            elapsed = max(time.monotonic() - started, 0.01)
            reporter.task.update(
                engine="rclone",
                speed=format_size(done / elapsed),
                eta=format_time((total - done) / (done / elapsed) if done else 0),
            )
    link = await run("link", target)
    if not link.startswith(("http://", "https://")):
        raise RuntimeError("rclone uploaded the files but did not return a shareable Drive link.")
    return [{"webViewLink": link}], ""


def _folder_id(uid: int, user_data: dict) -> str:
    return str(user_data.get("gdrive_id") or ZxConfig.GDRIVE_ID or ZxConfig.CLOUD_FOLDER_ID or "root").strip()


def _build_service(uid: int, user_data: dict):
    credentials = None
    if os.path.isdir(GLOBAL_ACCOUNTS_DIR):
        json_files = [
            os.path.join(root, name)
            for root, _, names in os.walk(GLOBAL_ACCOUNTS_DIR)
            for name in names
            if name.lower().endswith(".json")
        ]
        if json_files:
            credentials = service_account.Credentials.from_service_account_file(
                json_files[0], scopes=["https://www.googleapis.com/auth/drive"]
            )
    if credentials is None:
        credentials = pick_token(uid)
    if credentials is None:
        raise DriveCredentialsMissing(
            "Google Drive upload needs an OAuth token or service-account access. "
            "A GDrive folder ID only selects the destination; it cannot authenticate uploads."
        )
    return build("drive", "v3", credentials=credentials, cache_discovery=False)


def _execute(request):
    return request.execute(num_retries=3)


async def _mkdir(service, name: str, parent: str) -> str:
    request = service.files().create(
        body={"name": name, "mimeType": _FOLDER, "parents": [parent]},
        fields="id",
        supportsAllDrives=True,
    )
    return (await asyncio.to_thread(_execute, request))["id"]


async def upload_to_gdrive(
    paths: list[str],
    *,
    uid: int,
    user_data: dict,
    reporter=None,
    destination_name: str = "",
) -> tuple[list[dict], str]:
    """Upload files/folders and return Drive metadata plus the destination folder id."""
    try:
        service = await asyncio.to_thread(_build_service, uid, user_data)
    except DriveCredentialsMissing:
        return await _rclone_upload(
            paths, uid=uid, user_data=user_data, reporter=reporter,
            destination_name=destination_name,
        )
    parent = _folder_id(uid, user_data)
    if len(paths) > 1 or os.path.isdir(paths[0]):
        parent_name = destination_name or os.path.basename(os.path.abspath(paths[0])) or "ZxZone Upload"
        parent = await _mkdir(service, parent_name, parent)

    uploaded = []
    total = sum(
        os.path.getsize(path) if os.path.isfile(path)
        else sum(os.path.getsize(os.path.join(root, name)) for root, _, names in os.walk(path) for name in names)
        for path in paths
    )
    done = 0
    started = time.monotonic()

    async def upload_file(local_path: str, folder_id: str):
        nonlocal done
        name = os.path.basename(local_path)
        media = MediaFileUpload(local_path, mimetype=None, resumable=True, chunksize=8 * 1024 * 1024)
        request = service.files().create(
            body={"name": name, "parents": [folder_id]},
            media_body=media,
            fields="id,name,webViewLink",
            supportsAllDrives=True,
        )
        response = None
        while response is None:
            if reporter and reporter.cancelled:
                raise asyncio.CancelledError
            status, response = await asyncio.to_thread(request.next_chunk)
            current = status.resumable_progress if status else os.path.getsize(local_path)
            elapsed = max(time.monotonic() - started, 0.01)
            speed = max(0, (done + current) / elapsed)
            remaining = max(0, total - done - current)
            if reporter:
                await reporter.update(
                    "Uploading to GDrive",
                    done + current,
                    total,
                    percent_only=False,
                )
                reporter.task.update(
                    done_size=format_size(done + current),
                    total_size=format_size(total),
                    speed=format_size(speed),
                    eta=format_time(remaining / speed if speed else 0),
                    engine="GDrive API",
                    stage="Uploading",
                )
        done += os.path.getsize(local_path)
        uploaded.append(response)

    async def walk_directory(local_dir: str, folder_id: str):
        for root, dirs, files in os.walk(local_dir):
            for dirname in dirs:
                child_id = await _mkdir(service, dirname, folder_id)
                await walk_directory(os.path.join(root, dirname), child_id)
            for filename in files:
                await upload_file(os.path.join(root, filename), folder_id)
            dirs[:] = []

    for path in paths:
        if os.path.isdir(path):
            folder_id = await _mkdir(service, os.path.basename(path), parent)
            await walk_directory(path, folder_id)
        else:
            await upload_file(path, parent)

    return uploaded, parent
