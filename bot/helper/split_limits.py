"""Telegram upload limits for split sizes.

Telegram's "2GB" is 2000 MiB (2097152000 bytes, shown as 1.95 GB) and the Premium
"4GB" is 4000 MiB (4194304000 bytes, shown as 3.91 GB). A part may never be larger.
"""
from bot.core.config_manager import ZxConfig
from bot.core.zx_client import ZxClient

TG_MAX = 2000 * 1024 * 1024          # 2097152000 bytes = 1.95 GB
TG_PREMIUM_MAX = 4000 * 1024 * 1024  # 4194304000 bytes = 3.91 GB

_GIB = 1024 ** 3


def uploads_with_premium(uploader=None):
    """4GB parts only go through the Premium user session (USER_TRANSMISSION on)."""
    user = ZxClient.user
    if not (user and ZxClient.IS_PREMIUM_USER):
        return False
    if uploader is not None:
        return uploader is user
    return bool(ZxConfig.USER_TRANSMISSION)


def max_split(uploader=None):
    return TG_PREMIUM_MAX if uploads_with_premium(uploader) else TG_MAX


def normalize(size):
    """'2GB' and '4GB' mean Telegram's limits: 1.95 GB and 3.91 GB."""
    size = int(size or 0)
    if size == 2 * _GIB:
        return TG_MAX
    if size == 4 * _GIB:
        return TG_PREMIUM_MAX
    return size


def split_size(user_data=None, override=None, uploader=None):
    """The part size of a task: -sp, else /us, else DEFAULT_SPLIT_SIZE, never above the limit."""
    user_data = user_data or {}
    limit = max_split(uploader)
    wanted = override or user_data.get("split_size")
    if not wanted:
        # The built-in default follows the uploader: 1.95 GB, or 3.91 GB with Premium.
        changed = int(ZxConfig.DEFAULT_SPLIT_SIZE or 0) not in (0, TG_MAX, 2 * _GIB)
        wanted = ZxConfig.DEFAULT_SPLIT_SIZE if changed else limit
    return min(normalize(wanted), limit)
