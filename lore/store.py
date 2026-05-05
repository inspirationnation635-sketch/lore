"""Tracks which sessions have been processed and writes the LORE.md file."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from .extractor import EMPTY_MARKER, Extraction


STATE_VERSION = 1


@dataclass
class State:
    processed: dict[str, str]  # session_id -> ISO timestamp when processed

    @classmethod
    def empty(cls) -> "State":
        return cls(processed={})

    @classmethod
    def load(cls, path: Path) -> "State":
        if not path.exists():
            return cls.empty()
        try:
            data = json.loads(path.read_text())
        except (json.JSONDecodeError, OSError):
            return cls.empty()
        return cls(processed=dict(data.get("processed", {})))

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"version": STATE_VERSION, "processed": self.processed}, indent=2))

    def mark(self, session_id: str) -> None:
        self.processed[session_id] = datetime.now(timezone.utc).isoformat()


HEADER = """# LORE

> What this codebase has taught us. Auto-maintained by [`lore`](https://github.com/inspirationnation635-sketch/lore) — distilled from Claude Code session history.
>
> Add findings manually below the auto-generated entries; lore won't touch them.
"""


def append_extraction(lore_path: Path, extraction: Extraction, started_at: datetime | None = None) -> bool:
    """Append an extraction to the LORE.md file. Returns True if anything was written."""
    if not extraction.markdown.strip() or extraction.markdown.strip() == EMPTY_MARKER:
        return False

    lore_path.parent.mkdir(parents=True, exist_ok=True)
    if not lore_path.exists():
        lore_path.write_text(HEADER + "\n")

    date = (started_at or datetime.now(timezone.utc)).strftime("%Y-%m-%d")
    title = extraction.title or extraction.session_id[:8]

    section = []
    section.append("\n---\n")
    section.append(f"\n## {date} — {title}\n")
    section.append(f"\n<!-- lore-session: {extraction.session_id} -->\n\n")
    section.append(extraction.markdown.rstrip())
    section.append("\n")

    with lore_path.open("a") as f:
        f.write("".join(section))
    return True
