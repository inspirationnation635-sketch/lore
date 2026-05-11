# Changelog

All notable changes to `lore` are tracked here. Format: [Keep a Changelog](https://keepachangelog.com/) ; versioning: [SemVer](https://semver.org/).

## [Unreleased]

## [0.3.0] — 2026-05-11

### Added
- **`lore consolidate`** — a one-shot rewrite of `LORE.md` that merges duplicate / overlapping findings across all session sections. Sends the whole file to Claude with explicit instructions to preserve all information, drop duplicates, and reorganize thematically. Always writes a `LORE.md.bak` backup before overwriting; `--dry-run` prints to stdout without touching the file. Useful for repos whose LORE.md grew up before v0.2's skip-already-covered prompt, or for any project where the curated view has drifted from the per-session view.
- 7 new tests covering the consolidator (read errors, empty-file guard, backup behavior, model dispatch). Total suite: **36 passing**.

### Changed
- README + CLI help now document `consolidate`.

## [0.2.0] — 2026-05-04

### Added
- **Skip-already-covered.** Each extraction now reads the existing `LORE.md` (if any) and passes it to the model as context. The prompt instructs the model to emit only NEW findings — not repeat what's already there. The result: re-running `lore extract` on overlapping sessions produces incremental additions, not duplicate bullets. Existing-LORE input is capped at 12k chars (preserving the tail; recent entries are most likely to overlap with what we're extracting now) so the cost stays bounded for big LORE.md files.
- More tests: 29 passing across `test_parser`, `test_store`, `test_prompt`, `test_hook`. Hook handler is now verified to never raise/non-zero on bad input (so it never blocks Claude Code).

### Changed
- Prompt updated to recognize "EXISTING LORE FOR THIS REPO" and the corresponding "skip findings already covered" instruction.

## [0.1.1] — 2026-05-04

### Fixed
- README + package metadata now point at the real GitHub repo (`inspirationnation635-sketch/lore`) instead of placeholder URLs. v0.1.0's metadata had stale links — bump for visibility on the PyPI page.

## [0.1.0] — 2026-05-04

First public release. Distill Claude Code session JSONL files into a per-repo `LORE.md`.

### Features
- `lore extract` — distill all unprocessed sessions for the current repo into `docs/LORE.md`. State tracked in `.lore/state.json` so re-runs are idempotent.
- `lore status` — show pending/processed sessions for the current repo.
- `lore preview <session-id>` — dry-run extraction to stdout, no file writes.
- `lore init` — write a starter `.lore.toml` with documented defaults.
- `lore install-hook` — register a Claude Code Stop hook so extraction fires automatically on session end. Hook spawns extraction detached so Claude Code never blocks. Logs to `~/.lore/hook.log`.
- `lore uninstall-hook` — remove the Stop hook (only ours; leaves other Stop hooks alone).
- `lore hook` — internal handler for the Stop hook event (reads JSON from stdin, dispatches a detached extraction).

### Backends
- **CLI** (default if `claude` is on PATH) — shells out to local `claude --print`. Free with a Claude Code subscription, no API key needed.
- **API** — falls back to Anthropic SDK with `ANTHROPIC_API_KEY`.
- **Auto** — tries CLI first, falls back to API.

### Filtering
- Sessions matched to the current repo by their `cwd` field (matches the repo or any subdir).
- `since` window (default `30d`) drops old sessions.
- `min_messages` (default `6`) drops short sessions that almost never produce useful lore.
- `exclude_patterns` glob filter on session titles.

### Configuration
- `.lore.toml` in the repo root, all fields optional.

[Unreleased]: https://github.com/inspirationnation635-sketch/lore/compare/v0.3.0...HEAD
[0.3.0]: https://github.com/inspirationnation635-sketch/lore/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/inspirationnation635-sketch/lore/compare/v0.1.1...v0.2.0
[0.1.1]: https://github.com/inspirationnation635-sketch/lore/compare/v0.1.0...v0.1.1
[0.1.0]: https://github.com/inspirationnation635-sketch/lore/releases/tag/v0.1.0
