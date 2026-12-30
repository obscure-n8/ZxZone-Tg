import os
import re
import asyncio
import time
import html
import math
from wzgram import filters
from wzgram.types import InlineKeyboardMarkup, InlineKeyboardButton
from bot.core.config_manager import ZxConfig
from bot.core.db_manager import DbManager
from bot.core.zx_client import ZxClient
from bot.helper.security.security import is_authorized
from bot.helper.common.utils import format_size
from bot.helper.files.user_files import THUMB_DIR, USER_FILES_DIR
from bot.helper.downloaders.gdrive_downloader import load_token
from bot.helper.security.secret_store import encrypt_secret, decrypt_secret
from wzgram.errors import FloodWait, MessageNotModified
from bot import LOGGER

USER_INPUT_STATE = {}

CLINK_TOOLS = {
    "gofile": ("Gofile Tools", "Account token and optional folder ID. Find the token in your Gofile account."),
    "buzzheavier": ("BuzzHeavier Tools", "Account ID for the BuzzHeavier API."),
    "pixeldrain": ("PixelDrain Tools", "API key from your PixelDrain account API keys page."),
    "devuploads": ("DevUploads Tools", "API key from your DevUploads account API section."),
    "vikingfile": ("VikingFile Tools", "User hash/token from your VikingFile account."),
    "streamwish": ("StreamWish", "API key from your StreamWish account API settings."),
}


def _credential_mask(value: str) -> str:
    value = str(value or "")
    if not value:
        return "Not Set"
    return "*" * max(4, len(value) - 4) + (value[-4:] if len(value) > 4 else "")


def _tools_ui(uid):
    rows = [[InlineKeyboardButton(name, callback_data=f"us_tool_{key}_{uid}")]
            for key, (name, _guide) in CLINK_TOOLS.items()]
    rows.append([InlineKeyboardButton("Back", callback_data=f"us_main_{uid}")])
    text = (
        "◈ <b>Tools (Convert) — Cloud Link Generator</b>\n"
        "────────────────────────\n"
        "• Toggle ON one or more hosts below and set your API Token / Account ID.\n"
        "• Use /clink &lt;url&gt; or reply to any Telegram media with /clink.\n"
        "• Enabled hosts will automatically upload your file and return shareable links."
    )
    return text, _buttons(rows)


def _tool_ui(uid, key):
    name, guide = CLINK_TOOLS[key]
    data = DbManager.get_user_data(uid)
    enabled = bool(data.get(f"clink_{key}_enabled", False))
    credential = decrypt_secret(data.get(f"clink_{key}_credential", ""))
    text = (
        f"◈ <b>{name}</b>\n────────────────────────\n"
        f"├ Status : <code>{'ON' if enabled else 'OFF'}</code>\n"
        f"├ API Key / Token / Folder ID : <code>{html.escape(_credential_mask(credential))}</code>\n"
        f"└ Setup : {guide}"
    )
    rows = [[InlineKeyboardButton("Turn OFF" if enabled else "Turn ON",
                                  callback_data=f"us_tooltoggle_{key}_{uid}")]]
    rows.append([InlineKeyboardButton("Change" if credential else "Set",
                                      callback_data=f"us_toolset_{key}_{uid}")])
    if credential:
        rows.append([InlineKeyboardButton("Remove", callback_data=f"us_toolremove_{key}_{uid}")])
    rows.append([InlineKeyboardButton("Back", callback_data=f"us_tools_{uid}")])
    return text, _buttons(rows)


async def _edit_input_countdown(state: dict, remaining: int):
    try:
        await state["msg"].edit_text(
            f"{state['prompt']}\n\n⏳ Time remaining: {remaining}s",
            reply_markup=state["markup"],
        )
    except MessageNotModified:
        pass
    except FloodWait as exc:
        await asyncio.sleep(min(int(exc.value), max(0, state["deadline"] - time.monotonic())))
    except Exception:
        LOGGER.exception("Could not update user settings input countdown")


async def _start_input_timeout(uid: int, state: dict, prompt: str, markup):
    state["prompt"] = prompt
    state["markup"] = markup
    state["deadline"] = time.monotonic() + 60
    await _edit_input_countdown(state, 60)

    async def expire():
        while USER_INPUT_STATE.get(uid) is state:
            remaining = max(0, math.ceil(state["deadline"] - time.monotonic()))
            if remaining <= 0:
                USER_INPUT_STATE.pop(uid, None)
                state["task"] = None
                try:
                    await state["msg"].edit_text(
                        "◈ <b>Timeout</b>\n────────────────────────\nTimeout: 60s expired.",
                        reply_markup=_buttons([[InlineKeyboardButton("Back", callback_data=f"us_main_{uid}")]]),
                    )
                except MessageNotModified:
                    pass
                except FloodWait as exc:
                    await asyncio.sleep(int(exc.value))
                    try:
                        await state["msg"].edit_text(
                            "◈ <b>Timeout</b>\n────────────────────────\nTimeout: 60s expired.",
                            reply_markup=_buttons([[InlineKeyboardButton("Back", callback_data=f"us_main_{uid}")]]),
                        )
                    except MessageNotModified:
                        pass
                except Exception:
                    LOGGER.exception("Could not edit expired user settings input")
                return
            await asyncio.sleep(min(3, remaining))
            if USER_INPUT_STATE.get(uid) is state:
                await _edit_input_countdown(state, max(0, math.ceil(state["deadline"] - time.monotonic())))

    state["task"] = asyncio.create_task(expire())


def _cancel_input_state(uid: int):
    state = USER_INPUT_STATE.pop(uid, None)
    if state and state.get("task"):
        state["task"].cancel()


def _extract_gdrive_id(value: str) -> str:
    value = (value or "").strip()
    match = re.search(r"/folders/([A-Za-z0-9_-]+)", value)
    if match:
        return match.group(1)
    match = re.search(r"[?&]id=([A-Za-z0-9_-]+)", value)
    if match:
        return match.group(1)
    return value if re.fullmatch(r"[A-Za-z0-9_-]+", value) else ""


def _buttons(rows):
    return InlineKeyboardMarkup(rows)


def _user_file(uid, kind):
    folder = os.path.join(USER_FILES_DIR, str(uid))
    os.makedirs(folder, exist_ok=True)
    return os.path.join(folder, {
        "cookies": "Cookies.txt",
        "token": "Token.pickle",
        "rclone": "rclone.conf",
    }.get(kind, "Unknown"))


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
        [InlineKeyboardButton("Tools (Convert)", callback_data=f"us_tools_{uid}")],
        [InlineKeyboardButton("Close", callback_data=f"us_close_{uid}")],
    ])


def _mirror_ui(uid):
    data = DbManager.get_user_data(uid)
    text = (
        "◈ <b>𝗠𝗶𝗿𝗿𝗼𝗿 𝗦𝗲𝘁𝘁𝗶𝗻𝗴𝘀</b>\n────────────────────────\n"
        f"┌ Prefix : <code>{data.get('mirror_prefix') or 'None'}</code>\n"
        f"├ Suffix : <code>{data.get('mirror_suffix') or 'None'}</code>\n"
        f"├ Gofile Token : <code>{'Set' if data.get('gofile_token') else 'Not Set'}</code>\n"
        f"└ GDrive ID : <code>{data.get('gdrive_id') or 'Not Set'}</code>\n\n"
        "GDrive ID selects the destination folder; Drive access still needs an OAuth token, "
        "service account, or authenticated rclone.conf."
    )
    rows = [
        [InlineKeyboardButton("Mirror Prefix", callback_data=f"us_edit_mirror_prefix_{uid}"), InlineKeyboardButton("Mirror Suffix", callback_data=f"us_edit_mirror_suffix_{uid}")],
        [InlineKeyboardButton("Gofile Token", callback_data=f"us_edit_gofile_token_{uid}"), InlineKeyboardButton("GDrive ID", callback_data=f"us_gdrive_id_{uid}")],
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
    rclone = _has_user_file(uid, "rclone")
    text = (
        "◈ <b>𝗔𝗱𝗱 𝗙𝗶𝗹𝗲𝘀</b>\n────────────────────────\n"
        f"┌ cookies.txt : <code>{'Exists' if cookies else 'Not Exists'}</code>\n"
        f"├ token.pickle : <code>{'Exists' if token else 'Not Exists'}</code>\n"
        f"└ rclone.conf : <code>{'Exists' if rclone else 'Not Exists'}</code>\n\n"
        "Select a file to upload, replace or remove."
    )
    rows = [
        [InlineKeyboardButton("cookies.txt", callback_data=f"us_file_cookies_{uid}")],
        [InlineKeyboardButton("token.pickle", callback_data=f"us_file_token_{uid}")],
        [InlineKeyboardButton("rclone.conf", callback_data=f"us_file_rclone_{uid}")],
        [InlineKeyboardButton("Back", callback_data=f"us_main_{uid}")],
    ]
    return text, _buttons(rows)


def _gdrive_id_panel(uid):
    value = DbManager.get_user_data(uid).get("gdrive_id") or ""
    text = (
        "◈ <b>Google Drive Folder ID</b>\n────────────────────────\n"
        f"├ Current : <code>{value or 'Not Set'}</code>\n"
        "└ This only selects the upload folder. Uploads also require Drive authentication."
    )
    rows = [[InlineKeyboardButton("Change" if value else "Set", callback_data=f"us_edit_gdrive_id_{uid}")]]
    if value:
        rows.append([InlineKeyboardButton("Remove", callback_data=f"us_remove_gdrive_id_{uid}")])
    rows.append([InlineKeyboardButton("Back", callback_data=f"us_mirror_{uid}")])
    return text, _buttons(rows)


def _file_panel(uid, kind):
    names = {"cookies": "cookies.txt", "token": "token.pickle", "rclone": "rclone.conf"}
    exists = _has_user_file(uid, kind)
    text = (
        "◈ <b>{}</b>\n────────────────────────\n".format(names[kind]) +
        f"└ Status : <code>{'Exists' if exists else 'Not Exists'}</code>"
    )
    rows = [[InlineKeyboardButton("Change" if exists else "Set", callback_data=f"us_upload_{kind}_{uid}")]]
    if exists:
        rows.append([InlineKeyboardButton("Delete", callback_data=f"us_remove_{kind}_{uid}")])
    rows.append([InlineKeyboardButton("Back", callback_data=f"us_files_{uid}")])
    return text, _buttons(rows)


def load_usetting_handlers():
    bot = ZxClient.bot
    suffix = ZxConfig.CMD_SUFFIX

    @bot.on_message(filters.command([f"usetting{suffix}", "us"]))
    async def usetting_cmd(_, message):
        if not message.from_user or not is_authorized(message):
            return await message.reply_text("◈ <b>𝗭𝘅𝗭𝗼𝗻𝗲 𝗔𝗰𝗰𝗲𝘀𝘀 𝗗𝗲𝗻𝗶𝗲𝗱</b>\n────────────────────────\n└ Unauthorized User.")
        _cancel_input_state(message.from_user.id)
        text, buttons = build_usetting_ui(message.from_user)
        await message.reply_text(text, reply_markup=buttons, reply_to_message_id=message.id)

    @bot.on_callback_query(filters.regex(r"^us_"))
    async def usetting_callbacks(_, query):
        parts = query.data.split("_")
        uid = int(parts[-1])
        if query.from_user.id != uid:
            return await query.answer("This settings menu belongs to another user!", show_alert=True)
        action = "_".join(parts[1:-1])
        _cancel_input_state(uid)
        data = DbManager.get_user_data(uid)
        if action == "close":
            _cancel_input_state(uid)
            return await query.message.delete()
        if action == "main":
            _cancel_input_state(uid)
            text, buttons = build_usetting_ui(query.from_user)
        elif action == "mirror":
            text, buttons = _mirror_ui(uid)
        elif action == "leech":
            text, buttons = _leech_ui(uid)
        elif action == "files":
            text, buttons = _files_ui(uid)
        elif action == "tools":
            text, buttons = _tools_ui(uid)
        elif action.startswith("tool_") or action.startswith("tooltoggle_") or action.startswith("toolset_") or action.startswith("toolremove_"):
            kind, key = action.split("_", 1)
            if key not in CLINK_TOOLS:
                return await query.answer("Unknown host.", show_alert=True)
            if kind == "tool":
                text, buttons = _tool_ui(uid, key)
            elif kind == "tooltoggle":
                enable = not bool(data.get(f"clink_{key}_enabled", False))
                if enable and not data.get(f"clink_{key}_credential"):
                    return await query.answer("Set an API key/token first.", show_alert=True)
                DbManager.update_user_data(uid, {f"clink_{key}_enabled": enable})
                text, buttons = _tool_ui(uid, key)
            elif kind == "toolremove":
                DbManager.update_user_data(uid, {f"clink_{key}_credential": "", f"clink_{key}_enabled": False})
                text, buttons = _tool_ui(uid, key)
            else:
                if query.message.chat.id != query.from_user.id:
                    return await query.answer("Open /usetting in a private chat to enter credentials.", show_alert=True)
                state = {"field": f"clink_credential_{key}", "msg": query.message}
                USER_INPUT_STATE[uid] = state
                prompt = f"Send the {CLINK_TOOLS[key][0]} API key/token now. Your message will be deleted after saving."
                markup = _buttons([[InlineKeyboardButton("Cancel", callback_data=f"us_tool_{key}_{uid}")]])
                return await _start_input_timeout(
                    uid, state, prompt, markup,
                )
        elif action.startswith("file_"):
            kind = action.replace("file_", "")
            text, buttons = _file_panel(uid, kind)
        elif action == "remove_gdrive_id":
            DbManager.update_user_data(uid, {"gdrive_id": ""})
            text, buttons = _gdrive_id_panel(uid)
        elif action == "gdrive_id":
            text, buttons = _gdrive_id_panel(uid)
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
            filename = {"cookies": "cookies.txt", "token": "token.pickle", "rclone": "rclone.conf"}[kind]
            state = USER_INPUT_STATE[uid]
            prompt = (
                f"◈ <b>Upload {filename}</b>\n────────────────────────\n"
                "Send the file as a document. It will be saved and this message will be deleted."
            )
            markup = _buttons([[InlineKeyboardButton("Cancel", callback_data=f"us_files_{uid}")]])
            return await _start_input_timeout(uid, state, prompt, markup)
        elif action.startswith("remove_"):
            kind = action.replace("remove_", "")
            path = _user_file(uid, kind)
            if os.path.exists(path): os.remove(path)
            text, buttons = _file_panel(uid, kind)
        elif action.startswith("ask_") or action.startswith("edit_"):
            field = action[4:] if action.startswith("ask_") else action[5:]
            USER_INPUT_STATE[uid] = {"field": field, "msg": query.message}
            state = USER_INPUT_STATE[uid]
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
            prompt = (
                "◈ <b>𝗔𝘄𝗮𝗶𝘁𝗶𝗻𝗴 𝗜𝗻𝗽𝘂𝘁</b>\n────────────────────────\n"
                + prompts.get(field, "Send your value.")
            )
            markup = _buttons([[InlineKeyboardButton("Cancel", callback_data=f"us_main_{uid}")]])
            return await _start_input_timeout(uid, state, prompt, markup)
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
        if field.startswith("clink_credential_"):
            key = field.rsplit("_", 1)[1]
            value = (message.text or "").strip()
            if not value:
                USER_INPUT_STATE[uid] = state
                return await message.reply_text("Send a non-empty API token or key.")
            updates = {f"clink_{key}_credential": encrypt_secret(value)}
            if key == "gofile":
                pieces = value.split(maxsplit=1)
                updates[f"clink_{key}_credential"] = encrypt_secret(pieces[0])
                updates["clink_gofile_folder"] = pieces[1] if len(pieces) > 1 else ""
            DbManager.update_user_data(uid, updates)
            _cancel_input_state(uid)
            try:
                await message.delete()
            except Exception:
                pass
            text, buttons = _tool_ui(uid, key)
            await panel.edit_text(text + "\n\n<b>Credential saved.</b>", reply_markup=buttons)
            return
        if field.startswith("file_"):
            kind = field.split("_", 1)[1]
            doc = message.document
            expected = {"cookies": "Cookies.txt", "token": "Token.pickle", "rclone": "rclone.conf"}[kind]
            if not doc:
                return await message.reply_text(f"Please upload {expected} as a document.")
            path = _user_file(uid, kind)
            incoming = path + ".new"
            await message.download(file_name=incoming)
            if kind == "token":
                try:
                    load_token(incoming)
                except RuntimeError as e:
                    os.remove(incoming)
                    return await message.reply_text(str(e))
            os.replace(incoming, path)
            _cancel_input_state(uid)
            try: await message.delete()
            except Exception: pass
            text, buttons = _file_panel(uid, kind)
            return await panel.edit_text(text, reply_markup=buttons)
        if field == "thumb":
            if not message.photo:
                return await message.reply_text("Please send a valid photo.")
            await message.download(file_name=os.path.join(THUMB_DIR, f"{uid}.jpg"))
            DbManager.update_user_data(uid, {"thumb_file_id": message.photo.file_id})
        else:
            value = (message.text or "").strip()
            if value.lower() == "none": value = ""
            if field == "gdrive_id":
                value = _extract_gdrive_id(value)
                if not value:
                    return await message.reply_text("Enter a valid Google Drive folder ID or folder URL.")
            if field == "split_size":
                try:
                    mb = int(value)
                    if mb < 10: raise ValueError
                    value = mb * 1024 * 1024
                except ValueError:
                    return await message.reply_text("Enter a valid split size (minimum 10 MB).")
            DbManager.update_user_data(uid, {field: value})
        _cancel_input_state(uid)
        try: await message.delete()
        except Exception: pass
        if field == "gdrive_id":
            text, buttons = _gdrive_id_panel(uid)
            text = "◈ <b>Google Drive Folder ID</b>\n────────────────────────\nYour folder ID has been saved."
        elif field.startswith("mirror_") or field == "gofile_token":
            text, buttons = _mirror_ui(uid)
        else:
            text, buttons = _leech_ui(uid)
        await panel.edit_text(text, reply_markup=buttons)
