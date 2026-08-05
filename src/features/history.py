"""Calculation history with export support."""

from __future__ import annotations

import json
from collections import deque
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Iterator

from src.utils.logger import get_logger

logger = get_logger(__name__)


@dataclass(frozen=True)
class HistoryEntry:
    """A single completed calculation.

    Attributes:
        expression: What the user entered, e.g. ``"12+7"``.
        result: The computed answer, e.g. ``"19"``.
        timestamp: ISO-8601 time the calculation completed.
    """

    expression: str
    result: str
    timestamp: str

    @classmethod
    def create(cls, expression: str, result: str) -> "HistoryEntry":
        """Build an entry stamped with the current time."""
        return cls(expression, result, datetime.now().isoformat(timespec="seconds"))

    @property
    def display_time(self) -> str:
        """The timestamp formatted for on-screen display."""
        try:
            return datetime.fromisoformat(self.timestamp).strftime("%H:%M:%S")
        except ValueError:
            return "--:--:--"

    def as_line(self) -> str:
        """Render the entry as one line of a text export."""
        return f"[{self.display_time}]  {self.expression} = {self.result}"


class HistoryManager:
    """Keeps the most recent calculations and exports them on request."""

    def __init__(self, max_entries: int = 100) -> None:
        """
        Args:
            max_entries: How many calculations to retain. Older ones are dropped.
        """
        self.max_entries = max_entries
        self._entries: deque[HistoryEntry] = deque(maxlen=max_entries)

    def add(self, expression: str, result: str) -> HistoryEntry:
        """Record a calculation.

        Args:
            expression: The evaluated expression.
            result: Its result.

        Returns:
            The newly created entry.
        """
        entry = HistoryEntry.create(expression, result)
        self._entries.appendleft(entry)  # Newest first, so the UI reads naturally.
        logger.debug("History += %s = %s", expression, result)
        return entry

    def clear(self) -> None:
        """Remove every stored calculation."""
        self._entries.clear()
        logger.info("History cleared")

    @property
    def entries(self) -> list[HistoryEntry]:
        """All stored entries, newest first."""
        return list(self._entries)

    @property
    def count(self) -> int:
        """How many calculations are stored."""
        return len(self._entries)

    def __iter__(self) -> Iterator[HistoryEntry]:
        return iter(self._entries)

    def __len__(self) -> int:
        return len(self._entries)

    def export_text(self, path: Path | str) -> Path:
        """Write the history to a human-readable ``.txt`` file.

        Args:
            path: Destination file path.

        Returns:
            The path written to.

        Raises:
            OSError: If the file cannot be written.
        """
        destination = Path(path)
        destination.parent.mkdir(parents=True, exist_ok=True)

        header = [
            "Gesture Math Solver - Calculation History",
            f"Exported: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
            f"Total calculations: {self.count}",
            "=" * 46,
            "",
        ]
        body = [entry.as_line() for entry in self._entries] or ["(no calculations recorded)"]
        destination.write_text("\n".join(header + body) + "\n", encoding="utf-8")

        logger.info("History exported to %s", destination)
        return destination

    def export_json(self, path: Path | str) -> Path:
        """Write the history as JSON, for programmatic reuse.

        Args:
            path: Destination file path.

        Returns:
            The path written to.

        Raises:
            OSError: If the file cannot be written.
        """
        destination = Path(path)
        destination.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "exported_at": datetime.now().isoformat(timespec="seconds"),
            "count": self.count,
            "entries": [asdict(e) for e in self._entries],
        }
        destination.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        logger.info("History exported to %s", destination)
        return destination
