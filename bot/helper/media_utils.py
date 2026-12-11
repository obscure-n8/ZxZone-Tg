import os
import json
import math
import asyncio
from bot import LOGGER

VIDEO_EXTS = (".mp4", ".mkv", ".avi", ".mov", ".webm", ".flv", ".wmv", ".m4v")
AUDIO_EXTS = (".mp3", ".m4a", ".flac", ".wav", ".ogg", ".opus", ".aac")

def is_video(file_path: str) -> bool:
    return file_path.lower().endswith(VIDEO_EXTS)

def is_audio(file_path: str) -> bool:
    return file_path.lower().endswith(AUDIO_EXTS)

async def get_media_info(file_path: str) -> tuple[int, int, int]:
    """Returns (duration, width, height) using ffprobe."""
    cmd = [
        "ffprobe", "-v", "quiet", "-print_format", "json",
        "-show_format", "-show_streams", file_path
    ]
    proc = await asyncio.create_subprocess_exec(
        *cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
    )
    stdout, _ = await proc.communicate()
    duration, width, height = 0, 0, 0
    try:
        data = json.loads(stdout.decode())
        duration = int(float(data.get("format", {}).get("duration", 0)))
        for stream in data.get("streams", []):
            if stream.get("codec_type") == "video":
                width = int(stream.get("width", 0))
                height = int(stream.get("height", 0))
                break
    except Exception as e:
        LOGGER.warning(f"ffprobe failed: {e}")
    return duration, width, height

async def take_thumbnail(video_path: str, out_dir: str, duration: int) -> str | None:
    """Captures a thumbnail frame from the middle of the video."""
    thumb_path = os.path.join(out_dir, "zx_auto_thumb.jpg")
    seek_sec = max(1, duration // 2) if duration > 2 else 1
    cmd = [
        "ffmpeg", "-y", "-ss", str(seek_sec), "-i", video_path,
        "-vframes", "1", "-vf", "scale=320:-1", thumb_path
    ]
    proc = await asyncio.create_subprocess_exec(
        *cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
    )
    await proc.communicate()
    return thumb_path if os.path.exists(thumb_path) else None

async def split_file(file_path: str, max_size: int, equal_splits: bool = False) -> list[str]:
    """Splits files larger than max_size into uploadable parts."""
    total_size = os.path.getsize(file_path)
    if total_size <= max_size:
        return [file_path]

    parts = math.ceil(total_size / max_size)
    part_limit = math.ceil(total_size / parts) if equal_splits else max_size

    LOGGER.info(f"Splitting {os.path.basename(file_path)} into {parts} parts...")
    part_paths = []
    chunk_size = 1024 * 1024 * 10  # 10MB read/write buffer

    with open(file_path, "rb") as src:
        for i in range(1, parts + 1):
            part_name = f"{file_path}.part{i:03d}"
            written = 0
            with open(part_name, "wb") as dst:
                while written < part_limit:
                    to_read = min(chunk_size, part_limit - written)
                    buf = src.read(to_read)
                    if not buf:
                        break
                    dst.write(buf)
                    written += len(buf)
            part_paths.append(part_name)

    os.remove(file_path)
    return part_paths
