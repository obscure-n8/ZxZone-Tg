"""Split files if needed and upload them to Telegram as media or documents."""
import asyncio
import os

from wzgram import StopTransmission
from wzgram.errors import FloodWait
from wzgram.types import InlineKeyboardMarkup, InlineKeyboardButton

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


def _numeric_chat(value):
    value = str(value or "").strip()
    return int(value) if value.lstrip("-").isdigit() else None


def dump_chat_for(user_data: dict):
    for value in (user_data.get("dump_chat_id"), user_data.get("leech_dest")):
        chat_id = _numeric_chat(value)
        if chat_id is not None:
            return chat_id
    return _numeric_chat(ZxConfig.EL_CHANNEL)


def target_chat_for(message, user_data: dict) -> int:
    uid = message.from_user.id if message.from_user else 0
    if message.chat.id < 0:
        return uid if uid else message.chat.id
    destination = _numeric_chat(user_data.get("leech_dest"))
    if destination is not None:
        return destination
    if not ZxConfig.BOT_PM:
        dump_chat = dump_chat_for(user_data)
        if dump_chat is not None:
            return dump_chat
    return message.chat.id


def delivery_targets(message, user_data: dict):
    """Return upload chat, optional configured dump chat, and optional user PM."""
    uid = message.from_user.id if message.from_user else 0
    group_request = message.chat.id < 0
    dump_chat = dump_chat_for(user_data) if group_request else None
    pm_chat = uid if uid and (ZxConfig.BOT_PM or group_request) else None
    if group_request:
        target = dump_chat or pm_chat or target_chat_for(message, user_data)
    else:
        target = target_chat_for(message, user_data)
    return target or message.chat.id, dump_chat, pm_chat, group_request


async def _cache_chat(client, chat_id):
    if chat_id is None:
        return None
    try:
        return await client.get_chat(chat_id)
    except Exception as exc:
        raise RuntimeError(
            f"Cannot access destination chat {chat_id}. Check its ID and bot permissions: {exc}"
        ) from exc


def _message_url(message, chat):
    direct_link = getattr(message, "link", None)
    if direct_link:
        return direct_link
    username = getattr(chat, "username", None)
    if username:
        return f"https://t.me/{username}/{message.id}"
    chat_id = int(chat.id)
    if chat_id <= -1000000000000:
        return f"https://t.me/c/{abs(chat_id) - 1000000000000}/{message.id}"
    if chat_id < 0:
        return f"https://t.me/c/{abs(chat_id)}/{message.id}"
    return f"https://t.me/c/{chat_id}/{message.id}"


def delivery_keyboard(delivery_info):
    if not delivery_info:
        return None
    rows = []
    if delivery_info.get("dump_link"):
        rows.append([InlineKeyboardButton("Dump Channel", url=delivery_info["dump_link"])])
    if delivery_info.get("pm_link"):
        rows.append([InlineKeyboardButton("Your PM", url=delivery_info["pm_link"])])
    return InlineKeyboardMarkup(rows) if rows else None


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


async def upload_files(
    files, *, message, user_data, reporter, work_dir, source_kind=None,
    delivery_info=None,
) -> int:
    """Upload every file and return the number of bytes sent.

    source_kind keeps voice notes and GIFs in their original Telegram form.
    """
    uploader = get_uploader()
    uid = message.from_user.id if message.from_user else 0
    target, dump_chat, pm_chat, _group_request = delivery_targets(message, user_data)
    target_chat = await _cache_chat(uploader, target)
    copy_client = ZxClient.bot
    pm_chat_obj = None
    if dump_chat is not None:
        await _cache_chat(copy_client, dump_chat)
    if pm_chat is not None and pm_chat != target:
        try:
            pm_chat_obj = await _cache_chat(copy_client, pm_chat)
        except RuntimeError as exc:
            LOGGER.warning(f"Could not pre-cache user PM {pm_chat}; dump upload will continue: {exc}")
    elif pm_chat == target:
        pm_chat_obj = target_chat
    limit = split_size(user_data, None, uploader)
    equal_splits = user_data.get("equal_splits", ZxConfig.EQUAL_PARTS)
    as_media = user_data.get("upload_as_media", ZxConfig.UPLOAD_AS_MEDIA)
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
                send_method, send_args = "send_voice", dict(voice=part, duration=duration, **common)
            elif as_media and is_video(part):
                duration, width, height = await get_media_info(part)
                thumb = custom_thumb or await take_thumbnail(part, work_dir, duration)
                if source_kind == "animation":
                    send_method, send_args = "send_animation", dict(
                        animation=part, duration=duration, width=width, height=height,
                        thumb=thumb, **common,
                    )
                else:
                    send_method, send_args = "send_video", dict(
                        video=part, duration=duration, width=width, height=height,
                        thumb=thumb, supports_streaming=True, **common,
                    )
            elif as_media and is_audio(part):
                duration = (await get_media_info(part))[0]
                send_method, send_args = "send_audio", dict(
                    audio=part, duration=duration, thumb=custom_thumb, **common,
                )
            elif as_media and part.lower().endswith(_PHOTO_EXTS) and size <= _PHOTO_LIMIT:
                send_method, send_args = "send_photo", dict(photo=part, **common)
                try:
                    sent_message = await _send(uploader, send_method, **send_args)
                except Exception as e:  # Telegram refuses some dimensions/ratios
                    LOGGER.warning(f"Sending {name} as a photo failed, using document: {e}")
                    send_method, send_args = "send_document", dict(document=part, **common)
                    sent_message = await _send(uploader, send_method, **send_args)
            else:
                send_method, send_args = "send_document", dict(
                    document=part, thumb=custom_thumb, **common,
                )

            if not (as_media and part.lower().endswith(_PHOTO_EXTS) and size <= _PHOTO_LIMIT):
                sent_message = await _send(uploader, send_method, **send_args)
            if target == dump_chat and pm_chat and pm_chat != target:
                try:
                    pm_message = await copy_client.copy_message(
                        chat_id=pm_chat, from_chat_id=target, message_id=sent_message.id,
                    )
                except Exception as exc:
                    LOGGER.warning(f"Copy from dump chat to user PM failed; uploading directly: {exc}")
                    try:
                        await _cache_chat(uploader, pm_chat)
                        pm_args = dict(send_args)
                        pm_args["chat_id"] = pm_chat
                        pm_args.pop("reply_to_message_id", None)
                        pm_message = await _send(uploader, send_method, **pm_args)
                    except Exception as fallback_exc:
                        LOGGER.warning(f"Could not deliver uploaded file to user PM: {fallback_exc}")
                        pm_message = None
                if delivery_info is not None and pm_message and not delivery_info.get("pm_link"):
                    pm_chat_obj = pm_chat_obj or getattr(pm_message, "chat", None)
                    if pm_chat_obj:
                        delivery_info["pm_link"] = _message_url(pm_message, pm_chat_obj)

            if delivery_info is not None:
                if target == dump_chat and sent_message and not delivery_info.get("dump_link"):
                    delivery_info["dump_link"] = _message_url(sent_message, target_chat)
                elif target != dump_chat and target != pm_chat and sent_message and not delivery_info.get("dump_link"):
                    delivery_info["dump_link"] = _message_url(sent_message, target_chat)
                if target == pm_chat and sent_message and not delivery_info.get("pm_link"):
                    delivery_info["pm_link"] = _message_url(sent_message, target_chat)

            uploaded += size
            if part != path:
                os.remove(part)  # free disk space as we go
    return uploaded
