"""Task registry and exactly one auto-refreshing status message per chat.

Tasks only write their progress into their dict. All Telegram calls for the status
message happen here, under a per-chat lock, so messages are never duplicated and the
edit rate does not grow with the number of tasks.
"""
import asyncio
import time

from wzgram.errors import FloodWait, MessageIdInvalid, MessageNotModified

from bot import LOGGER
from bot.core.config_manager import ZxConfig
from bot.core.zx_client import ZxClient
from bot.helper.status.status_ui import build_status_text, page_count, status_keyboard

TASKS: dict[str, dict] = {}  # gid -> task, in start order
_CHATS: dict[int, "_ChatStatus"] = {}


class _ChatStatus:
    def __init__(self):
        self.lock = asyncio.Lock()
        self.message = None
        self.source = None  # latest command, so the status lands in the same forum topic
        self.page = 0
        self.loop = None
        self.blocked_until = 0.0  # set after a FloodWait


def _state(chat_id: int) -> _ChatStatus:
    return _CHATS.setdefault(chat_id, _ChatStatus())


def chat_tasks(chat_id: int) -> list:
    return [task for task in TASKS.values() if task["chat_id"] == chat_id]


def _render(chat_id: int, state: _ChatStatus, tasks: list):
    pages = page_count(len(tasks))
    state.page = min(state.page, pages - 1)  # a page may vanish when tasks finish
    return build_status_text(tasks, state.page), status_keyboard(state.page, pages)


async def _delete(state: _ChatStatus):
    message, state.message = state.message, None
    if message:
        try:
            await message.delete()
        except Exception as e:
            LOGGER.warning(f"Could not delete status message: {e}")


async def _send(chat_id: int, state: _ChatStatus):
    """Caller holds the lock."""
    tasks = chat_tasks(chat_id)
    if not tasks or time.monotonic() < state.blocked_until:
        return
    text, markup = _render(chat_id, state, tasks)
    try:
        try:
            state.message = await state.source.reply_text(text, reply_markup=markup)
        except FloodWait:
            raise
        except Exception:  # the command message was deleted
            state.message = await ZxClient.bot.send_message(chat_id, text, reply_markup=markup)
    except FloodWait as e:
        state.blocked_until = time.monotonic() + int(e.value)
    except Exception as e:
        LOGGER.warning(f"Could not send status message: {e}")


async def refresh(chat_id: int):
    """Edit the chat's status, send it if missing, delete it if no task is left."""
    state = _state(chat_id)
    async with state.lock:
        tasks = chat_tasks(chat_id)
        if not tasks:
            state.page = 0
            return await _delete(state)
        if time.monotonic() < state.blocked_until:
            return
        if not state.message:
            return await _send(chat_id, state)
        text, markup = _render(chat_id, state, tasks)
        try:
            await state.message.edit_text(text, reply_markup=markup)
        except MessageNotModified:
            pass
        except FloodWait as e:
            state.blocked_until = time.monotonic() + int(e.value)
        except MessageIdInvalid:  # someone deleted it: send a new one next time
            state.message = None
        except Exception as e:
            LOGGER.warning(f"Could not update status message: {e}")


async def _refresh_loop(chat_id: int):
    while chat_tasks(chat_id):
        await asyncio.sleep(max(3, ZxConfig.STATUS_REFRESH_SEC))
        try:
            await refresh(chat_id)
        except Exception:
            LOGGER.exception("Status refresh failed")


async def _repost(chat_id: int):
    state = _state(chat_id)
    async with state.lock:
        await _delete(state)
        await _send(chat_id, state)
    if state.loop is None or state.loop.done():
        state.loop = asyncio.create_task(_refresh_loop(chat_id))


async def add(task: dict, source):
    """Register a task and move the chat's status message to the bottom."""
    task.setdefault("started_at", time.time())  # the card's "Past" line
    TASKS[task["gid"]] = task
    _state(task["chat_id"]).source = source
    # Shielded: cancelling the task mid-send must not leave an untracked message.
    await asyncio.shield(_repost(task["chat_id"]))


async def show(chat_id: int, source):
    """Move the active chat status card to the bottom after /status."""
    state = _state(chat_id)
    state.source = source
    await asyncio.shield(_repost(chat_id))


async def remove(gid: str):
    """Forget a task and update its chat's status. Safe to call twice."""
    task = TASKS.pop(gid, None)
    if task:
        await asyncio.shield(refresh(task["chat_id"]))


async def change_page(message, step: int):
    """Handle a button press on a status message. Returns (page, pages) or None."""
    chat_id = message.chat.id
    state = _CHATS.get(chat_id)
    tasks = chat_tasks(chat_id)
    if not state or not state.message or state.message.id != message.id or not tasks:
        return None
    pages = page_count(len(tasks))
    state.page = (state.page + step) % pages
    await refresh(chat_id)
    return state.page, pages
