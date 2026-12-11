import time

def format_size(size_bytes: int) -> str:
    if not size_bytes or size_bytes < 0:
        return "0.00 B"
    units = ["B", "KB", "MB", "GB", "TB"]
    idx = 0
    while size_bytes >= 1024 and idx < len(units) - 1:
        size_bytes /= 1024.0
        idx += 1
    return f"{size_bytes:.2f} {units[idx]}"

def format_time(seconds: float) -> str:
    if not seconds or seconds <= 0:
        return "0s"
    seconds = int(seconds)
    m, s = divmod(seconds, 60)
    h, m = divmod(m, 60)
    if h > 0:
        return f"{h}h {m}m {s}s"
    elif m > 0:
        return f"{m}m {s}s"
    return f"{s}s"

def get_progress_bar(percentage: float, length: int = 16) -> str:
    filled = int(length * percentage // 100)
    filled = max(0, min(length, filled))
    return "■" * filled + "□" * (length - filled)
