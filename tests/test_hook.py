"""Tests for the Stop-hook handler. Focus on safety: never raises, always exit 0."""

import io
import json
import sys
from pathlib import Path
from unittest.mock import patch

from lore import hook as hook_mod


class _Args:
    pass


def _run_hook_with_stdin(text: str) -> int:
    """Helper: run cmd_hook with stdin pre-populated."""
    with patch.object(sys, "stdin", io.StringIO(text)):
        return hook_mod.cmd_hook(_Args())


def test_hook_handles_empty_stdin():
    rc = _run_hook_with_stdin("")
    assert rc == 0  # never block Claude Code


def test_hook_handles_garbage_stdin():
    rc = _run_hook_with_stdin("not json {{{")
    assert rc == 0


def test_hook_skips_when_stop_hook_active():
    payload = json.dumps({
        "session_id": "abc",
        "transcript_path": "/tmp/whatever.jsonl",
        "stop_hook_active": True,
    })
    rc = _run_hook_with_stdin(payload)
    assert rc == 0


def test_hook_skips_when_session_id_missing():
    payload = json.dumps({"transcript_path": "/tmp/x.jsonl"})
    rc = _run_hook_with_stdin(payload)
    assert rc == 0


def test_hook_skips_when_transcript_path_missing():
    payload = json.dumps({"session_id": "abc"})
    rc = _run_hook_with_stdin(payload)
    assert rc == 0


def test_hook_skips_unparseable_transcript():
    payload = json.dumps({
        "session_id": "abc",
        "transcript_path": "/nonexistent/path/never.jsonl",
        "stop_hook_active": False,
    })
    rc = _run_hook_with_stdin(payload)
    assert rc == 0


def test_install_hook_idempotent(tmp_path, monkeypatch):
    """Installing twice should not duplicate the hook entry."""
    fake_settings = tmp_path / "settings.json"
    monkeypatch.setattr(hook_mod, "CLAUDE_SETTINGS", fake_settings)

    hook_mod.cmd_install_hook(_Args())
    first = json.loads(fake_settings.read_text())
    assert "Stop" in first["hooks"]

    hook_mod.cmd_install_hook(_Args())
    second = json.loads(fake_settings.read_text())

    # Count lore hooks across all groups
    lore_count = sum(
        1 for group in second["hooks"]["Stop"]
        for h in group.get("hooks", [])
        if h.get("type") == "command" and h.get("command", "").startswith("lore hook")
    )
    assert lore_count == 1


def test_uninstall_hook_removes_only_lore(tmp_path, monkeypatch):
    """Uninstalling should leave other Stop hooks intact."""
    fake_settings = tmp_path / "settings.json"
    monkeypatch.setattr(hook_mod, "CLAUDE_SETTINGS", fake_settings)

    fake_settings.write_text(json.dumps({
        "hooks": {
            "Stop": [{
                "matcher": "",
                "hooks": [
                    {"type": "command", "command": "echo something-else"},
                    {"type": "command", "command": "lore hook"},
                ],
            }],
        },
    }))

    hook_mod.cmd_uninstall_hook(_Args())
    settings = json.loads(fake_settings.read_text())
    cmds = [h["command"] for g in settings["hooks"]["Stop"] for h in g["hooks"]]
    assert "echo something-else" in cmds
    assert "lore hook" not in cmds


def test_uninstall_hook_cleans_up_empty_structures(tmp_path, monkeypatch):
    """If we were the only hook, uninstall should remove the hooks key entirely."""
    fake_settings = tmp_path / "settings.json"
    monkeypatch.setattr(hook_mod, "CLAUDE_SETTINGS", fake_settings)

    fake_settings.write_text(json.dumps({
        "theme": "dark",
        "hooks": {"Stop": [{"matcher": "", "hooks": [{"type": "command", "command": "lore hook"}]}]},
    }))

    hook_mod.cmd_uninstall_hook(_Args())
    settings = json.loads(fake_settings.read_text())
    assert "hooks" not in settings  # cleaned up
    assert settings["theme"] == "dark"  # preserved
