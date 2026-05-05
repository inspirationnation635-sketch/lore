"""Claude Code Stop-hook integration.

`lore install-hook` adds a Stop hook to ~/.claude/settings.json that fires
`lore hook` whenever a Claude Code session ends. `lore hook` reads the JSON
event from stdin, finds the repo the session ran in, and spawns a detached
extraction so the session can finish without waiting on us.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from .config import load as load_config
from .parser import parse_session_file


CLAUDE_SETTINGS = Path.home() / ".claude" / "settings.json"
HOOK_LOG = Path.home() / ".lore" / "hook.log"
LORE_HOOK_COMMAND = "lore hook"


def _log(msg: str) -> None:
    """Append to a rotating-ish log so users can debug what the hook did."""
    try:
        HOOK_LOG.parent.mkdir(parents=True, exist_ok=True)
        with HOOK_LOG.open("a") as f:
            f.write(msg + "\n")
    except OSError:
        pass


def cmd_hook(args) -> int:
    """Read Stop-event JSON from stdin, spawn a detached extraction.

    NEVER block on extraction — Claude Code is waiting on this returning.
    NEVER fail loudly — always exit 0 so we don't break the user's session.
    Log to ~/.lore/hook.log for debuggability.
    """
    try:
        raw = sys.stdin.read()
        event = json.loads(raw) if raw.strip() else {}
    except json.JSONDecodeError:
        _log(f"hook: bad json on stdin (len={len(raw)})")
        return 0

    if event.get("stop_hook_active"):
        # Avoid re-entering ourselves if Claude is already in a forced-continuation loop.
        return 0

    session_id = event.get("session_id")
    transcript_path = event.get("transcript_path")
    if not session_id or not transcript_path:
        _log(f"hook: missing session_id or transcript_path: keys={list(event.keys())}")
        return 0

    # Find the repo root from the session's cwd field.
    try:
        session = parse_session_file(Path(transcript_path))
    except Exception as e:
        _log(f"hook: failed to read session {transcript_path}: {e}")
        return 0

    if not session.cwd:
        _log(f"hook: session {session_id[:8]} has no cwd")
        return 0

    repo_root = _find_git_root(Path(session.cwd))
    if not repo_root:
        _log(f"hook: cwd {session.cwd!r} is not under a git repo (skipping)")
        return 0

    # Spawn detached so Claude Code isn't blocked while we extract.
    try:
        log_fh = open(HOOK_LOG, "a")
        subprocess.Popen(
            ["lore", "extract", "--session", session_id, "--quiet"],
            cwd=repo_root,
            stdin=subprocess.DEVNULL,
            stdout=log_fh,
            stderr=log_fh,
            start_new_session=True,
            close_fds=True,
        )
        _log(f"hook: spawned extraction for session {session_id[:8]} in {repo_root}")
    except Exception as e:
        _log(f"hook: failed to spawn extraction: {e}")
    return 0


def cmd_install_hook(args) -> int:
    """Add a Stop hook to ~/.claude/settings.json that runs `lore hook`."""
    settings = _load_settings()
    hooks = settings.setdefault("hooks", {})
    stop_hooks = hooks.setdefault("Stop", [])

    # Look for existing lore entry.
    for group in stop_hooks:
        for h in group.get("hooks", []):
            if h.get("type") == "command" and h.get("command", "").startswith("lore hook"):
                print(f"already installed in {CLAUDE_SETTINGS}")
                return 0

    stop_hooks.append({
        "matcher": "",
        "hooks": [{"type": "command", "command": LORE_HOOK_COMMAND}],
    })
    _save_settings(settings)
    print(f"installed Stop hook in {CLAUDE_SETTINGS}")
    print("→ next time a Claude Code session ends, lore will auto-extract in the background.")
    print(f"→ tail ~/.lore/hook.log to see what the hook is doing.")
    return 0


def cmd_uninstall_hook(args) -> int:
    """Remove our Stop hook from ~/.claude/settings.json (leaves others alone)."""
    settings = _load_settings()
    stop_hooks = settings.get("hooks", {}).get("Stop", [])
    removed = 0

    new_groups = []
    for group in stop_hooks:
        kept = [h for h in group.get("hooks", [])
                if not (h.get("type") == "command" and h.get("command", "").startswith("lore hook"))]
        removed += len(group.get("hooks", [])) - len(kept)
        if kept:
            new_groups.append({**group, "hooks": kept})

    if removed == 0:
        print("no lore hook found in settings.json")
        return 0

    settings["hooks"]["Stop"] = new_groups
    if not new_groups:
        # Clean up empty Stop array
        del settings["hooks"]["Stop"]
        if not settings["hooks"]:
            del settings["hooks"]
    _save_settings(settings)
    print(f"removed lore Stop hook from {CLAUDE_SETTINGS}")
    return 0


# ----- helpers -----

def _load_settings() -> dict:
    if not CLAUDE_SETTINGS.exists():
        return {}
    try:
        return json.loads(CLAUDE_SETTINGS.read_text())
    except json.JSONDecodeError:
        # Don't clobber a settings file we can't parse.
        raise SystemExit(f"{CLAUDE_SETTINGS} is not valid JSON; aborting")


def _save_settings(settings: dict) -> None:
    CLAUDE_SETTINGS.parent.mkdir(parents=True, exist_ok=True)
    CLAUDE_SETTINGS.write_text(json.dumps(settings, indent=2) + "\n")


def _find_git_root(start: Path) -> Path | None:
    cur = start.resolve()
    for _ in range(20):
        if (cur / ".git").exists():
            return cur
        if cur.parent == cur:
            return None
        cur = cur.parent
    return None
