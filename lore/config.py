"""Config loader. Reads .lore.toml if present; otherwise sensible defaults."""

from __future__ import annotations

import sys
from dataclasses import dataclass, field
from pathlib import Path

if sys.version_info >= (3, 11):
    import tomllib
else:
    import tomli as tomllib


DEFAULTS = {
    "output": {
        "path": "docs/LORE.md",
        "style": "categorized",
    },
    "extraction": {
        "model": "claude-sonnet-4-6",
        "since": "30d",
        "backend": "auto",  # "auto" | "cli" | "api"
    },
    "filter": {
        "min_messages": 6,
        "exclude_patterns": [],
    },
}


@dataclass
class Config:
    output_path: Path
    output_style: str
    model: str
    since: str
    backend: str
    min_messages: int
    exclude_patterns: list[str] = field(default_factory=list)
    repo_root: Path = field(default_factory=Path.cwd)

    @property
    def state_path(self) -> Path:
        """Where we track which sessions have been processed."""
        return self.repo_root / ".lore" / "state.json"


def load(repo_root: Path | None = None) -> Config:
    """Load config from .lore.toml in repo root, falling back to defaults."""
    repo_root = repo_root or Path.cwd()
    toml_path = repo_root / ".lore.toml"

    raw = {k: dict(v) for k, v in DEFAULTS.items()}
    if toml_path.exists():
        with toml_path.open("rb") as f:
            user = tomllib.load(f)
        for section, values in user.items():
            if section in raw:
                raw[section].update(values)
            else:
                raw[section] = values

    return Config(
        output_path=repo_root / raw["output"]["path"],
        output_style=raw["output"]["style"],
        model=raw["extraction"]["model"],
        since=raw["extraction"]["since"],
        backend=raw["extraction"].get("backend", "auto"),
        min_messages=int(raw["filter"]["min_messages"]),
        exclude_patterns=list(raw["filter"].get("exclude_patterns", [])),
        repo_root=repo_root,
    )
