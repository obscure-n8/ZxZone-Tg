import html
import time
from bot.helper.common.utils import format_size, format_time


def safe_name(value):
    return html.escape(str(value or "Unknown"))


async def make_upload_reply_anchor(message, uploader, target_chat):
    """Return a message id that uploads can reply to in their destination chat."""
    if target_chat == message.chat.id:
        return message.id
    # Cross-chat replies need a local anchor. Do not create one if the source
    # message has already been deleted; the upload will be sent without a reply.
    try:
        original = await uploader.get_messages(message.chat.id, message.id)
        if not original or getattr(original, "empty", False):
            return None
    except Exception:
        return None
    user = message.from_user
    mention = user.mention if user else "User"
    source_text = message.text or message.caption or "Leech request"
    try:
        anchor = await uploader.send_message(
            chat_id=target_chat,
            text=f"Requested by {mention}\n<code>{html.escape(source_text[:800])}</code>",
            disable_web_page_preview=True,
        )
        return getattr(anchor, "id", None)
    except Exception:
        return None


async def send_task_completed(
    message, *, file_name, total_size, mode, started, user_mention, reply_markup=None,
):
    text = (
        "◈ <b>Name</b>  : " + f"<code>{safe_name(file_name)}</code>\n"
        "────────────────────────\n"
        f"├ <b>Size</b>  : {format_size(total_size)}\n"
        f"├ <b>Mode</b>  : {html.escape(mode)}\n"
        f"├ <b>Time</b>  : {format_time(time.time() - started)}\n"
        f"└ <b>User</b>  : {user_mention}"
    )
    try:
        return await message.reply_text(
            text, reply_to_message_id=message.id, reply_markup=reply_markup,
        )
    except Exception:
        return await message.reply_text(text, reply_markup=reply_markup)


async def send_task_failed(message, *, file_name, stage, reason, user_mention):
    text = (
        "◈ <b>Your Task has been Failed</b>\n"
        "────────────────────────\n"
        f"Name   : <code>{safe_name(file_name)}</code>\n"
        f"├ Stage  : {html.escape(str(stage or 'Processing'))}\n"
        f"├ Reason : <code>{safe_name(str(reason)[:700])}</code>\n"
        f"└ User   : {user_mention}"
    )
    try:
        return await message.reply_text(text, reply_to_message_id=message.id)
    except Exception:
        return await message.reply_text(text)


async def send_with_optional_reply(client, method_name, **kwargs):
    """Retry without a reply reference when the source message was deleted."""
    sender = getattr(client, method_name)
    try:
        return await sender(**kwargs)
    except Exception as exc:
        reason = str(exc).lower()
        reply_id = kwargs.get("reply_to_message_id")
        reply_missing = reply_id and (
            "reply message" in reason or "message to be replied" in reason
            or "reply_to_message_id" in reason or "message not found" in reason
            or "message_id_invalid" in reason
        )
        if not reply_missing:
            raise
        retry_kwargs = dict(kwargs)
        retry_kwargs.pop("reply_to_message_id", None)
        return await sender(**retry_kwargs)
