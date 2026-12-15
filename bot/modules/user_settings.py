import os
import re
from wzgram import filters
from wzgram.types import InlineKeyboardMarkup, InlineKeyboardButton
from bot.core.config_manager import ZxConfig
from bot.core.db_manager import DbManager
from bot.core.zx_client import ZxClient
from bot.helper.security.security import is_authorized
from bot.helper.common.utils import format_size
from bot.helper.files.user_files import THUMB_DIR, USER_FILES_DIR
from bot.helper.downloaders.gdrive_downloader import load_token

USER_INPUT_STATE = {}


def _buttons(rows):
    return InlineKeyboardMarkup(rows)


def _user_file(uid, kind):
    folder = os.path.join(USER_FILES_DIR, str(uid))
    os.makedirs(folder, exist_ok=True)
    return os.path.join(folder, "Cookies.txt" if kind == "cookies" else "Token.pickle")


def _has_user_file(uid, kind):
    return os.path.isfile(_user_file(uid, kind))


def build_usetting_ui(user):
    uid = user.id
    data = DbManager.get_user_data(uid)
    mirror_prefix = data.get("mirror_prefix", "") or "None"
    mirror_suffix = data.get("mirror_suffix", "") or "None"
    leech_prefix = data.get("file_prefix", ZxConfig.FILE_PREFIX) or "None"
    leech_suffix = data.get("file_suffix", ZxConfig.FILE_SUFFIX) or "None"
    as_media = data.get("upload_as_media", ZxConfig.UPLOAD_AS_MEDIA)
    has_thumb = os.path.exists(os.path.join(THUMB_DIR, f"{uid}.jpg")) or bool(data.get("thumb_file_id"))
    text = (
        "◈ <b>𝗭𝘅𝗭𝗼𝗻𝗲 𝗨𝘀𝗲𝗿 𝗦𝗲𝘁𝘁𝗶𝗻𝗴𝘀</b>\n"
        "────────────────────────\n"
        f"┌ User : {user.mention}\n"
        f"├ Mirror Prefix : <code>{mirror_prefix}</code>\n"
        f"├ Mirror Suffix : <code>{mirror_suffix}</code>\n"
        f"├ Leech Prefix : <code>{leech_prefix}</code>\n"
        f"├ Leech Suffix : <code>{leech_suffix}</code>\n"
        f"├ Upload As : <code>{'Media' if as_media else 'Document'}</code>\n"
        f"└ Thumbnail : <code>{'Set' if has_thumb else 'Not Set'}</code>"
    )
    return text, _buttons([
        [InlineKeyboardButton("Mirror Settings", callback_data=f"us_mirror_{uid}")],
        [InlineKeyboardButton("Leech Settings", callback_data=f"us_leech_{uid}")],
        [InlineKeyboardButton("Add Files", callback_data=f"us_files_{uid}")],
        [InlineKeyboardButton("Close", callback_data=f"us_close_{uid}")],
    ])


def _mirror_ui(uid):
    data = DbManager.get_user_data(uid)
    text = (
        "◈ <b>𝗠𝗶𝗿𝗿𝗼𝗿 𝗦𝗲𝘁𝘁𝗶𝗻𝗴𝘀</b>\n────────────────────────\n"
        f"┌ Prefix : <code>{data.get('mirror_prefix') or 'None'}</code>\n"
        f"├ Suffix : <code>{data.get('mirror_suffix') or 'None'}</code>\n"
        f"├ Gofile Token : <code>{'Set' if data.get('gofile_token') else 'Not Set'}</code>\n"
        f"└ GDrive ID : <code>{data.get('gdrive_id') or 'Not Set'}</code>"
    )
    rows = [
        [InlineKeyboardButton("Mirror Prefix", callback_data=f"us_edit_mirror_prefix_{uid}"), InlineKeyboardButton("Mirror Suffix", callback_data=f"us_edit_mirror_suffix_{uid}")],
        [InlineKeyboardButton("Gofile Token", callback_data=f"us_edit_gofile_token_{uid}"), InlineKeyboardButton("GDrive ID", callback_data=f"us_edit_gdrive_id_{uid}")],
        [InlineKeyboardButton("Back", callback_data=f"us_main_{uid}")],
    ]
    return text, _buttons(rows)


def _leech_ui(uid):
    data = DbManager.get_user_data(uid)
    media = data.get("upload_as_media", ZxConfig.UPLOAD_AS_MEDIA)
    thumb = os.path.exists(os.path.join(THUMB_DIR, f"{uid}.jpg")) or bool(data.get("thumb_file_id"))
    text = (
        "◈ <b>𝗟𝗲𝗲𝗰𝗵 𝗦𝗲𝘁𝘁𝗶𝗻𝗴𝘀</b>\n────────────────────────\n"
        f"┌ Prefix : <code>{data.get('file_prefix') or ZxConfig.FILE_PREFIX or 'None'}</code>\n"
        f"├ Suffix : <code>{data.get('file_suffix') or ZxConfig.FILE_SUFFIX or 'None'}</code>\n"
        f"├ Thumbnail : <code>{'Set' if thumb else 'Not Set'}</code>\n"
        f"└ Upload As : <code>{'Media' if media else 'Document'}</code>"
    )
    rows = [
        [InlineKeyboardButton("Leech Prefix", callback_data=f"us_edit_file_prefix_{uid}"), InlineKeyboardButton("Leech Suffix", callback_data=f"us_edit_file_suffix_{uid}")],
        [InlineKeyboardButton("Thumbnail", callback_data=f"us_thumb_{uid}"), InlineKeyboardButton(f"Upload As: {'Media' if media else 'Document'}", callback_data=f"us_media_{uid}")],
        [InlineKeyboardButton("Split Size", callback_data=f"us_edit_split_size_{uid}"), InlineKeyboardButton("Leech Destination", callback_data=f"us_edit_leech_dest_{uid}")],
        [InlineKeyboardButton("Back", callback_data=f"us_main_{uid}")],
    ]
    return text, _buttons(rows)


def _files_ui(uid):
    cookies = _has_user_file(uid, "cookies")
    token = _has_user_file(uid, "token")
    text = (
        "◈ <b>𝗔𝗱𝗱 𝗙𝗶𝗹𝗲𝘀</b>\n────────────────────────\n"
        f"┌ Cookies.txt : <code>{'Uploaded' if cookies else 'Not Set'}</code>\n"
        f"└ Token.pickle : <code>{'Uploaded' if token else 'Not Set'}</code>\n\n"
        "Select a file to upload, replace or remove."
    )
    rows = [
        [InlineKeyboardButton("Cookies.txt · Set/Change", callback_data=f"us_upload_cookies_{uid}")],
        [InlineKeyboardButton("Remove Cookies", callback_data=f"us_remove_cookies_{uid}")],
        [InlineKeyboardButton("Token.pickle · Set/Change", callback_data=f"us_upload_token_{uid}")],
        [InlineKeyboardButton("Remove Token", callback_data=f"us_remove_token_{uid}")],
        [InlineKeyboardButton("Back", callback_data=f"us_main_{uid}")],
    ]
    return text, _buttons(rows)


def load_usetting_handlers():
    bot = ZxClient.bot
    suffix = ZxConfig.CMD_SUFFIX

    @bot.on_message(filters.command([f"usetting{suffix}", "us"]))
    async def usetting_cmd(_, message):
        if not message.from_user or not is_authorized(message):
            return await message.reply_text("◈ <b>𝗭𝘅𝗭𝗼𝗻𝗲 𝗔𝗰𝗰𝗲𝘀𝘀 𝗗𝗲𝗻𝗶𝗲𝗱</b>\n────────────────────────\n└ Unauthorized User.")
        USER_INPUT_STATE.pop(message.from_user.id, None)
        text, buttons = build_usetting_ui(message.from_user)
        await message.reply_text(text, reply_markup=buttons, reply_to_message_id=message.id)

    @bot.on_callback_query(filters.regex(r"^us_"))
    async def usetting_callbacks(_, query):
        parts = query.data.split("_")
        uid = int(parts[-1])
        if query.from_user.id != uid:
            return await query.answer("This settings menu belongs to another user!", show_alert=True)
        action = "_".join(parts[1:-1])
        data = DbManager.get_user_data(uid)
        if action == "close":
            USER_INPUT_STATE.pop(uid, None)
            return await query.message.delete()
        if action == "main":
            USER_INPUT_STATE.pop(uid, None)
            text, buttons = build_usetting_ui(query.from_user)
        elif action == "mirror":
            text, buttons = _mirror_ui(uid)
        elif action == "leech":
            text, buttons = _leech_ui(uid)
        elif action == "files":
            text, buttons = _files_ui(uid)
        elif action == "media":
            DbManager.update_user_data(uid, {"upload_as_media": not data.get("upload_as_media", ZxConfig.UPLOAD_AS_MEDIA)})
            text, buttons = _leech_ui(uid)
        elif action == "thumb":
            has_thumb = os.path.exists(os.path.join(THUMB_DIR, f"{uid}.jpg")) or bool(data.get("thumb_file_id"))
            rows = [[InlineKeyboardButton("Set / Change Thumbnail", callback_data=f"us_ask_thumb_{uid}")]]
            if has_thumb:
                rows.append([InlineKeyboardButton("Remove Thumbnail", callback_data=f"us_del_thumb_{uid}")])
            rows.append([InlineKeyboardButton("Back", callback_data=f"us_leech_{uid}")])
            text, buttons = "◈ <b>Thumbnail Settings</b>\n────────────────────────\nChoose an action:", _buttons(rows)
        elif action == "del_thumb":
            path = os.path.join(THUMB_DIR, f"{uid}.jpg")
            if os.path.exists(path): os.remove(path)
            DbManager.update_user_data(uid, {"thumb_file_id": ""})
            text, buttons = _leech_ui(uid)
        elif action.startswith("upload_"):
            kind = action.replace("upload_", "")
            USER_INPUT_STATE[uid] = {"field": f"file_{kind}", "msg": query.message}
            filename = "Cookies.txt" if kind == "cookies" else "Token.pickle"
            return await query.message.edit_text(
                f"◈ <b>Upload {filename}</b>\n────────────────────────\nSend the file as a document. It will be saved and this message will be deleted.",
                reply_markup=_buttons([[InlineKeyboardButton("Cancel", callback_data=f"us_files_{uid}")]])
            )
        elif action.startswith("remove_"):
            kind = action.replace("remove_", "")
            path = _user_file(uid, kind)
            if os.path.exists(path): os.remove(path)
            text, buttons = _files_ui(uid)
        elif action.startswith("ask_") or action.startswith("edit_"):
            field = action[4:] if action.startswith("ask_") else action[5:]
            USER_INPUT_STATE[uid] = {"field": field, "msg": query.message}
            prompts = {
                "thumb": "Send a photo now.",
                "mirror_prefix": "Send Mirror Prefix, or <code>none</code> to clear.",
                "mirror_suffix": "Send Mirror Suffix, or <code>none</code> to clear.",
                "gofile_token": "Send your Gofile token, or <code>none</code> to clear.",
                "gdrive_id": "Send your Google Drive folder ID, or <code>none</code> to clear.",
                "file_prefix": "Send Leech Prefix, or <code>none</code> to clear.",
                "file_suffix": "Send Leech Suffix, or <code>none</code> to clear.",
                "split_size": "Send split size in MB (minimum 10).",
                "leech_dest": "Send destination chat ID, or <code>none</code> for default.",
            }
            return await query.message.edit_text(
                "◈ <b>𝗔𝘄𝗮𝗶𝘁𝗶𝗻𝗴 𝗜𝗻𝗽𝘂𝘁</b>\n────────────────────────\n" + prompts.get(field, "Send your value."),
                reply_markup=_buttons([[InlineKeyboardButton("Cancel", callback_data=f"us_main_{uid}")]])
            )
        else:
            text, buttons = _files_ui(uid)
        await query.message.edit_text(text, reply_markup=buttons)

    @bot.on_message(filters.private | filters.group, group=5)
    async def capture_user_input(_, message):
        if not message.from_user:
            return
        uid = message.from_user.id
        state = USER_INPUT_STATE.get(uid)
        if not state:
            return
        field = state["field"]
        panel = state["msg"]
        if field.startswith("file_"):
            kind = field.split("_", 1)[1]
            doc = message.document
            expected = "Cookies.txt" if kind == "cookies" else "Token.pickle"
            if not doc:
                return await message.reply_text(f"Please upload {expected} as a document.")
            path = _user_file(uid, kind)
            incoming = path + ".new"
            await message.download(file_name=incoming)
            if kind != "cookies":
                try:
                    load_token(incoming)
                except RuntimeError as e:
                    os.remove(incoming)
                    return await message.reply_text(str(e))
            os.replace(incoming, path)
            USER_INPUT_STATE.pop(uid, None)
            try: await message.delete()
            except Exception: pass
            text, buttons = _files_ui(uid)
            return await panel.edit_text(text, reply_markup=buttons)
        if field == "thumb":
            if not message.photo:
                return await message.reply_text("Please send a valid photo.")
            await message.download(file_name=os.path.join(THUMB_DIR, f"{uid}.jpg"))
            DbManager.update_user_data(uid, {"thumb_file_id": message.photo.file_id})
        else:
            value = (message.text or "").strip()
            if value.lower() == "none": value = ""
            if field == "split_size":
                try:
                    mb = int(value)
                    if mb < 10: raise ValueError
                    value = mb * 1024 * 1024
                except ValueError:
                    return await message.reply_text("Enter a valid split size (minimum 10 MB).")
            DbManager.update_user_data(uid, {field: value})
        USER_INPUT_STATE.pop(uid, None)
        try: await message.delete()
        except Exception: pass
        if field.startswith("mirror_") or field in ("gofile_token", "gdrive_id"):
            text, buttons = _mirror_ui(uid)
        else:
            text, buttons = _leech_ui(uid)
        await panel.edit_text(text, reply_markup=buttons)
