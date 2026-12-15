"""Split files if needed and upload them to Telegram as media or documents."""
import asyncio
import os

from wzgram import StopTransmission
from wzgram.errors import FloodWait

from bot import LOGGER
from bot.core.config_manager import ZxConfig
from bot.core.zx_client import ZxClient
from bot.helper.files.media_utils import (
    is_audio, is_video, get_media_info, take_thumbnail, split_file, split_video_media,
)
from bot.helper.files.split_limits import split_size
from bot.helper.uploaders.upload_utils import make_upload_reply_anchor, safe_name, send_with_optional_reply
from bot.modules.user_settings import THUMB_DIR

_PHOTO_EXTS = (".jpg", ".jpeg", ".png")
_PHOTO_LIMIT = 10 * 1024 * 1024


def get_uploader():
    return ZxClient.user if (ZxConfig.USER_TRANSMISSION and ZxClient.user) else ZxClient.bot


def target_chat_for(message, user_data: dict) -> int:
    uid = message.from_user.id if message.from_user else 0
    destination = str(user_data.get("leech_dest", "Current Chat"))
    if ZxConfig.BOT_PM and uid:
        return uid
    if destination.lstrip("-").isdigit():
        return int(destination)
    if str(ZxConfig.EL_CHANNEL).lstrip("-").isdigit():
        return int(ZxConfig.EL_CHANNEL)
    return message.chat.id


async def _user_thumb(uid: int, user_data: dict):
    path = os.path.join(THUMB_DIR, f"{uid}.jpg")
    if os.path.exists(path):
        return path
    # The local copy is lost on redeploy; restore it from the saved file_id.
    file_id = user_data.get("thumb_file_id")
    if file_id:
        try:
            await ZxClient.bot.download_media(file_id, file_name=os.path.abspath(path))
        except Exception as e:
            LOGGER.warning(f"Could not restore thumbnail for {uid}: {e}")
    return path if os.path.exists(path) else None


async def _send(uploader, method: str, **kwargs):
    for attempt in range(3):
        try:
            sent = await send_with_optional_reply(uploader, method, **kwargs)
            break
        except FloodWait as e:
            if attempt == 2:
                raise
            await asyncio.sleep(int(e.value) + 1)
    if sent is None:  # wzgram returns None after StopTransmission
        raise asyncio.CancelledError
    return sent


async def upload_files(files, *, message, user_data, reporter, work_dir, source_kind=None) -> int:
    """Upload every file and return the number of bytes sent.

    source_kind keeps voice notes and GIFs in their original Telegram form.
    """
    uploader = get_uploader()
    target = target_chat_for(message, user_data)
    limit = split_size(user_data, None, uploader)
    equal_splits = user_data.get("equal_splits", ZxConfig.EQUAL_PARTS)
    as_media = user_data.get("upload_as_media", ZxConfig.UPLOAD_AS_MEDIA)
    uid = message.from_user.id if message.from_user else 0
    custom_thumb = await _user_thumb(uid, user_data)

    files = [path for path in files if os.path.getsize(path) > 0]  # Telegram rejects 0 B
    if not files:
        raise RuntimeError("There are no non-empty files to upload.")

    source = message.reply_to_message or message
    reply_id = await make_upload_reply_anchor(source, uploader, target)
    total = sum(os.path.getsize(path) for path in files)
    uploaded = 0

    for index, path in enumerate(files, start=1):
        reporter.task["file_name"] = os.path.basename(path)

        async def split_progress(current, size):
            await reporter.update("Splitting", current, size)

        if os.path.getsize(path) <= limit:
            parts = [path]
        else:
            # video splits use ffmpeg; anything else is a raw split, labelled 7z
            reporter.task["split_tool"] = "ffmpeg" if (as_media and is_video(path)) else "7z"
            await reporter.update("Splitting", 0, os.path.getsize(path))
            if as_media and is_video(path):
                parts = await split_video_media(path, limit, split_progress, equal_splits)
            else:
                parts = await split_file(path, limit, equal_splits, split_progress)

        label = f"Uploading ({index}/{len(files)})" if len(files) > 1 else "Uploading"
        for part in parts:
            if reporter.cancelled:
                raise asyncio.CancelledError
            size = os.path.getsize(part)
            name = os.path.basename(part)

            async def on_progress(current, _total, done_before=uploaded):
                if reporter.cancelled:
                    raise StopTransmission
                await reporter.update(label, min(total, done_before + current), total)

            common = dict(
                chat_id=target, caption=safe_name(name),
                progress=on_progress, reply_to_message_id=reply_id,
            )
            await reporter.update(label, uploaded, total)

            if as_media and source_kind == "voice":
                duration = (await get_media_info(part))[0]
                await _send(uploader, "send_voice", voice=part, duration=duration, **common)
            elif as_media and is_video(part):
                duration, width, height = await get_media_info(part)
                thumb = custom_thumb or await take_thumbnail(part, work_dir, duration)
                if source_kind == "animation":
                    await _send(uploader, "send_animation", animation=part, duration=duration,
                                width=width, height=height, thumb=thumb, **common)
                else:
                    await _send(uploader, "send_video", video=part, duration=duration,
                                width=width, height=height, thumb=thumb,
                                supports_streaming=True, **common)
            elif as_media and is_audio(part):
                duration = (await get_media_info(part))[0]
                await _send(uploader, "send_audio", audio=part, duration=duration,
                            thumb=custom_thumb, **common)
            elif as_media and part.lower().endswith(_PHOTO_EXTS) and size <= _PHOTO_LIMIT:
                try:
                    await _send(uploader, "send_photo", photo=part, **common)
                except Exception as e:  # Telegram refuses some dimensions/ratios
                    LOGGER.warning(f"Sending {name} as a photo failed, using document: {e}")
                    await _send(uploader, "send_document", document=part, **common)
            else:
                await _send(uploader, "send_document", document=part, thumb=custom_thumb, **common)

            uploaded += size
            if part != path:
                os.remove(part)  # free disk space as we go
    return uploaded
