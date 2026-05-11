"""`lore consolidate` — rewrite LORE.md to merge duplicate/overlapping findings.

The `extract` flow already includes a "skip-already-covered" prompt that
avoids duplicates on *new* sessions. But repos that built up a LORE.md
before that feature landed — or projects where lore has been running
for a long time — may have overlapping findings across multiple session
sections.

`consolidate` is a one-shot rewrite that takes the entire current LORE.md,
sends it to Claude with instructions to merge thematically without losing
information, and writes the result back. It always writes a backup first.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path


CONSOLIDATE_SYSTEM_PROMPT = """You are consolidating a project's `LORE.md` file — a knowledge base built up over time from Claude Code coding sessions. Your job: merge duplicate or overlapping findings across the document while preserving ALL information.

WHAT TO DO
- Merge bullets that describe the same decision, gotcha, pattern, workaround, or domain fact. The merged bullet should keep the more specific or more recent phrasing.
- Reorganize the file into clean top-level sections: `### Decisions`, `### Gotchas`, `### Patterns`, `### Workarounds`, `### Domain`. Drop empty sections.
- Within each section, group related bullets together. Order them so the most foundational facts come first.
- If two bullets contradict each other, KEEP BOTH and add a brief note (e.g., "(superseded by: …)") rather than picking a winner. The human curator can resolve.

WHAT NOT TO DO
- Don't invent new findings.
- Don't delete findings — only merge them.
- Don't change file references, function names, or specific code identifiers from the originals.
- Don't add narrative prose, summaries, or "Overview" sections.
- Don't address the reader.

OUTPUT FORMAT
- A complete, self-contained Markdown file ready to be written verbatim to `LORE.md`.
- Start with the same header as the input (the `# LORE` heading + the auto-maintained note line).
- Then your consolidated `### Section` blocks.
- No code fences around the whole thing, no commentary, no "Here is the consolidated version:" preamble. Just the markdown.

STYLE
- Imperative + declarative, not narrative.
- Bullets, not paragraphs.
- Match the existing tone — terse, Stripe-style engineering docs."""


def build_consolidate_user_message(lore_content: str) -> str:
    return (
        "Here is the current LORE.md for this project:\n\n"
        "```markdown\n"
        f"{lore_content}\n"
        "```\n\n"
        "Rewrite it as a consolidated LORE.md per the system instructions. "
        "Output only the new markdown — no preamble, no code fences around the whole output."
    )


def consolidate(
    lore_path: Path,
    model: str,
    backend: str = "auto",
) -> tuple[str, str]:
    """Read lore_path, send to Claude, return (original_content, consolidated_content).

    Caller is responsible for writing the result (or not — supports --dry-run).
    """
    if not lore_path.exists():
        raise FileNotFoundError(f"no LORE.md at {lore_path}")
    original = lore_path.read_text()
    if not original.strip():
        raise ValueError(f"{lore_path} is empty; nothing to consolidate")

    consolidated = _call_model(original, model, backend)
    return original, consolidated


def write_with_backup(lore_path: Path, new_content: str) -> Path:
    """Write new_content to lore_path. Always backs up the original first.

    Returns the backup file path.
    """
    backup = lore_path.with_suffix(lore_path.suffix + ".bak")
    shutil.copy2(lore_path, backup)
    lore_path.write_text(new_content if new_content.endswith("\n") else new_content + "\n")
    return backup


# ----- model dispatch -----

def _call_model(lore_content: str, model: str, backend: str) -> str:
    if backend == "cli":
        return _call_cli(lore_content, model)
    if backend == "api":
        return _call_api(lore_content, model)
    if backend == "auto":
        if shutil.which("claude"):
            try:
                return _call_cli(lore_content, model)
            except RuntimeError:
                pass
        return _call_api(lore_content, model)
    raise ValueError(f"unknown backend: {backend!r}")


def _call_cli(lore_content: str, model: str) -> str:
    if not shutil.which("claude"):
        raise RuntimeError("`claude` CLI not on PATH")
    cmd = [
        "claude",
        "--print",
        "--model", model,
        "--system-prompt", CONSOLIDATE_SYSTEM_PROMPT,
        "--no-session-persistence",
        "--disable-slash-commands",
        "--output-format", "text",
        build_consolidate_user_message(lore_content),
    ]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=300, check=False)
    except subprocess.TimeoutExpired as e:
        raise RuntimeError("claude --print timed out after 300s") from e
    if result.returncode != 0:
        raise RuntimeError(
            f"claude --print failed (exit {result.returncode}): "
            f"{result.stderr.strip()[:300] or result.stdout.strip()[:300]}"
        )
    return result.stdout.strip()


def _call_api(lore_content: str, model: str) -> str:
    try:
        from anthropic import Anthropic
    except ImportError as e:
        raise RuntimeError(
            "the `anthropic` package is required for API mode; "
            "install it or use --backend cli."
        ) from e
    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise RuntimeError(
            "ANTHROPIC_API_KEY is not set. Either set it or use --backend cli."
        )

    client = Anthropic()
    resp = client.messages.create(
        model=model,
        max_tokens=8192,
        system=CONSOLIDATE_SYSTEM_PROMPT,
        messages=[{"role": "user", "content": build_consolidate_user_message(lore_content)}],
    )
    parts = []
    for block in resp.content:
        if getattr(block, "type", None) == "text":
            parts.append(block.text)
    return "\n".join(parts).strip()
