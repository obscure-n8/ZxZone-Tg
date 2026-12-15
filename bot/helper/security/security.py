import shutil
import re
from bot.core.config_manager import ZxConfig
from bot.core.db_manager import DbManager


def _configured_ids(value) -> set[int]:
    if isinstance(value, (list, tuple, set)):
        values = value
    else:
        values = re.findall(r"-?\d+", str(value or ""))
    return {int(item) for item in values if str(item).lstrip("-").isdigit()}


def is_owner(user_id: int) -> bool:
    return bool(user_id and ZxConfig.OWNER_ID and user_id == ZxConfig.OWNER_ID)


def is_sudo(user_id: int) -> bool:
    return bool(user_id and user_id in _configured_ids(ZxConfig.SUDO_USERS))


def is_privileged(user_id: int) -> bool:
    return is_owner(user_id) or is_sudo(user_id)


def is_admin(user_id: int) -> bool:
    if is_privileged(user_id):
        return True
    if user_id in _configured_ids(ZxConfig.ADMIN_USERS):
        return True
    user_data = DbManager.get_user_data(user_id)
    return bool(user_data.get("is_admin", False))


def is_authorized(message) -> bool:
    user_id = message.from_user.id if message.from_user else 0
    chat_id = message.chat.id

    if is_privileged(user_id) or is_admin(user_id):
        return True

    allowed_ids = _configured_ids(ZxConfig.ALLOWED_GROUPS)
    if chat_id in allowed_ids or user_id in allowed_ids:
        return True

    bot_cfg = DbManager.get_bot_config()
    authorized_ids = set()
    for key in ("auth_chats", "auth_users", "authorized_users"):
        authorized_ids.update(_configured_ids(bot_cfg.get(key, [])))
    if chat_id in authorized_ids or user_id in authorized_ids:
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
