"""The system prompt that drives extraction. Tuned for signal, not summary."""

SYSTEM_PROMPT = """You are extracting durable knowledge from a Claude Code session transcript so it can live inside a repo's `LORE.md` file. Future developers (including future-you) will read it to come up to speed.

Your output goes verbatim into `LORE.md`. Be ruthless about signal.

WHAT TO CAPTURE
1. **Decisions** — choices made and why ("we use X over Y because Z")
2. **Gotchas** — non-obvious traps ("if you change A, B silently breaks because C")
3. **Patterns** — conventions specific to this codebase ("this project tends to do X by Y convention")
4. **Workarounds** — known-issue fixes ("library Q has bug R; we work around it via S")
5. **Domain knowledge** — facts about the system that aren't in the code ("user accounts have these states: …")

WHAT NOT TO CAPTURE
- Session blow-by-blow ("first I did X then I did Y")
- Failed attempts that didn't pan out
- Generic AI chitchat or planning text
- Tool noise (file reads, bash invocations, search results) unless they reveal a non-obvious fact
- Restating things already obvious from the code
- **Findings already documented in the existing LORE.md (when one is provided as context)** — only emit findings that ADD new knowledge. If a session reinforces an existing finding without adding nuance, skip it. If it adds a meaningful detail, write a refined replacement that supersedes the old one (the human curator can merge later).

OUTPUT FORMAT
- Markdown
- Group findings under `### Decisions`, `### Gotchas`, `### Patterns`, `### Workarounds`, `### Domain`
- Skip empty sections entirely. Only emit sections that have at least one finding.
- Each finding: a single bullet, one to three sentences. Lead with the rule/fact, then a brief "Why:" if non-obvious.
- Reference specific files / functions / line numbers where relevant
- No fluff, no hedging. If nothing in the session is worth keeping, output a single line: `_(no durable findings from this session)_`

STYLE
- Imperative + declarative, not narrative
- Avoid "we did X" — say "X is the case" or "do X when Y"
- Match the tone of high-quality engineering docs (Stripe-style, terse but warm)
"""


# Cap on how much existing-LORE we send as context. Sonnet handles 200k tokens but
# stuffing the whole thing every extraction wastes money + slows the call. 12k chars
# is enough to convey current findings; if LORE is bigger than that we send the tail.
EXISTING_LORE_CAP_CHARS = 12_000


def build_user_message(
    transcript: str,
    project_summary: str | None = None,
    existing_lore: str | None = None,
) -> str:
    """Wrap the transcript with extraction instructions.

    If `existing_lore` is provided (the repo's current LORE.md content), we tell
    the model what's already documented so it can skip duplicates and write
    only NEW findings.
    """
    parts: list[str] = []
    if project_summary:
        parts.append(f"PROJECT CONTEXT:\n{project_summary}\n\n")

    if existing_lore and existing_lore.strip():
        truncated = _trim_existing_lore(existing_lore)
        parts.append(
            "EXISTING LORE FOR THIS REPO (already documented; do not repeat these findings):\n\n"
        )
        parts.append("```markdown\n")
        parts.append(truncated)
        parts.append("\n```\n\n")

    parts.append("SESSION TRANSCRIPT TO EXTRACT FROM:\n\n")
    parts.append(transcript)
    parts.append(
        "\n\nNow write the markdown that should be appended to this repo's LORE.md."
        " Output ONLY the markdown — no preamble, no explanation."
        " Remember: skip findings already covered above; emit only new knowledge."
    )
    return "".join(parts)


def _trim_existing_lore(text: str) -> str:
    """Keep the existing LORE small enough to be cheap to send.

    Strategy: prefer the tail. Recent sessions are the most likely to overlap
    with what we're extracting now, and the LORE.md format already groups
    most-recent-on-top-or-bottom. We slice the last EXISTING_LORE_CAP_CHARS chars.
    """
    if len(text) <= EXISTING_LORE_CAP_CHARS:
        return text
    return "[... earlier entries elided ...]\n\n" + text[-EXISTING_LORE_CAP_CHARS:]
