"""Reads Claude Code session JSONL files and filters them to a project."""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path


CLAUDE_PROJECTS_ROOT = Path.home() / ".claude" / "projects"


@dataclass
class Message:
    role: str  # "user" or "assistant"
    text: str
    timestamp: datetime | None = None


@dataclass
class Session:
    session_id: str
    file_path: Path
    cwd: str | None
    git_branch: str | None
    title: str | None
    started_at: datetime | None
    ended_at: datetime | None
    messages: list[Message] = field(default_factory=list)

    @property
    def duration_minutes(self) -> float | None:
        if self.started_at and self.ended_at:
            return (self.ended_at - self.started_at).total_seconds() / 60
        return None


def parse_since(value: str) -> timedelta:
    """Parse '7d', '24h', '30m' into a timedelta."""
    m = re.fullmatch(r"(\d+)\s*([dhm])", value.strip())
    if not m:
        raise ValueError(f"bad --since value: {value!r}; want e.g. '7d', '24h', '30m'")
    n, unit = int(m.group(1)), m.group(2)
    return {"d": timedelta(days=n), "h": timedelta(hours=n), "m": timedelta(minutes=n)}[unit]


def _ts(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def parse_session_file(path: Path) -> Session:
    """Read a single .jsonl file and return a Session."""
    session_id = path.stem
    cwd: str | None = None
    git_branch: str | None = None
    title: str | None = None
    started_at: datetime | None = None
    ended_at: datetime | None = None
    messages: list[Message] = []

    with path.open() as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                d = json.loads(line)
            except json.JSONDecodeError:
                continue

            if cwd is None and "cwd" in d:
                cwd = d["cwd"]
            if git_branch is None and "gitBranch" in d:
                git_branch = d["gitBranch"]
            if title is None and d.get("type") == "ai-title":
                title = d.get("aiTitle")

            ts = _ts(d.get("timestamp"))
            if ts:
                if started_at is None or ts < started_at:
                    started_at = ts
                if ended_at is None or ts > ended_at:
                    ended_at = ts

            t = d.get("type")
            if t == "user":
                msg = d.get("message", {})
                content = msg.get("content")
                text = _stringify_content(content)
                if text and not _is_tool_meta(text):
                    messages.append(Message("user", text, ts))
            elif t == "assistant":
                msg = d.get("message", {})
                content = msg.get("content")
                text = _stringify_content(content, include_thinking=False)
                if text:
                    messages.append(Message("assistant", text, ts))

    return Session(
        session_id=session_id,
        file_path=path,
        cwd=cwd,
        git_branch=git_branch,
        title=title,
        started_at=started_at,
        ended_at=ended_at,
        messages=messages,
    )


def _stringify_content(content, include_thinking: bool = False) -> str:
    """Claude messages can be a string or a list of content blocks."""
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    parts: list[str] = []
    for block in content:
        if not isinstance(block, dict):
            continue
        t = block.get("type")
        if t == "text":
            parts.append(block.get("text", ""))
        elif t == "thinking" and include_thinking:
            parts.append(f"[thinking] {block.get('thinking', '')}")
        elif t == "tool_use":
            name = block.get("name", "?")
            parts.append(f"[tool_use:{name}]")
        elif t == "tool_result":
            inner = block.get("content")
            if isinstance(inner, str):
                parts.append(f"[tool_result] {inner[:500]}")
            elif isinstance(inner, list):
                for sub in inner:
                    if isinstance(sub, dict) and sub.get("type") == "text":
                        parts.append(f"[tool_result] {sub.get('text', '')[:500]}")
    return "\n".join(p for p in parts if p)


_TOOL_META_PATTERNS = (
    "Sender (untrusted metadata):",
    "Conversation info (untrusted metadata):",
    "<command-message>",
    "<system-reminder>",
)


def _is_tool_meta(text: str) -> bool:
    head = text.lstrip()[:200]
    return any(p in head for p in _TOOL_META_PATTERNS)


def find_sessions_for_repo(
    repo_root: Path,
    since: timedelta | None = None,
) -> list[Session]:
    """Find all sessions whose cwd matches the repo (or a subdir of it)."""
    if not CLAUDE_PROJECTS_ROOT.exists():
        return []

    repo_root = repo_root.resolve()
    cutoff = datetime.now(timezone.utc) - since if since else None

    sessions: list[Session] = []
    for project_dir in CLAUDE_PROJECTS_ROOT.iterdir():
        if not project_dir.is_dir():
            continue
        for jsonl in project_dir.glob("*.jsonl"):
            mtime = datetime.fromtimestamp(jsonl.stat().st_mtime, tz=timezone.utc)
            if cutoff and mtime < cutoff:
                continue
            try:
                s = parse_session_file(jsonl)
            except Exception:
                continue
            if not s.cwd:
                continue
            try:
                cwd_path = Path(s.cwd).resolve()
            except OSError:
                continue
            if cwd_path == repo_root or _is_subpath(cwd_path, repo_root):
                sessions.append(s)

    sessions.sort(key=lambda s: s.started_at or datetime.fromtimestamp(0, tz=timezone.utc))
    return sessions


def _is_subpath(child: Path, parent: Path) -> bool:
    try:
        child.relative_to(parent)
        return True
    except ValueError:
        return False


def render_transcript(s: Session, max_chars: int = 60_000) -> str:
    """Format a session's messages as a transcript suitable for the extractor LLM."""
    lines: list[str] = []
    lines.append(f"# Session: {s.title or s.session_id}")
    if s.started_at:
        lines.append(f"Started: {s.started_at.isoformat()}")
    if s.git_branch:
        lines.append(f"Branch: {s.git_branch}")
    if s.duration_minutes:
        lines.append(f"Duration: {s.duration_minutes:.0f} min")
    lines.append("")

    for m in s.messages:
        prefix = "USER" if m.role == "user" else "ASSISTANT"
        lines.append(f"--- {prefix} ---")
        lines.append(m.text.strip())
        lines.append("")

    out = "\n".join(lines)
    if len(out) > max_chars:
        out = out[: max_chars // 2] + "\n\n[... truncated ...]\n\n" + out[-max_chars // 2 :]
    return out
