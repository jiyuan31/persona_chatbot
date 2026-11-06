"""How long each step of a chat turn took, for finding where users wait.

One ``TurnTimings`` per turn: ``mark(step)`` records the milliseconds since
the turn started. ``/chat`` logs them as one line and saves them with the
assistant message (``timings_ms`` in its metadata), so replies that felt
slow can be traced to the safety check, the turn analysis, the knowledge
search or the reply model.
"""

import asyncio
import time


class TurnTimings:
    def __init__(self) -> None:
        self._start = time.perf_counter()
        self.marks: dict[str, int] = {}

    def mark(self, step: str) -> None:
        """Record ``step`` once; later marks of the same step are ignored."""
        if step not in self.marks:
            self.marks[step] = round((time.perf_counter() - self._start) * 1000)

    def mark_when_done(self, task: asyncio.Task | None, step: str) -> None:
        """Record ``step`` when ``task`` finishes (unless it was cancelled)."""
        if task is None:
            return
        task.add_done_callback(
            lambda done: None if done.cancelled() else self.mark(step)
        )

    def summary(self) -> str:
        return " ".join(f"{step}={ms}ms" for step, ms in self.marks.items())
