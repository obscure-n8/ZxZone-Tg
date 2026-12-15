import shutil
import re
from bot.core.config_manager import ZxConfig
from bot.core.db_manager import DbManager

_AUTHORIZED_CHAT_IDS: set[int] = set()


def _configured_ids(value) -> set[int]:
    if isinstance(value, (list, tuple, set)):
        values = value
    else:
        values = re.findall(r"-?\d+", str(value or ""))
    return {int(item) for item in values if str(item).lstrip("-").isdigit()}


def _message_id(value) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def update_authorized_chat(chat_id: int, authorized: bool) -> None:
    """Persist an authorized chat when possible and retain it for this process."""
    chat_id = _message_id(chat_id)
    if not chat_id:
        raise ValueError("A valid chat ID is required.")

    bot_cfg = DbManager.get_bot_config()
    auth_chats = _configured_ids(bot_cfg.get("auth_chats", []))
    if authorized:
        auth_chats.add(chat_id)
        _AUTHORIZED_CHAT_IDS.add(chat_id)
    else:
        auth_chats.discard(chat_id)
        _AUTHORIZED_CHAT_IDS.discard(chat_id)

    DbManager.update_bot_config("auth_chats", sorted(auth_chats))


def is_owner(user_id: int) -> bool:
    user_id = _message_id(user_id)
    return bool(user_id and ZxConfig.OWNER_ID and user_id == _message_id(ZxConfig.OWNER_ID))


def is_sudo(user_id: int) -> bool:
    user_id = _message_id(user_id)
    return bool(user_id and user_id in _configured_ids(ZxConfig.SUDO_USERS))


def is_privileged(user_id: int) -> bool:
    return is_owner(user_id) or is_sudo(user_id)


def is_admin(user_id: int) -> bool:
    user_id = _message_id(user_id)
    if is_privileged(user_id):
        return True
    if user_id in _configured_ids(ZxConfig.ADMIN_USERS):
        return True
    user_data = DbManager.get_user_data(user_id)
    return bool(user_data.get("is_admin", False))


def is_authorized(message) -> bool:
    user_id = _message_id(message.from_user.id) if message.from_user else 0
    chat_id = _message_id(message.chat.id)

    if is_privileged(user_id) or is_admin(user_id):
        return True

    config_chat_ids = _configured_ids(ZxConfig.ALLOWED_GROUPS)
    config_chat_ids.update(_configured_ids(ZxConfig.AUTHORIZED_CHATS))
    config_user_ids = _configured_ids(ZxConfig.AUTHORIZED_USERS)
    if user_id in config_user_ids or user_id in config_chat_ids:
        return True

    bot_cfg = DbManager.get_bot_config()
    auth_ids = _configured_ids(bot_cfg.get("auth_chats", []))
    authorized_chat_ids = _AUTHORIZED_CHAT_IDS | config_chat_ids | auth_ids
    for key in ("auth_chats", "authorized_chats", "authorized_groups"):
        authorized_chat_ids.update(_configured_ids(bot_cfg.get(key, [])))

    authorized_user_ids = config_user_ids
    authorized_user_ids.update(chat_id for chat_id in _AUTHORIZED_CHAT_IDS | auth_ids if chat_id > 0)
    for key in ("auth_users", "authorized_users"):
        authorized_user_ids.update(_configured_ids(bot_cfg.get(key, [])))

    chat_type = str(getattr(message.chat, "type", "")).lower().rsplit(".", 1)[-1]
    if chat_type in ("group", "supergroup"):
        if chat_id in authorized_chat_ids:
            return True

    if user_id in authorized_user_ids:
        return True

    return False


def check_storage_and_limit(file_size: int, limit_gb: float) -> tuple[bool, str]:
    free_bytes = shutil.disk_usage(".").free
    min_free_bytes = ZxConfig.MIN_FREE_DISK_GB * (1024 ** 3)
    if free_bytes < min_free_bytes:
        free_gb = free_bytes / (1024 ** 3)
        return False, f"Low server disk space (Free: {free_gb:.2f} GB, Required: {ZxConfig.MIN_FREE_DISK_GB} GB)"

    if limit_gb > 0 and file_size > (limit_gb * (1024 ** 3)):
        file_gb = file_size / (1024 ** 3)
        return False, f"File size ({file_gb:.2f} GB) exceeds allowed limit ({limit_gb} GB)"

    return True, ""
