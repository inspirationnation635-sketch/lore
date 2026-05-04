"""Sanity tests for the JSONL parser. Run with `python -m pytest`."""

import json
from datetime import timedelta
from pathlib import Path

from lore.parser import (
    Session,
    _is_subpath,
    _is_tool_meta,
    _stringify_content,
    parse_session_file,
    parse_since,
    render_transcript,
)


def test_parse_since():
    assert parse_since("7d") == timedelta(days=7)
    assert parse_since("24h") == timedelta(hours=24)
    assert parse_since("30m") == timedelta(minutes=30)
    assert parse_since("  3d  ") == timedelta(days=3)


def test_stringify_string_content():
    assert _stringify_content("hello") == "hello"
    assert _stringify_content(None) == ""


def test_stringify_blocks():
    blocks = [
        {"type": "text", "text": "hi"},
        {"type": "thinking", "thinking": "secret"},
        {"type": "tool_use", "name": "Bash"},
    ]
    out = _stringify_content(blocks, include_thinking=False)
    assert "hi" in out
    assert "secret" not in out
    assert "[tool_use:Bash]" in out


def test_is_tool_meta():
    assert _is_tool_meta("Sender (untrusted metadata):\n```json\n...")
    assert _is_tool_meta("<system-reminder>...</system-reminder>")
    assert not _is_tool_meta("Hey, can you help me with this bug?")


def test_is_subpath():
    assert _is_subpath(Path("/a/b/c"), Path("/a/b"))
    assert not _is_subpath(Path("/a/b"), Path("/a/b/c"))
    assert _is_subpath(Path("/a/b"), Path("/a/b"))


def test_parse_session_file(tmp_path: Path):
    jsonl = tmp_path / "abc.jsonl"
    lines = [
        {"type": "user", "cwd": "/repo", "gitBranch": "main", "timestamp": "2026-05-03T10:00:00Z",
         "message": {"role": "user", "content": "I'm hitting a bug in payment.py"}},
        {"type": "assistant", "timestamp": "2026-05-03T10:00:30Z",
         "message": {"role": "assistant", "content": [{"type": "text", "text": "Let me look."}]}},
        {"type": "ai-title", "aiTitle": "Payment bug"},
        {"type": "queue-operation", "operation": "enqueue", "timestamp": "2026-05-03T10:00:31Z"},
    ]
    jsonl.write_text("\n".join(json.dumps(l) for l in lines))

    s = parse_session_file(jsonl)
    assert s.session_id == "abc"
    assert s.cwd == "/repo"
    assert s.git_branch == "main"
    assert s.title == "Payment bug"
    assert len(s.messages) == 2
    assert s.messages[0].role == "user"
    assert s.messages[1].role == "assistant"
    assert "Let me look." in s.messages[1].text


def test_render_transcript_truncates(tmp_path: Path):
    s = Session(
        session_id="x",
        file_path=tmp_path / "x.jsonl",
        cwd="/repo",
        git_branch=None,
        title="Big",
        started_at=None,
        ended_at=None,
        messages=[],
    )
    from lore.parser import Message
    s.messages = [Message("user", "x" * 10_000) for _ in range(20)]
    out = render_transcript(s, max_chars=5000)
    assert "[... truncated ...]" in out
    assert len(out) < 6000
