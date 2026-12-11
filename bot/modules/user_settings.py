import os
from wzgram import filters
from wzgram.types import InlineKeyboardMarkup, InlineKeyboardButton
from bot.core.config_manager import ZxConfig
from bot.core.db_manager import DbManager
from bot.core.zx_client import ZxClient
from bot.helper.security import is_authorized
from bot.helper.utils import format_size

USER_INPUT_STATE = {}
THUMB_DIR = "thumbnails"
os.makedirs(THUMB_DIR, exist_ok=True)

def build_usetting_ui(user) -> tuple[str, InlineKeyboardMarkup]:
    uid = user.id
    data = DbManager.get_user_data(uid)

    as_media = data.get("upload_as_media", ZxConfig.UPLOAD_AS_MEDIA)
    mode_str = "Media (Video/Audio)" if as_media else "Document"

    thumb_path = os.path.join(THUMB_DIR, f"{uid}.jpg")
    has_thumb = os.path.exists(thumb_path) or bool(data.get("thumb_file_id"))
    thumb_str = "Custom Set" if has_thumb else "Not Set"

    prefix = data.get("file_prefix") or ZxConfig.FILE_PREFIX or "None"
    suffix = data.get("file_suffix") or ZxConfig.FILE_SUFFIX or "None"

    split_bytes = data.get("split_size", ZxConfig.DEFAULT_SPLIT_SIZE)
    split_str = format_size(split_bytes)

    equal_splits = data.get("equal_splits", ZxConfig.EQUAL_PARTS)
    equal_str = "Enabled" if equal_splits else "Disabled"

    leech_dest = data.get("leech_dest", "Current Chat")

    text = (
        "◈ <b>𝗭𝘅𝗭𝗼𝗻𝗲 𝗨𝘀𝗲𝗿 𝗦𝗲𝘁𝘁𝗶𝗻𝗴𝘀</b>\n"
        "────────────────────────\n"
        f"┌ User         : {user.mention}\n"
        f"├ Upload Mode  : <code>{mode_str}</code>\n"
        f"├ Custom Thumb : <code>{thumb_str}</code>\n"
        f"├ File Prefix  : <code>{prefix}</code>\n"
        f"├ File Suffix  : <code>{suffix}</code>\n"
        f"├ Split Size   : <code>{split_str}</code>\n"
        f"├ Equal Splits : <code>{equal_str}</code>\n"
        f"└ Leech Dest   : <code>{leech_dest}</code>"
    )

    buttons = InlineKeyboardMarkup([
        [
            InlineKeyboardButton(f"Upload As: {'Media' if as_media else 'Doc'}", callback_data=f"us_media_{uid}"),
            InlineKeyboardButton("Thumbnail", callback_data=f"us_thumb_menu_{uid}"),
        ],
        [
            InlineKeyboardButton("Prefix", callback_data=f"us_ask_prefix_{uid}"),
            InlineKeyboardButton("Suffix", callback_data=f"us_ask_suffix_{uid}"),
        ],
        [
            InlineKeyboardButton("Split Size", callback_data=f"us_ask_split_{uid}"),
            InlineKeyboardButton(f"Equal Splits: {'On' if equal_splits else 'Off'}", callback_data=f"us_equal_{uid}"),
        ],
        [
            InlineKeyboardButton("Leech Destination", callback_data=f"us_ask_dest_{uid}"),
        ],
        [
            InlineKeyboardButton("Reset All", callback_data=f"us_reset_{uid}"),
            InlineKeyboardButton("Close", callback_data=f"us_close_{uid}"),
        ],
    ])
    return text, buttons

def load_usetting_handlers():
    bot = ZxClient.bot
    suffix = ZxConfig.CMD_SUFFIX

    @bot.on_message(filters.command([f"usetting{suffix}"]))
    async def usetting_cmd(_, message):
        if not is_authorized(message):
            return await message.reply_text("◈ <b>𝗭𝘅𝗭𝗼𝗻𝗲 𝗔𝗰𝗰𝗲𝘀𝘀 𝗗𝗲𝗻𝗶𝗲𝗱</b>\n────────────────────────\n└ Unauthorized User.")

        USER_INPUT_STATE.pop(message.from_user.id, None)
        text, buttons = build_usetting_ui(message.from_user)
        await message.reply_text(text, reply_markup=buttons)

    @bot.on_callback_query(filters.regex(r"^us_"))
    async def usetting_callbacks(_, query):
        parts = query.data.split("_")
        target_uid = int(parts[-1])

        if query.from_user.id != target_uid:
            return await query.answer("This settings menu belongs to another user!", show_alert=True)

        action = "_".join(parts[1:-1])
        data = DbManager.get_user_data(target_uid)

        if action == "close":
            USER_INPUT_STATE.pop(target_uid, None)
            await query.message.delete()

        elif action == "main":
            USER_INPUT_STATE.pop(target_uid, None)
            text, buttons = build_usetting_ui(query.from_user)
            await query.message.edit_text(text, reply_markup=buttons)

        elif action == "media":
            current = data.get("upload_as_media", ZxConfig.UPLOAD_AS_MEDIA)
            DbManager.update_user_data(target_uid, {"upload_as_media": not current})
            text, buttons = build_usetting_ui(query.from_user)
            await query.message.edit_text(text, reply_markup=buttons)

        elif action == "equal":
            current = data.get("equal_splits", ZxConfig.EQUAL_PARTS)
            DbManager.update_user_data(target_uid, {"equal_splits": not current})
            text, buttons = build_usetting_ui(query.from_user)
            await query.message.edit_text(text, reply_markup=buttons)

        elif action == "reset":
            USER_INPUT_STATE.pop(target_uid, None)
            DbManager.reset_user_data(target_uid)
            thumb_path = os.path.join(THUMB_DIR, f"{target_uid}.jpg")
            if os.path.exists(thumb_path):
                os.remove(thumb_path)
            await query.answer("All settings reset to default!", show_alert=True)
            text, buttons = build_usetting_ui(query.from_user)
            await query.message.edit_text(text, reply_markup=buttons)

        elif action == "thumb_menu":
            thumb_path = os.path.join(THUMB_DIR, f"{target_uid}.jpg")
            has_thumb = os.path.exists(thumb_path) or bool(data.get("thumb_file_id"))
            btns = [
                [InlineKeyboardButton("Set Thumbnail", callback_data=f"us_ask_thumb_{target_uid}")],
            ]
            if has_thumb:
                btns.append([
                    InlineKeyboardButton("View Thumbnail", callback_data=f"us_view_thumb_{target_uid}"),
                    InlineKeyboardButton("Delete Thumbnail", callback_data=f"us_del_thumb_{target_uid}"),
                ])
            btns.append([InlineKeyboardButton("Back", callback_data=f"us_main_{target_uid}")])

            await query.message.edit_text(
                "◈ <b>𝗭𝘅𝗭𝗼𝗻𝗲 𝗧𝗵𝘂𝗺𝗯𝗻𝗮𝗶𝗹 𝗦𝗲𝘁𝘁𝗶𝗻𝗴𝘀</b>\n"
                "────────────────────────\n"
                f"┌ Status : <code>{'Custom Thumbnail Active' if has_thumb else 'No Thumbnail Set'}</code>\n"
                "└ Action : Choose an option below",
                reply_markup=InlineKeyboardMarkup(btns),
            )

        elif action == "view_thumb":
            thumb_path = os.path.join(THUMB_DIR, f"{target_uid}.jpg")
            file_id = data.get("thumb_file_id")
            if os.path.exists(thumb_path):
                await query.message.reply_photo(thumb_path, caption="◈ <b>Current Custom Thumbnail</b>")
            elif file_id:
                await query.message.reply_photo(file_id, caption="◈ <b>Current Custom Thumbnail</b>")
            else:
                await query.answer("No thumbnail found!", show_alert=True)

        elif action == "del_thumb":
            thumb_path = os.path.join(THUMB_DIR, f"{target_uid}.jpg")
            if os.path.exists(thumb_path):
                os.remove(thumb_path)
            DbManager.update_user_data(target_uid, {"thumb_file_id": ""})
            await query.answer("Thumbnail deleted!", show_alert=True)
            text, buttons = build_usetting_ui(query.from_user)
            await query.message.edit_text(text, reply_markup=buttons)

        elif action.startswith("ask_"):
            field = action.replace("ask_", "")
            USER_INPUT_STATE[target_uid] = {"field": field, "msg": query.message}
            prompts = {
                "thumb": "Send a photo now to set it as your custom thumbnail.",
                "prefix": "Send the text you want to add BEFORE every filename (or send <code>none</code> to clear).",
                "suffix": "Send the text you want to add AFTER every filename (or send <code>none</code> to clear).",
                "split": "Send custom split size in MB (e.g., <code>500</code> or <code>1900</code>).",
                "dest": "Send target Chat/Channel ID (e.g., <code>-100123456789</code>) or <code>none</code> for current chat.",
            }
            await query.message.edit_text(
                "◈ <b>𝗭𝘅𝗭𝗼𝗻𝗲 𝗔𝘄𝗮𝗶𝘁𝗶𝗻𝗴 𝗜𝗻𝗽𝘂𝘁</b>\n"
                "────────────────────────\n"
                f"└ {prompts.get(field, 'Send your value now.')}",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("Cancel", callback_data=f"us_main_{target_uid}")]]),
            )

    @bot.on_message(filters.private | filters.group, group=5)
    async def capture_user_input(_, message):
        if not message.from_user:
            return
        uid = message.from_user.id
        if uid not in USER_INPUT_STATE:
            return

        state = USER_INPUT_STATE.pop(uid)
        field = state["field"]
        panel_msg = state["msg"]

        if field == "thumb":
            if not message.photo:
                return await message.reply_text("Invalid input! Please send a valid photo.")
            thumb_path = os.path.join(THUMB_DIR, f"{uid}.jpg")
            await message.download(file_name=thumb_path)
            DbManager.update_user_data(uid, {"thumb_file_id": message.photo.file_id})

        elif field == "prefix":
            val = "" if (message.text or "").lower() == "none" else (message.text or "").strip()
            DbManager.update_user_data(uid, {"file_prefix": val})

        elif field == "suffix":
            val = "" if (message.text or "").lower() == "none" else (message.text or "").strip()
            DbManager.update_user_data(uid, {"file_suffix": val})

        elif field == "split":
            try:
                mb = int((message.text or "").strip())
                if mb < 10:
                    raise ValueError
                DbManager.update_user_data(uid, {"split_size": mb * 1024 * 1024})
            except ValueError:
                return await message.reply_text("Invalid number! Please enter size in MB (minimum 10).")

        elif field == "dest":
            txt = (message.text or "").strip()
            val = "Current Chat" if txt.lower() == "none" else txt
            DbManager.update_user_data(uid, {"leech_dest": val})

        try:
            await message.delete()
        except Exception:
            pass

        text, buttons = build_usetting_ui(message.from_user)
        await panel_msg.edit_text(text, reply_markup=buttons)
