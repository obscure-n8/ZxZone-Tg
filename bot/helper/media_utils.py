import os
import json
import math
import asyncio
import subprocess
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

async def split_file(file_path: str, max_size: int, equal_splits: bool = False, progress_callback=None) -> list[str]:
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
                    if progress_callback:
                        result = progress_callback(sum(os.path.getsize(x) for x in part_paths) + written, total_size)
                        if asyncio.iscoroutine(result):
                            await result
            part_paths.append(part_name)

    os.remove(file_path)
    return part_paths


async def split_video_media(file_path: str, max_size: int, progress_callback=None) -> list[str]:
    """Create independently playable video segments with stream-copy (no re-encode).

    Unlike byte splitting, each output is a valid media container. Segment duration
    is estimated from the source bitrate and each resulting part is size-checked.
    """
    total_size = os.path.getsize(file_path)
    if total_size <= max_size:
        return [file_path]

    duration, _, _ = await get_media_info(file_path)
    if duration <= 0:
        raise RuntimeError("Cannot split this video as playable media: duration could not be detected.")

    probe = await asyncio.create_subprocess_exec(
        "ffprobe", "-v", "error", "-show_entries", "format=bit_rate",
        "-of", "default=noprint_wrappers=1:nokey=1", file_path,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
    )
    out, _ = await probe.communicate()
    try:
        bitrate = int(out.decode().strip())
    except (ValueError, TypeError):
        bitrate = int((total_size * 8) / max(duration, 1))

    # Leave headroom for variable bitrate and keyframe-aligned segment boundaries.
    segment_seconds = max(10, int((max_size * 8 * 0.78) / max(bitrate, 1)))
    root, _source_ext = os.path.splitext(file_path)
    # Matroska is a safe container for stream-copy segments from common video sources.
    ext = ".mkv"
    output_pattern = f"{root}.media-part%03d{ext}"

    proc = await asyncio.create_subprocess_exec(
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", file_path,
        "-map", "0", "-c", "copy", "-f", "segment",
        "-segment_time", str(segment_seconds), "-reset_timestamps", "1",
        "-segment_format", "matroska", "-progress", "pipe:1", "-nostats",
        output_pattern, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
    )
    stderr_task = asyncio.create_task(proc.stderr.read())
    while True:
        line = await proc.stdout.readline()
        if not line:
            break
        if progress_callback and line.startswith(b"out_time_ms="):
            try:
                elapsed_us = int(line.split(b"=", 1)[1].strip())
                done = min(total_size, int(total_size * (elapsed_us / 1_000_000) / max(duration, 1)))
                result = progress_callback(done, total_size)
                if asyncio.iscoroutine(result):
                    await result
            except (ValueError, ZeroDivisionError):
                pass
    await proc.wait()
    stderr = await stderr_task
    if proc.returncode != 0:
        raise RuntimeError(f"Playable media splitting failed: {stderr.decode(errors='ignore')[-500:]}")

    parts = sorted(
        os.path.join(os.path.dirname(file_path), name)
        for name in os.listdir(os.path.dirname(file_path))
        if name.startswith(os.path.basename(root) + ".media-part") and name.endswith(ext)
    )
    if len(parts) < 2:
        raise RuntimeError("Media splitter did not create multiple playable parts.")

    oversized = [part for part in parts if os.path.getsize(part) > max_size]
    if oversized:
        raise RuntimeError("A media segment exceeded the Telegram upload limit. Reduce the configured split size and retry.")

    os.remove(file_path)
    return parts
