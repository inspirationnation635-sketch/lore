# lore

> Turn your Claude Code sessions into a `LORE.md` file your whole repo can read.

Every Claude Code session you run leaves behind a JSONL file in `~/.claude/projects/`. They contain real knowledge — bug fixes you found, architecture decisions you made, gotchas the AI bumped into. That knowledge dies in your home directory.

`lore` distills those sessions into a `docs/LORE.md` file *inside the repo itself*, so:

- Knowledge is **git-tracked** — versioned, diffable, mergeable
- Knowledge **moves with the project** — clone the repo, get the context
- **Multiple devs** on the same project all feed the same `LORE.md`
- New people onboarding read `LORE.md` first and skip a week of confused poking

## Quick start

```bash
# install
pipx install lore-cli

# from inside any git repo
lore extract        # reads relevant sessions, appends to docs/LORE.md
```

That's it. Run it again anytime — it remembers what it's already processed.

### How it talks to Claude

Two backends, auto-selected:

- **CLI (default)** — shells out to your local `claude --print`. Free if you have a Claude Code subscription. No API key needed.
- **API** — falls back to the Anthropic SDK if `claude` isn't installed. Set `ANTHROPIC_API_KEY` in your env.

Force one with `--backend cli` or `--backend api`.

## What it captures

Not chat transcripts. Not summaries. Specifically:

- **Decisions** — "We use X over Y because Z"
- **Gotchas** — "If you change A, B will silently break"
- **Patterns** — "This codebase tends to do X by Y convention"
- **Workarounds** — "Library Q has a bug with R; we work around it via S"
- **Domain knowledge** — "User accounts on this system have these states: …"

It deliberately *doesn't* capture: session blow-by-blow, debugging detours that didn't pan out, generic AI chitchat.

## Configuration

Drop a `.lore.toml` in your repo root:

```toml
[output]
path = "docs/LORE.md"          # where the lore file lives
style = "categorized"          # or "chronological"

[extraction]
model = "claude-sonnet-4-6"    # which Claude to use for distillation
since = "30d"                  # only process sessions in last 30 days
backend = "auto"               # "cli" | "api" | "auto"

[filter]
min_messages = 6               # skip tiny sessions
exclude_patterns = ["*test*"]  # skip sessions whose prompts match these
```

All fields are optional. Defaults are sensible.

## Commands

```bash
lore extract              # extract from all unprocessed sessions for this repo
lore extract --since 7d   # only sessions in last 7 days
lore extract --session ID # extract just one session by ID
lore status               # show which sessions are processed/pending
lore init                 # create a starter .lore.toml
```

## How does this differ from X?

| Tool | What it does | What `lore` does differently |
|---|---|---|
| crune | Semantic graph of all your sessions, surfaces skills | Personal vault, not in-repo |
| obsidian-second-brain | Sync notes to Obsidian | Personal vault, not in-repo |
| claude-conversation-extractor | Dump JSONL → Markdown | Raw transcripts, not distilled knowledge |
| claude-history | Search/browse sessions in TUI | Read/search, doesn't write |

`lore`'s wedge: **in the repo, distilled to what matters, auto-maintained.**

## License

MIT

## Status

v0.1 — works, ship it. Built by [@tylerw](https://github.com/tylerw) with [Axel](https://anthropic.com/claude).
