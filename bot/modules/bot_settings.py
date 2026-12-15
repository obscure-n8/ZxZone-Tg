import os
from wzgram import filters
from wzgram.types import InlineKeyboardMarkup, InlineKeyboardButton
from bot.core.config_manager import ZxConfig
from bot.core.db_manager import DbManager
from bot.core.zx_client import ZxClient
from bot.helper.security.security import is_owner
from bot.helper.files.user_files import GLOBAL_TOKEN
from bot.helper.downloaders.gdrive_downloader import load_token

OWNER_INPUT_STATE = {}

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
            InlineKeyboardButton("Drive token.pickle", callback_data="bs_token"),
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
        OWNER_INPUT_STATE[message.from_user.id] = {"var": "GLOBAL_TOKEN", "msg": panel}  # try again
        return await message.reply_text(f"{e}\nSend a valid token.pickle.")
    os.replace(incoming, GLOBAL_TOKEN)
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
        if not message.from_user or not is_owner(message.from_user.id):
            return await message.reply_text("◈ <b>𝗭𝘅𝗭𝗼𝗻𝗲 𝗔𝗰𝗰𝗲𝘀𝘀 𝗗𝗲𝗻𝗶𝗲𝗱</b>\n────────────────────────\n└ Only OWNER_ID can access /bsetting.")

        OWNER_INPUT_STATE.pop(message.from_user.id, None)
        text, buttons = build_bsetting_ui()
        await message.reply_text(text, reply_markup=buttons)

    @bot.on_message(filters.command([f"auth{suffix}", f"unauth{suffix}"]))
    async def auth_cmd(_, message):
        if not message.from_user or not is_owner(message.from_user.id):
            return await message.reply_text("◈ <b>𝗭𝘅𝗭𝗼𝗻𝗲 𝗔𝗰𝗰𝗲𝘀𝘀 𝗗𝗲𝗻𝗶𝗲𝗱</b>\n────────────────────────\n└ Owner only command.")

        is_add = message.command[0].startswith("auth")
        target_id = None

        if message.reply_to_message and message.reply_to_message.from_user:
            target_id = message.reply_to_message.from_user.id
        elif len(message.command) > 1 and message.command[1].lstrip("-").isdigit():
            target_id = int(message.command[1])
        else:
            target_id = message.chat.id

        bot_cfg = DbManager.get_bot_config()
        auth_list = list(bot_cfg.get("auth_chats", []))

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
        if not message.from_user or not is_owner(message.from_user.id):
            return await message.reply_text("◈ <b>𝗭𝘅𝗭𝗼𝗻𝗲 𝗔𝗰𝗰𝗲𝘀𝘀 𝗗𝗲𝗻𝗶𝗲𝗱</b>\n────────────────────────\n└ Owner only command.")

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
        if not message.from_user or not is_owner(message.from_user.id):
            return
        if os.path.exists("zxzone.log"):
            await message.reply_document("zxzone.log", caption="◈ <b>𝗭𝘅𝗭𝗼𝗻𝗲 𝗦𝘆𝘀𝘁𝗲𝗺 𝗟𝗼𝗴𝘀</b>")
        else:
            await message.reply_text("No log file found.")

    @bot.on_callback_query(filters.regex(r"^bs_"))
    async def bsetting_callbacks(_, query):
        if not is_owner(query.from_user.id):
            return await query.answer("Owner Only Panel!", show_alert=True)

        data = query.data
        if data == "bs_close":
            OWNER_INPUT_STATE.pop(query.from_user.id, None)
            await query.message.delete()

        elif data == "bs_main":
            OWNER_INPUT_STATE.pop(query.from_user.id, None)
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

        elif data.startswith("bs_token"):
            OWNER_INPUT_STATE.pop(query.from_user.id, None)
            if data == "bs_token_upload":
                if query.message.chat.id != query.from_user.id:
                    return await query.answer("Open /bsetting in private chat to upload a token.", show_alert=True)
                OWNER_INPUT_STATE[query.from_user.id] = {"var": "GLOBAL_TOKEN", "msg": query.message}
                return await query.message.edit_text(
                    "Send token.pickle as a document.",
                    reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("Cancel", callback_data="bs_token")]]),
                )
            if data == "bs_token_remove" and os.path.isfile(GLOBAL_TOKEN):
                os.remove(GLOBAL_TOKEN)
            text, buttons = build_token_ui()
            await query.message.edit_text(text, reply_markup=buttons)

        elif data == "bs_vars":
            OWNER_INPUT_STATE.pop(query.from_user.id, None)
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
            OWNER_INPUT_STATE[query.from_user.id] = {"var": var_name, "msg": query.message}
            await query.message.edit_text(
                "◈ <b>𝗭𝘅𝗭𝗼𝗻𝗲 𝗨𝗽𝗱𝗮𝘁𝗲 𝗩𝗮𝗿𝗶𝗮𝗯𝗹𝗲</b>\n"
                "────────────────────────\n"
                f"┌ Target : <code>{var_name}</code>\n"
                "└ Send new value now (or <code>none</code> to clear):",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("Cancel", callback_data="bs_vars")]]),
            )

    @bot.on_message(filters.private | filters.group, group=6)
    async def capture_owner_input(_, message):
        if not message.from_user or message.from_user.id not in OWNER_INPUT_STATE:
            return
        state = OWNER_INPUT_STATE.pop(message.from_user.id)
        var_name = state["var"]
        panel_msg = state["msg"]

        if var_name == "GLOBAL_TOKEN":
            if message.chat.id == message.from_user.id and message.document:
                return await save_global_token(message, panel_msg)
            if not (message.text or "").startswith("/"):
                OWNER_INPUT_STATE[message.from_user.id] = state  # keep waiting
            return

        raw_val = (message.text or "").strip()
        if raw_val.lower() == "none":
            val = ""
        elif var_name == "STATUS_REFRESH_SEC" and raw_val.isdigit():
            val = max(3, int(raw_val))
        else:
            val = raw_val

        ZxConfig.set(var_name, val)
        DbManager.update_bot_config(var_name, val)

        try:
            await message.delete()
        except Exception:
            pass

        text, buttons = build_bsetting_ui()
        await panel_msg.edit_text(text, reply_markup=buttons)
