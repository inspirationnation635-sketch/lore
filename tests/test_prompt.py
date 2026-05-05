"""Tests for prompt building, especially the new existing-lore awareness."""

from lore.prompt import EXISTING_LORE_CAP_CHARS, _trim_existing_lore, build_user_message


def test_build_user_message_basic():
    msg = build_user_message("transcript here")
    assert "transcript here" in msg
    assert "EXISTING LORE" not in msg  # no existing lore = no section


def test_build_user_message_with_existing_lore():
    existing = "### Decisions\n- We chose X over Y because Z."
    msg = build_user_message("transcript here", existing_lore=existing)
    assert "transcript here" in msg
    assert "EXISTING LORE" in msg
    assert "X over Y" in msg
    assert "skip findings already covered" in msg


def test_build_user_message_ignores_blank_existing_lore():
    msg = build_user_message("transcript here", existing_lore="   \n\n  ")
    assert "EXISTING LORE" not in msg


def test_trim_existing_lore_keeps_short_text_unchanged():
    text = "short content"
    assert _trim_existing_lore(text) == text


def test_trim_existing_lore_truncates_with_marker():
    text = "x" * (EXISTING_LORE_CAP_CHARS + 1000)
    out = _trim_existing_lore(text)
    assert len(out) <= EXISTING_LORE_CAP_CHARS + 100  # marker prefix
    assert "earlier entries elided" in out
    # tail is preserved
    assert out.endswith("x" * 100)


def test_existing_lore_truncates_to_tail():
    """The end of existing LORE is what we keep — it has the most recent (most-likely-to-overlap) entries."""
    head = "HEAD_MARKER " * 100
    tail = "TAIL_MARKER " * 100
    middle = "x" * EXISTING_LORE_CAP_CHARS  # forces overflow
    text = head + middle + tail
    out = _trim_existing_lore(text)
    assert "TAIL_MARKER" in out
    assert "HEAD_MARKER" not in out
