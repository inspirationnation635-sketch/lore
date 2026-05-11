"""Tests for the consolidate command. The model call is mocked out — we test
the surrounding plumbing (read, dispatch, backup, write)."""

from pathlib import Path
from unittest.mock import patch

from lore.consolidator import (
    build_consolidate_user_message,
    consolidate,
    write_with_backup,
)


def _expect_raises(exc_type, fn, *args, **kwargs):
    try:
        fn(*args, **kwargs)
    except exc_type:
        return
    except Exception as e:
        raise AssertionError(f"expected {exc_type.__name__}, got {type(e).__name__}: {e}")
    raise AssertionError(f"expected {exc_type.__name__}, no exception raised")


def test_user_message_wraps_in_codeblock():
    msg = build_consolidate_user_message("### Decisions\n- X is true.")
    assert "```markdown" in msg
    assert "X is true." in msg
    assert "Rewrite it" in msg


def test_consolidate_errors_on_missing_file(tmp_path: Path):
    missing = tmp_path / "nope.md"
    _expect_raises(FileNotFoundError, consolidate, missing, model="claude-sonnet-4-6")


def test_consolidate_errors_on_empty_file(tmp_path: Path):
    p = tmp_path / "LORE.md"
    p.write_text("")
    _expect_raises(ValueError, consolidate, p, model="claude-sonnet-4-6")


def test_consolidate_calls_model_with_content(tmp_path: Path):
    """Whatever backend is chosen, the file content reaches the model."""
    p = tmp_path / "LORE.md"
    p.write_text("# LORE\n\n### Decisions\n- A\n- B\n")

    with patch("lore.consolidator._call_model") as mocked:
        mocked.return_value = "# LORE\n\n### Decisions\n- A (merged with B)\n"
        original, new = consolidate(p, model="claude-sonnet-4-6", backend="cli")

    assert original.startswith("# LORE")
    assert "A (merged with B)" in new
    # called once with the original content
    assert mocked.call_count == 1
    args, _ = mocked.call_args
    assert "A" in args[0] and "B" in args[0]


def test_write_with_backup_creates_bak(tmp_path: Path):
    p = tmp_path / "LORE.md"
    p.write_text("original content\n")
    new = "consolidated content\n"

    backup = write_with_backup(p, new)

    assert backup.name == "LORE.md.bak"
    assert backup.read_text() == "original content\n"
    assert p.read_text() == "consolidated content\n"


def test_write_with_backup_appends_newline_if_missing(tmp_path: Path):
    p = tmp_path / "LORE.md"
    p.write_text("x")
    write_with_backup(p, "no-trailing-newline")
    assert p.read_text().endswith("\n")


def test_write_with_backup_overwrites_prior_backup(tmp_path: Path):
    """Calling consolidate twice should overwrite the .bak with the latest pre-consolidation state, not stash multiple backups."""
    p = tmp_path / "LORE.md"
    p.write_text("v1\n")
    write_with_backup(p, "v2\n")

    # second consolidation: "v2" is the new "original", "v3" is the new consolidated
    write_with_backup(p, "v3\n")

    assert p.read_text() == "v3\n"
    assert (tmp_path / "LORE.md.bak").read_text() == "v2\n"
