"""Single entry point: pick the right downloader for a URL."""
import aiohttp

from bot.core.config_manager import ZxConfig
from bot.helper.downloaders.gdrive_downloader import download_gdrive
from bot.helper.downloaders.http_downloader import download_files
from bot.helper.downloaders.mega_downloader import download_mega
from bot.helper.services.link_resolver import USER_AGENT, link_type, resolve

_LIMITS = {
    "gdrive": "CLOUD_LIMIT", "mega": "MEGA_LIMIT",
    "pixeldrain": "PIXELDRAIN_LIMIT", "gofile": "GOFILE_LIMIT",
}


async def download_link(url, dest, *, uid, user_data, reporter, size_guard, headers=None) -> str:
    """Return a file path, or a folder path for folder links.

    size_guard(limit_gb) returns a check(size) function that raises when too big.
    """
    kind = link_type(url)
    limit = getattr(ZxConfig, _LIMITS.get(kind, "DIRECT_LIMIT")) or ZxConfig.DIRECT_LIMIT
    check_size = size_guard(limit)
    await reporter.update("Resolving link")

    if kind == "mega":
        return await download_mega(url, dest, reporter, check_size)

    timeout = aiohttp.ClientTimeout(total=None, sock_connect=30, sock_read=300)
    request_headers = {"User-Agent": USER_AGENT, **(headers or {})}
    async with aiohttp.ClientSession(timeout=timeout, headers=request_headers) as session:
        if kind == "gdrive":
            return await download_gdrive(url, dest, uid, session, reporter, check_size)
        resolved = await resolve(url, session, user_data)
        return await download_files(
            resolved, dest, session, reporter, check_size,
            fallback=f"zx_file_{reporter.task['gid']}",
        )
