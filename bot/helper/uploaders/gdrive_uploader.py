"""Google Drive upload engine using OAuth tokens or service accounts."""
import asyncio
import os
import shutil
import time

from google.oauth2.credentials import Credentials
from google.oauth2 import service_account
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

from bot.core.config_manager import ZxConfig
from bot.helper.common.utils import format_size, format_time
from bot.helper.downloaders.gdrive_downloader import pick_token
from bot.helper.files.user_files import GLOBAL_ACCOUNTS_DIR


_FOLDER = "application/vnd.google-apps.folder"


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
        raise RuntimeError(
            "Google Drive is not configured. Set token.pickle or gdrive_id in /usetting."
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
    service = await asyncio.to_thread(_build_service, uid, user_data)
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
