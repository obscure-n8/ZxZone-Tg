"""Download Telegram media with live progress and working cancellation."""
import asyncio
import mimetypes

from wzgram import StopTransmission

from bot.helper.file_naming import sanitize_filename, split_ext

MEDIA_KINDS = ("document", "video", "audio", "photo", "animation", "voice", "video_note")

_DEFAULT_EXT = {
    "video": ".mp4", "audio": ".mp3", "photo": ".jpg", "animation": ".mp4",
    "voice": ".ogg", "video_note": ".mp4",
}


def get_media(message):
    """Return (kind, media) for a message, or (None, None)."""
    if message:
        for kind in MEDIA_KINDS:
            media = getattr(message, kind, None)
            if media:
                return kind, media
    return None, None


def media_filename(kind: str, media) -> str:
    """Telegram's file name, or a generated one with the right extension."""
    name = getattr(media, "file_name", None)
    if name and split_ext(name)[1]:
        return sanitize_filename(name)
    mime = getattr(media, "mime_type", None) or ""
    ext = _DEFAULT_EXT.get(kind) or mimetypes.guess_extension(mime) or ""
    stem = name or f"{kind}_{getattr(media, 'file_unique_id', 'file')}"
    return sanitize_filename(stem + ext)


async def download_telegram_media(message, destination: str, reporter) -> str:
    async def on_progress(current, total):
        # wzgram only stops a transfer on StopTransmission; other errors are just logged.
        if reporter.cancelled:
            raise StopTransmission
        await reporter.update("Downloading", current, total, engine="Telegram")

    path = await message.download(file_name=destination, progress=on_progress)
    if reporter.cancelled:
        raise asyncio.CancelledError
    if not path:
        raise RuntimeError("Telegram download failed. Please try again.")
    return path
