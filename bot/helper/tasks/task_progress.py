"""Writes stage progress into a task dict. status_manager displays it."""
import time

from bot.helper.common.utils import format_size, format_time


class TaskProgress:
    def __init__(self, task: dict):
        self.task = task
        self._stage = None
        self._started = time.monotonic()

    @property
    def cancelled(self) -> bool:
        return bool(self.task.get("cancelled"))

    async def update(self, stage, current=0, total=0, *, percent_only=False):
        """Record progress for the status card.

        With percent_only=True, current is a percentage (7z) and total is the byte
        size of the work, so Done, Speed and ETA can still be shown in bytes.
        The engine label is derived from the stage in package_stats.task_engine_label.
        """
        if self.cancelled:
            return
        now = time.monotonic()
        new_stage = stage != self._stage
        if new_stage:
            self._stage, self._started = stage, now
        elapsed = max(now - self._started, 0.01)

        if percent_only:
            pct = max(0.0, min(100.0, float(current)))
            current = total * pct / 100 if total else 0
        else:
            pct = current * 100 / total if total else 0
        speed = 0 if new_stage else current / elapsed
        eta = (total - current) / speed if total and speed else 0

        self.task.update(
            stage=stage, pct=pct, done_size=format_size(current),
            total_size=format_size(total) if total else "Unknown",
            speed=format_size(speed), eta=format_time(eta),
        )
