"""Distills a session transcript into LORE-worthy markdown via Claude.

Two backends:
  - "cli"  — shell out to the local `claude --print` (uses your Claude Code login,
            free if you have a subscription, no API key needed)
  - "api"  — call Anthropic via the SDK (BYOK via ANTHROPIC_API_KEY)
  - "auto" — try cli first, fall back to api (default)
"""

from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from .parser import Session, render_transcript
from .prompt import SYSTEM_PROMPT, build_user_message


# The signal that the LLM had nothing worth keeping.
EMPTY_MARKER = "_(no durable findings from this session)_"


@dataclass
class Extraction:
    session_id: str
    title: str | None
    markdown: str  # the section to append to LORE.md
    backend: str = ""  # "cli" or "api"
    input_tokens: int = 0
    output_tokens: int = 0


def _read_existing_lore(path: Path | None) -> str | None:
    """Read an existing LORE.md file if it exists; return None otherwise."""
    if path is None or not path.exists():
        return None
    try:
        return path.read_text()
    except OSError:
        return None


# ----- backends -----

def _extract_via_cli(transcript: str, model: str, existing_lore: str | None = None) -> str:
    """Use the local `claude --print` CLI. Uses Tyler's Claude Code subscription."""
    if not shutil.which("claude"):
        raise RuntimeError("`claude` CLI not on PATH")

    user_msg = build_user_message(transcript, existing_lore=existing_lore)
    cmd = [
        "claude",
        "--print",
        "--model", model,
        "--system-prompt", SYSTEM_PROMPT,
        "--no-session-persistence",     # don't pollute ~/.claude/projects with extraction runs
        "--disable-slash-commands",     # we don't want Skills firing during extraction
        "--output-format", "text",
        user_msg,
    ]
    try:
        result = subprocess.run(
            cmd, capture_output=True, text=True, timeout=180, check=False,
        )
    except subprocess.TimeoutExpired as e:
        raise RuntimeError(f"claude --print timed out after 180s") from e
    if result.returncode != 0:
        raise RuntimeError(
            f"claude --print failed (exit {result.returncode}): "
            f"{result.stderr.strip()[:300] or result.stdout.strip()[:300]}"
        )
    return result.stdout.strip()


def _extract_via_api(
    transcript: str, model: str, existing_lore: str | None = None
) -> tuple[str, int, int]:
    """Use the Anthropic SDK directly. Requires ANTHROPIC_API_KEY."""
    try:
        from anthropic import Anthropic
    except ImportError as e:
        raise RuntimeError(
            "the `anthropic` package is required for API mode. "
            "Install with `pip install anthropic`, or use the CLI backend."
        ) from e

    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise RuntimeError(
            "ANTHROPIC_API_KEY is not set. Either set the env var, or use "
            "--backend cli to call your local `claude` CLI instead."
        )

    client = Anthropic()
    resp = client.messages.create(
        model=model,
        max_tokens=2048,
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": build_user_message(transcript, existing_lore=existing_lore)}],
    )
    text_parts = []
    for block in resp.content:
        if getattr(block, "type", None) == "text":
            text_parts.append(block.text)
    return (
        "\n".join(text_parts).strip(),
        getattr(resp.usage, "input_tokens", 0),
        getattr(resp.usage, "output_tokens", 0),
    )


# ----- dispatch -----

def extract(
    session: Session,
    model: str,
    backend: str = "auto",
    existing_lore_path: Path | None = None,
) -> Extraction:
    """Run the extraction. backend: 'cli', 'api', or 'auto' (try cli, fall back).

    If `existing_lore_path` is given and points at a real file, its contents are
    passed to the model as context so it can skip findings already documented.
    """
    transcript = render_transcript(session)
    existing_lore = _read_existing_lore(existing_lore_path)

    if backend == "cli":
        markdown = _extract_via_cli(transcript, model, existing_lore)
        return Extraction(session.session_id, session.title, markdown, backend="cli")

    if backend == "api":
        markdown, in_t, out_t = _extract_via_api(transcript, model, existing_lore)
        return Extraction(session.session_id, session.title, markdown, "api", in_t, out_t)

    if backend == "auto":
        # Prefer CLI (free for Claude Code users), fall back to API.
        if shutil.which("claude"):
            try:
                markdown = _extract_via_cli(transcript, model, existing_lore)
                return Extraction(session.session_id, session.title, markdown, backend="cli")
            except RuntimeError:
                pass  # fall through to api
        markdown, in_t, out_t = _extract_via_api(transcript, model, existing_lore)
        return Extraction(session.session_id, session.title, markdown, "api", in_t, out_t)

    raise ValueError(f"unknown backend: {backend!r} (want 'cli', 'api', or 'auto')")
