"""Calls the Claude API to distill a session transcript into LORE-worthy markdown."""

from __future__ import annotations

import os
from dataclasses import dataclass

from .parser import Session, render_transcript
from .prompt import SYSTEM_PROMPT, build_user_message


@dataclass
class Extraction:
    session_id: str
    title: str | None
    markdown: str  # the section to append to LORE.md
    input_tokens: int = 0
    output_tokens: int = 0


# The signal that the LLM had nothing worth keeping.
EMPTY_MARKER = "_(no durable findings from this session)_"


def extract(session: Session, model: str) -> Extraction:
    """Run the LLM extraction. Requires ANTHROPIC_API_KEY."""
    try:
        from anthropic import Anthropic  # imported lazily so `lore --help` works without the dep
    except ImportError as e:
        raise RuntimeError(
            "the `anthropic` package is required. Install lore with its dependencies "
            "(`pipx install lore-cli` or `pip install anthropic`)."
        ) from e

    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise RuntimeError(
            "ANTHROPIC_API_KEY is not set. Get a key at https://console.anthropic.com "
            "and `export ANTHROPIC_API_KEY=...` before running lore."
        )

    client = Anthropic()
    transcript = render_transcript(session)
    user_msg = build_user_message(transcript)

    resp = client.messages.create(
        model=model,
        max_tokens=2048,
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": user_msg}],
    )

    text_parts = []
    for block in resp.content:
        if getattr(block, "type", None) == "text":
            text_parts.append(block.text)
    markdown = "\n".join(text_parts).strip()

    return Extraction(
        session_id=session.session_id,
        title=session.title,
        markdown=markdown,
        input_tokens=getattr(resp.usage, "input_tokens", 0),
        output_tokens=getattr(resp.usage, "output_tokens", 0),
    )
