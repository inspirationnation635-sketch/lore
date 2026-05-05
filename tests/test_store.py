"""Sanity tests for store.py — state tracking + LORE.md append."""

import json
from datetime import datetime, timezone
from pathlib import Path

from lore.extractor import EMPTY_MARKER, Extraction
from lore.store import HEADER, State, append_extraction


def test_state_round_trip(tmp_path: Path):
    p = tmp_path / "state.json"
    s = State.empty()
    s.mark("abc-123")
    s.mark("def-456")
    s.save(p)

    loaded = State.load(p)
    assert "abc-123" in loaded.processed
    assert "def-456" in loaded.processed
    # processed values are ISO timestamps
    datetime.fromisoformat(loaded.processed["abc-123"])


def test_state_load_missing_file(tmp_path: Path):
    s = State.load(tmp_path / "nope.json")
    assert s.processed == {}


def test_state_load_corrupt_file_returns_empty(tmp_path: Path):
    p = tmp_path / "state.json"
    p.write_text("not valid json {{{")
    s = State.load(p)
    assert s.processed == {}


def test_append_extraction_creates_header_on_first_write(tmp_path: Path):
    p = tmp_path / "LORE.md"
    e = Extraction("sess-1", "Test session", "### Decisions\n- X is true.", backend="cli")
    wrote = append_extraction(p, e, started_at=datetime(2026, 5, 4, tzinfo=timezone.utc))
    assert wrote
    content = p.read_text()
    assert "# LORE" in content  # header
    assert "2026-05-04" in content
    assert "Test session" in content
    assert "<!-- lore-session: sess-1 -->" in content
    assert "X is true." in content


def test_append_extraction_skips_empty(tmp_path: Path):
    p = tmp_path / "LORE.md"
    e = Extraction("sess-1", "Empty session", EMPTY_MARKER, backend="cli")
    wrote = append_extraction(p, e)
    assert not wrote
    assert not p.exists()  # no file created for empty findings


def test_append_extraction_appends_without_clobbering_header(tmp_path: Path):
    p = tmp_path / "LORE.md"
    p.write_text(HEADER + "\n## Existing manual entry\n\n- pre-existing finding\n")

    e = Extraction("sess-1", "New session", "### Decisions\n- new stuff", backend="cli")
    append_extraction(p, e)

    content = p.read_text()
    # original content preserved
    assert "## Existing manual entry" in content
    assert "pre-existing finding" in content
    # new content appended
    assert "New session" in content
    assert "new stuff" in content


def test_append_extraction_uses_session_id_when_no_title(tmp_path: Path):
    p = tmp_path / "LORE.md"
    e = Extraction("abcdef12345", None, "### Domain\n- X", backend="cli")
    append_extraction(p, e)
    # short session id (first 8 chars) appears in the header
    assert "abcdef12" in p.read_text()
