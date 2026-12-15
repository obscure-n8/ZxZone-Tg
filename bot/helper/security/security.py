import shutil
from bot.core.config_manager import ZxConfig
from bot.core.db_manager import DbManager

def is_owner(user_id: int) -> bool:
    return user_id == ZxConfig.OWNER_ID

def is_admin(user_id: int) -> bool:
    if is_owner(user_id):
        return True
    admins = [int(x) for x in str(ZxConfig.ADMIN_USERS).split() if x.isdigit()]
    if user_id in admins:
        return True
    user_data = DbManager.get_user_data(user_id)
    return bool(user_data.get("is_admin", False))

def is_authorized(message) -> bool:
    user_id = message.from_user.id if message.from_user else 0
    chat_id = message.chat.id

    if is_admin(user_id):
        return True

    allowed_chats = [int(x) for x in str(ZxConfig.ALLOWED_GROUPS).split() if x.lstrip("-").isdigit()]
    if chat_id in allowed_chats or user_id in allowed_chats:
        return True

    # Check dynamic authorized chats/users from MongoDB
    bot_cfg = DbManager.get_bot_config()
    db_auth = bot_cfg.get("auth_chats", [])
    if chat_id in db_auth or user_id in db_auth:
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
