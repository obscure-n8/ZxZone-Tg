"""Writes stage progress into a task dict. status_manager displays it."""
import time

from bot.helper.utils import format_size, format_time


class TaskProgress:
    def __init__(self, task: dict):
        self.task = task
        self._stage = None
        self._started = time.monotonic()

    @property
    def cancelled(self) -> bool:
        return bool(self.task.get("cancelled"))

    async def update(self, stage, current=0, total=0, *, engine=None, percent_only=False):
        """With percent_only=True, current is a percentage (used for 7z)."""
        if self.cancelled:
            return
        now = time.monotonic()
        new_stage = stage != self._stage
        if new_stage:
            self._stage, self._started = stage, now
        if engine:
            self.task["engine_name"] = engine
        elapsed = max(now - self._started, 0.01)

        if percent_only:
            pct = current
            done = f"{current:.0f}%"
            size = format_size(total) if total else "Unknown"
            speed = 0
            eta = elapsed * (100 - current) / current if current else 0
        else:
            pct = current * 100 / total if total else 0
            done = format_size(current)
            size = format_size(total) if total else "Unknown"
            speed = 0 if new_stage else current / elapsed
            eta = (total - current) / speed if total and speed else 0

        self.task.update(
            stage=stage, pct=pct, done_size=done, total_size=size,
            speed=format_size(speed), eta=format_time(eta),
        )
