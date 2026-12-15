import os
import zipfile
import shutil
import asyncio
import math
from wzgram import filters
from wzgram.types import InlineKeyboardMarkup, InlineKeyboardButton
from bot.core.config_manager import ZxConfig
from bot.core.db_manager import DbManager
from bot.core.zx_client import ZxClient
from bot.helper.security.security import is_privileged
from bot.helper.files.user_files import GLOBAL_TOKEN
from bot.helper.downloaders.gdrive_downloader import load_token
from wzgram.errors import FloodWait, MessageNotModified
from bot import LOGGER

OWNER_INPUT_STATE = {}

OWNER_FILES = {
    "config": ("config.py", os.path.abspath("config.py")),
    "token": ("token.pickle", os.path.abspath("token.pickle")),
    "rclone": ("rclone.conf", os.path.abspath("rclone.conf")),
    "accounts": ("accounts.zip", os.path.abspath("accounts.zip")),
    "drives": ("list_drives.txt", os.path.abspath("list_drives.txt")),
    "shortener": ("shortener.txt", os.path.abspath("shortener.txt")),
    "cookies": ("cookies.txt", os.path.abspath("cookies.txt")),
    "netrc": (".netrc", os.path.abspath(".netrc")),
}


def _owner_file_exists(key):
    if key == "accounts":
        return os.path.isfile(OWNER_FILES[key][1]) or os.path.isdir(os.path.abspath("accounts"))
    return os.path.isfile(OWNER_FILES[key][1])


def _owner_files_ui():
    text = (
        "◈ ZxZone Owner Files Manager\n"
        "────────────────────────\n"
        f"┠ config.py → {'Exists' if _owner_file_exists('config') else 'Not Exists'}\n"
        f"┠ token.pickle → {'Exists' if _owner_file_exists('token') else 'Not Exists'}\n"
        f"┠ rclone.conf → {'Exists' if _owner_file_exists('rclone') else 'Not Exists'}\n"
        f"┠ accounts.zip → {'Exists' if _owner_file_exists('accounts') else 'Not Exists'}\n"
        f"┠ list_drives.txt → {'Exists' if _owner_file_exists('drives') else 'Not Exists'}\n"
        f"┠ shortener.txt → {'Exists' if _owner_file_exists('shortener') else 'Not Exists'}\n"
        f"┠ cookies.txt → {'Exists' if _owner_file_exists('cookies') else 'Not Exists'}\n"
        f"┖ .netrc → {'Exists' if _owner_file_exists('netrc') else 'Not Exists'}"
    )
    rows = [[
        InlineKeyboardButton("config.py", callback_data="bs_file_config"),
        InlineKeyboardButton("token.pickle", callback_data="bs_file_token"),
    ], [
        InlineKeyboardButton("rclone.conf", callback_data="bs_file_rclone"),
        InlineKeyboardButton("accounts.zip", callback_data="bs_file_accounts"),
    ], [
        InlineKeyboardButton("list_drives.txt", callback_data="bs_file_drives"),
        InlineKeyboardButton("shortener.txt", callback_data="bs_file_shortener"),
    ], [
        InlineKeyboardButton("cookies.txt", callback_data="bs_file_cookies"),
        InlineKeyboardButton(".netrc", callback_data="bs_file_netrc"),
    ], [
        InlineKeyboardButton("Back", callback_data="bs_main"),
        InlineKeyboardButton("Close", callback_data="bs_close"),
    ]]
    return text, InlineKeyboardMarkup(rows)


def _owner_file_panel(key):
    name, path = OWNER_FILES[key]
    exists = _owner_file_exists(key)
    text = (
        f"◈ <b>{name}</b>\n────────────────────────\n"
        f"└ Status : <code>{'Exists' if exists else 'Not Exists'}</code>"
    )
    rows = [[InlineKeyboardButton("Change" if exists else "Set", callback_data=f"bs_upload_{key}")]]
    if exists:
        rows.append([InlineKeyboardButton("Delete", callback_data=f"bs_delete_{key}")])
    rows.append([InlineKeyboardButton("Back", callback_data="bs_files")])
    return text, InlineKeyboardMarkup(rows)


def _cancel_owner_input(uid):
    state = OWNER_INPUT_STATE.pop(uid, None)
    if state and state.get("task"):
        state["task"].cancel()


async def _edit_owner_input(state, text):
    try:
        await state["msg"].edit_text(text, reply_markup=state["markup"])
    except MessageNotModified:
        pass
    except FloodWait as exc:
        await asyncio.sleep(min(int(exc.value), max(0, state["deadline"] - asyncio.get_running_loop().time())))
    except Exception:
        LOGGER.exception("Could not update owner settings input countdown")


async def _start_owner_timeout(uid, state, prompt, markup):
    state["prompt"] = prompt
    state["markup"] = markup
    state["deadline"] = asyncio.get_running_loop().time() + 60
    await _edit_owner_input(state, f"{prompt}\n\n⏳ Time remaining: 60s")

    async def expire():
        loop = asyncio.get_running_loop()
        while OWNER_INPUT_STATE.get(uid) is state:
            remaining = max(0, math.ceil(state["deadline"] - loop.time()))
            if remaining <= 0:
                OWNER_INPUT_STATE.pop(uid, None)
                state["task"] = None
                try:
                    await state["msg"].edit_text(
                        "◈ <b>Timeout</b>\n────────────────────────\nTimeout: 60s expired.",
                        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("Back", callback_data="bs_files")]])
                    )
                except MessageNotModified:
                    pass
                except FloodWait as exc:
                    await asyncio.sleep(int(exc.value))
                    try:
                        await state["msg"].edit_text(
                            "◈ <b>Timeout</b>\n────────────────────────\nTimeout: 60s expired.",
                            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("Back", callback_data="bs_files")]])
                        )
                    except MessageNotModified:
                        pass
                    except Exception:
                        LOGGER.exception("Could not edit expired owner settings input after FloodWait")
                except Exception:
                    LOGGER.exception("Could not edit expired owner settings input")
                return
            await asyncio.sleep(min(3, remaining))
            if OWNER_INPUT_STATE.get(uid) is state:
                remaining = max(0, math.ceil(state["deadline"] - loop.time()))
                await _edit_owner_input(state, f"{state['prompt']}\n\n⏳ Time remaining: {remaining}s")

    state["task"] = asyncio.create_task(expire())


def build_bsetting_ui() -> tuple[str, InlineKeyboardMarkup]:
    text = (
        "◈ <b>𝗭𝘅𝗭𝗼𝗻𝗲 𝗢𝘄𝗻𝗲𝗿 𝗖𝗼𝗻𝘁𝗿𝗼𝗹 𝗣𝗮𝗻𝗲𝗹</b>\n"
        "────────────────────────\n"
        f"┌ Cloud Folder : <code>{ZxConfig.CLOUD_FOLDER_ID or 'Not Set'}</code>\n"
        f"├ Dump Channel : <code>{ZxConfig.EL_CHANNEL or 'Not Set'}</code>\n"
        f"├ Leech Mode   : <code>{'Disabled' if ZxConfig.DISABLE_LEECH else 'Active'}</code>\n"
        f"├ Mirror Mode  : <code>{'Disabled' if ZxConfig.DISABLE_MIRROR else 'Active'}</code>\n"
        f"├ Torrents     : <code>{'Disabled' if ZxConfig.DISABLE_TORRENTS else 'Active'}</code>\n"
        f"├ YT-DLP       : <code>{'Disabled' if ZxConfig.DISABLE_YTDLP else 'Active'}</code>\n"
        f"└ Force Sub    : <code>{ZxConfig.FORCE_SUB_CHANNEL or 'Off'}</code>"
    )

    buttons = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("Feature Toggles", callback_data="bs_toggles"),
            InlineKeyboardButton("Edit Variables", callback_data="bs_vars"),
        ],
        [
            InlineKeyboardButton("Add Files", callback_data="bs_files"),
        ],
        [
            InlineKeyboardButton("Close", callback_data="bs_close"),
        ],
    ])
    return text, buttons

def build_toggles_ui() -> tuple[str, InlineKeyboardMarkup]:
    text = (
        "◈ <b>𝗭𝘅𝗭𝗼𝗻𝗲 𝗙𝗲𝗮𝘁𝘂𝗿𝗲 𝗧𝗼𝗴𝗴𝗹𝗲𝘀</b>\n"
        "────────────────────────\n"
        "└ Click any feature to enable or disable live:"
    )
    buttons = InlineKeyboardMarkup([
        [
            InlineKeyboardButton(f"Leech: {'OFF' if ZxConfig.DISABLE_LEECH else 'ON'}", callback_data="bs_tog_DISABLE_LEECH"),
            InlineKeyboardButton(f"Mirror: {'OFF' if ZxConfig.DISABLE_MIRROR else 'ON'}", callback_data="bs_tog_DISABLE_MIRROR"),
        ],
        [
            InlineKeyboardButton(f"Torrents: {'OFF' if ZxConfig.DISABLE_TORRENTS else 'ON'}", callback_data="bs_tog_DISABLE_TORRENTS"),
            InlineKeyboardButton(f"YT-DLP: {'OFF' if ZxConfig.DISABLE_YTDLP else 'ON'}", callback_data="bs_tog_DISABLE_YTDLP"),
        ],
        [
            InlineKeyboardButton(f"Clone: {'OFF' if ZxConfig.DISABLE_CLONE else 'ON'}", callback_data="bs_tog_DISABLE_CLONE"),
            InlineKeyboardButton(f"Seeding: {'OFF' if ZxConfig.DISABLE_SEEDING else 'ON'}", callback_data="bs_tog_DISABLE_SEEDING"),
        ],
        [
            InlineKeyboardButton("Back", callback_data="bs_main"),
        ],
    ])
    return text, buttons

def build_token_ui() -> tuple[str, InlineKeyboardMarkup]:
    exists = os.path.isfile(GLOBAL_TOKEN)
    text = (
        "◈ <b>Global Google Drive Token</b>\n"
        "────────────────────────\n"
        f"┌ Status : <code>{'Uploaded' if exists else 'Not Set'}</code>\n"
        "└ Used for users without their own token. They can download\n"
        "anything this Google account can open, if they have the link."
    )
    rows = [[InlineKeyboardButton("Upload / Replace", callback_data="bs_token_upload")]]
    if exists:
        rows.append([InlineKeyboardButton("Remove", callback_data="bs_token_remove")])
    rows.append([InlineKeyboardButton("Back", callback_data="bs_main")])
    return text, InlineKeyboardMarkup(rows)


async def save_global_token(message, panel):
    """Validate an uploaded token.pickle before replacing the current one."""
    incoming = GLOBAL_TOKEN + ".new"
    os.makedirs(os.path.dirname(GLOBAL_TOKEN), exist_ok=True)
    await message.download(file_name=incoming)
    try:
        load_token(incoming)
    except RuntimeError as e:
        os.remove(incoming)
        return await message.reply_text(f"{e}\nSend a valid token.pickle.")
    os.replace(incoming, GLOBAL_TOKEN)
    _cancel_owner_input(message.from_user.id)
    try:
        await message.delete()
    except Exception:
        pass
    text, buttons = build_token_ui()
    await panel.edit_text(text, reply_markup=buttons)


def load_bsetting_handlers():
    bot = ZxClient.bot
    suffix = ZxConfig.CMD_SUFFIX

    @bot.on_message(filters.command([f"bsetting{suffix}", "bs"]))
    async def bsetting_cmd(_, message):
        if not message.from_user or not is_privileged(message.from_user.id):
            return await message.reply_text("◈ <b>𝗭𝘅𝗭𝗼𝗻𝗲 𝗔𝗰𝗰𝗲𝘀𝘀 𝗗𝗲𝗻𝗶𝗲𝗱</b>\n────────────────────────\n└ Only OWNER_ID or SUDO_USERS can access /bsetting.")

        _cancel_owner_input(message.from_user.id)
        text, buttons = build_bsetting_ui()
        await message.reply_text(text, reply_markup=buttons)

    @bot.on_message(filters.command([f"auth{suffix}", f"unauth{suffix}"]))
    async def auth_cmd(_, message):
        if not message.from_user or not is_privileged(message.from_user.id):
            return await message.reply_text("◈ <b>𝗭𝘅𝗭𝗼𝗻𝗲 𝗔𝗰𝗰𝗲𝘀𝘀 𝗗𝗲𝗻𝗶𝗲𝗱</b>\n────────────────────────\n└ Owner or sudo users only.")

        is_add = message.command[0].startswith("auth")
        target_id = None

        if message.reply_to_message and message.reply_to_message.from_user:
            target_id = message.reply_to_message.from_user.id
        elif len(message.command) > 1 and message.command[1].lstrip("-").isdigit():
            target_id = int(message.command[1])
        else:
            target_id = message.chat.id

        bot_cfg = DbManager.get_bot_config()
        stored_auth = bot_cfg.get("auth_chats", [])
        if not isinstance(stored_auth, (list, tuple, set)):
            stored_auth = str(stored_auth or "").replace(",", " ").split()
        auth_list = [
            int(value) for value in stored_auth
            if str(value).lstrip("-").isdigit()
        ]

        if is_add:
            if target_id not in auth_list:
                auth_list.append(target_id)
                DbManager.update_bot_config("auth_chats", auth_list)
            status = f"Authorized ID: <code>{target_id}</code>"
        else:
            if target_id in auth_list:
                auth_list.remove(target_id)
                DbManager.update_bot_config("auth_chats", auth_list)
            status = f"Removed Authorization: <code>{target_id}</code>"

        await message.reply_text(f"◈ <b>𝗭𝘅𝗭𝗼𝗻𝗲 𝗔𝗰𝗰𝗲𝘀𝘀 𝗖𝗼𝗻𝘁𝗿𝗼𝗹</b>\n────────────────────────\n└ {status}")

    @bot.on_message(filters.command([f"addadmin{suffix}", f"rmadmin{suffix}"]))
    async def admin_cmd(_, message):
        if not message.from_user or not is_privileged(message.from_user.id):
            return await message.reply_text("◈ <b>𝗭𝘅𝗭𝗼𝗻𝗲 𝗔𝗰𝗰𝗲𝘀𝘀 𝗗𝗲𝗻𝗶𝗲𝗱</b>\n────────────────────────\n└ Owner or sudo users only.")

        is_add = message.command[0].startswith("addadmin")
        if message.reply_to_message and message.reply_to_message.from_user:
            target_id = message.reply_to_message.from_user.id
        elif len(message.command) > 1 and message.command[1].isdigit():
            target_id = int(message.command[1])
        else:
            return await message.reply_text("◈ <b>𝗭𝘅𝗭𝗼𝗻𝗲 𝗡𝗼𝘁𝗶𝗰𝗲</b>\n────────────────────────\n└ Reply to a user or provide User ID.")

        DbManager.update_user_data(target_id, {"is_admin": is_add})
        action_txt = "Promoted to Admin" if is_add else "Removed from Admin"
        await message.reply_text(f"◈ <b>𝗭𝘅𝗭𝗼𝗻𝗲 𝗔𝗱𝗺𝗶𝗻 𝗖𝗼𝗻𝘁𝗿𝗼𝗹</b>\n────────────────────────\n└ User <code>{target_id}</code>: {action_txt}")

    @bot.on_message(filters.command([f"log{suffix}"]))
    async def log_cmd(_, message):
        if not message.from_user or not is_privileged(message.from_user.id):
            return
        if os.path.exists("zxzone.log"):
            await message.reply_document("zxzone.log", caption="◈ <b>𝗭𝘅𝗭𝗼𝗻𝗲 𝗦𝘆𝘀𝘁𝗲𝗺 𝗟𝗼𝗴𝘀</b>")
        else:
            await message.reply_text("No log file found.")

    @bot.on_callback_query(filters.regex(r"^bs_"))
    async def bsetting_callbacks(_, query):
        if not is_privileged(query.from_user.id):
            return await query.answer("Owner Only Panel!", show_alert=True)

        _cancel_owner_input(query.from_user.id)
        data = query.data
        if data == "bs_close":
            await query.message.delete()

        elif data == "bs_main":
            text, buttons = build_bsetting_ui()
            await query.message.edit_text(text, reply_markup=buttons)

        elif data == "bs_toggles":
            text, buttons = build_toggles_ui()
            await query.message.edit_text(text, reply_markup=buttons)

        elif data.startswith("bs_tog_"):
            var_name = data.replace("bs_tog_", "")
            new_val = not getattr(ZxConfig, var_name, False)
            ZxConfig.set(var_name, new_val)
            DbManager.update_bot_config(var_name, new_val)
            text, buttons = build_toggles_ui()
            await query.message.edit_text(text, reply_markup=buttons)

        elif data == "bs_files":
            _cancel_owner_input(query.from_user.id)
            text, buttons = _owner_files_ui()
            await query.message.edit_text(text, reply_markup=buttons)

        elif data.startswith("bs_file_"):
            key = data.replace("bs_file_", "")
            if key in OWNER_FILES:
                text, buttons = _owner_file_panel(key)
                await query.message.edit_text(text, reply_markup=buttons)

        elif data.startswith("bs_upload_"):
            key = data.replace("bs_upload_", "")
            if key not in OWNER_FILES:
                return
            state = {"var": f"OWNER_FILE:{key}", "msg": query.message}
            OWNER_INPUT_STATE[query.from_user.id] = state
            name, _ = OWNER_FILES[key]
            await _start_owner_timeout(
                query.from_user.id,
                state,
                f"Send <code>{name}</code> as a document.\n"
                "The uploaded message will be deleted immediately.",
                InlineKeyboardMarkup([[InlineKeyboardButton("Cancel", callback_data="bs_files")]]),
            )

        elif data.startswith("bs_delete_"):
            key = data.replace("bs_delete_", "")
            if key in OWNER_FILES:
                path = OWNER_FILES[key][1]
                if os.path.isfile(path):
                    os.remove(path)
                if key == "accounts":
                    shutil.rmtree(os.path.abspath("accounts"), ignore_errors=True)
                    if os.path.isfile(OWNER_FILES["accounts"][1]):
                        os.remove(OWNER_FILES["accounts"][1])
            text, buttons = _owner_files_ui()
            await query.message.edit_text(text, reply_markup=buttons)

        elif data.startswith("bs_token"):
            if data == "bs_token_upload":
                if query.message.chat.id != query.from_user.id:
                    return await query.answer("Open /bsetting in private chat to upload a token.", show_alert=True)
                state = {"var": "GLOBAL_TOKEN", "msg": query.message}
                OWNER_INPUT_STATE[query.from_user.id] = state
                return await _start_owner_timeout(
                    query.from_user.id,
                    state,
                    "Send token.pickle as a document.",
                    InlineKeyboardMarkup([[InlineKeyboardButton("Cancel", callback_data="bs_token")]]),
                )
            if data == "bs_token_remove" and os.path.isfile(GLOBAL_TOKEN):
                os.remove(GLOBAL_TOKEN)
            text, buttons = build_token_ui()
            await query.message.edit_text(text, reply_markup=buttons)

        elif data == "bs_vars":
            btns = InlineKeyboardMarkup([
                [
                    InlineKeyboardButton("Cloud Folder ID", callback_data="bs_edit_CLOUD_FOLDER_ID"),
                    InlineKeyboardButton("Dump Channel", callback_data="bs_edit_EL_CHANNEL"),
                ],
                [
                    InlineKeyboardButton("Index URL", callback_data="bs_edit_DIRECT_INDEX_URL"),
                    InlineKeyboardButton("Force Sub ID", callback_data="bs_edit_FORCE_SUB_CHANNEL"),
                ],
                [
                    InlineKeyboardButton("Status Refresh (sec)", callback_data="bs_edit_STATUS_REFRESH_SEC"),
                    InlineKeyboardButton("Header Text", callback_data="bs_edit_BOT_HEADER_TEXT"),
                ],
                [InlineKeyboardButton("Back", callback_data="bs_main")],
            ])
            await query.message.edit_text(
                "◈ <b>𝗭𝘅𝗭𝗼𝗻𝗲 𝗘𝗱𝗶𝘁 𝗩𝗮𝗿𝗶𝗮𝗯𝗹𝗲𝘀</b>\n"
                "────────────────────────\n"
                "└ Select a variable to update live:",
                reply_markup=btns,
            )

        elif data.startswith("bs_edit_"):
            var_name = data.replace("bs_edit_", "")
            state = {"var": var_name, "msg": query.message}
            OWNER_INPUT_STATE[query.from_user.id] = state
            await _start_owner_timeout(
                query.from_user.id,
                state,
                "◈ <b>𝗭𝘅𝗭𝗼𝗻𝗲 𝗨𝗽𝗱𝗮𝘁𝗲 𝗩𝗮𝗿𝗶𝗮𝗯𝗹𝗲</b>\n"
                "────────────────────────\n"
                f"┌ Target : <code>{var_name}</code>\n"
                "└ Send new value now (or <code>none</code> to clear):",
                InlineKeyboardMarkup([[InlineKeyboardButton("Cancel", callback_data="bs_vars")]]),
            )

    @bot.on_message(filters.private | filters.group, group=6)
    async def capture_owner_input(_, message):
        if not message.from_user or message.from_user.id not in OWNER_INPUT_STATE:
            return
        state = OWNER_INPUT_STATE.get(message.from_user.id)
        var_name = state["var"]
        panel_msg = state["msg"]

        if var_name.startswith("OWNER_FILE:"):
            key = var_name.split(":", 1)[1]
            name, path = OWNER_FILES[key]
            if not message.document:
                return await message.reply_text(f"Please send {name} as a document.")
            os.makedirs(os.path.dirname(path), exist_ok=True)
            incoming = path + ".new"
            await message.download(file_name=incoming)
            try:
                if key == "token":
                    load_token(incoming)
                if key == "accounts":
                    with zipfile.ZipFile(incoming) as archive:
                        json_names = [n for n in archive.namelist() if n.lower().endswith(".json")]
                        if not json_names:
                            raise RuntimeError("accounts.zip must contain at least one .json service account.")
                    accounts_dir = os.path.abspath("accounts")
                    shutil.rmtree(accounts_dir, ignore_errors=True)
                    os.makedirs(accounts_dir, exist_ok=True)
                    with zipfile.ZipFile(incoming) as archive:
                        archive.extractall(accounts_dir)
            except Exception as exc:
                if os.path.isfile(incoming):
                    os.remove(incoming)
                return await message.reply_text(f"Invalid {name}: {str(exc)[:300]}")
            os.replace(incoming, path)
            _cancel_owner_input(message.from_user.id)
            try:
                await message.delete()
            except Exception:
                pass
            text, buttons = _owner_file_panel(key)
            return await panel_msg.edit_text(text, reply_markup=buttons)

        if var_name == "GLOBAL_TOKEN":
            if message.chat.id == message.from_user.id and message.document:
                return await save_global_token(message, panel_msg)
            return

        raw_val = (message.text or "").strip()
        if not raw_val or raw_val.startswith("/"):
            return
        if raw_val.lower() == "none":
            val = ""
        elif var_name == "STATUS_REFRESH_SEC" and raw_val.isdigit():
            val = max(3, int(raw_val))
        else:
            val = raw_val

        ZxConfig.set(var_name, val)
        DbManager.update_bot_config(var_name, val)
        _cancel_owner_input(message.from_user.id)

        try:
            await message.delete()
        except Exception:
            pass

        text, buttons = build_bsetting_ui()
        await panel_msg.edit_text(text, reply_markup=buttons)
