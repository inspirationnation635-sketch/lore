"""argparse-based CLI for lore."""

from __future__ import annotations

import argparse
import fnmatch
import sys
from pathlib import Path

from . import __version__
from .config import Config, load as load_config
from .consolidator import consolidate, write_with_backup
from .extractor import EMPTY_MARKER, extract
from .hook import cmd_hook, cmd_install_hook, cmd_uninstall_hook
from .parser import Session, find_sessions_for_repo, parse_session_file, parse_since
from .store import State, append_extraction


# ---------- helpers ----------

def _find_repo_root(start: Path) -> Path:
    """Walk up from start looking for a .git dir; fall back to start."""
    cur = start.resolve()
    for _ in range(20):
        if (cur / ".git").exists():
            return cur
        if cur.parent == cur:
            break
        cur = cur.parent
    return start.resolve()


def _filter_sessions(
    sessions: list[Session], cfg: Config, only_session_id: str | None = None
) -> list[Session]:
    out = []
    for s in sessions:
        if only_session_id and not s.session_id.startswith(only_session_id):
            continue
        # don't apply min_messages filter when a specific session was requested
        if only_session_id is None and len(s.messages) < cfg.min_messages:
            continue
        if any(fnmatch.fnmatch((s.title or "").lower(), pat.lower()) for pat in cfg.exclude_patterns):
            continue
        out.append(s)
    return out


# ---------- commands ----------

def cmd_extract(args: argparse.Namespace) -> int:
    cfg = load_config(_find_repo_root(Path.cwd()))
    state = State.load(cfg.state_path)

    def emit(line: str) -> None:
        if not args.quiet:
            print(line)

    since = parse_since(args.since or cfg.since)
    if args.session:
        # explicit single session: still pull all candidate paths
        all_sessions = find_sessions_for_repo(cfg.repo_root, since=None)
        sessions = _filter_sessions(all_sessions, cfg, only_session_id=args.session)
        if not sessions:
            print(f"no session matched id {args.session!r} for this repo", file=sys.stderr)
            return 1
    else:
        all_sessions = find_sessions_for_repo(cfg.repo_root, since=since)
        sessions = _filter_sessions(all_sessions, cfg)

    pending = [s for s in sessions if s.session_id not in state.processed]
    if not pending:
        emit(f"nothing to do — {len(sessions)} candidate session(s), all already processed.")
        return 0

    emit(f"processing {len(pending)} session(s)...")
    written = 0
    skipped = 0
    failed = 0
    for s in pending:
        label = s.title or s.session_id[:8]
        try:
            ext = extract(
                s,
                model=cfg.model,
                backend=args.backend or cfg.backend,
                existing_lore_path=cfg.output_path,
            )
        except Exception as e:
            print(f"  [fail]  {label} — {e}", file=sys.stderr)
            failed += 1
            continue

        if not ext.markdown.strip() or ext.markdown.strip() == EMPTY_MARKER:
            emit(f"  [skip]  {label} (no durable findings)")
            state.mark(s.session_id)
            skipped += 1
            continue

        if append_extraction(cfg.output_path, ext, started_at=s.started_at):
            # Always print writes — that's the user-visible signal even in --quiet mode.
            print(f"  [write] {label} -> {cfg.output_path}")
            state.mark(s.session_id)
            written += 1

    state.save(cfg.state_path)
    emit(f"\ndone. wrote {written}, skipped {skipped}, failed {failed}.")
    return 0 if failed == 0 else 2


def cmd_status(args: argparse.Namespace) -> int:
    cfg = load_config(_find_repo_root(Path.cwd()))
    state = State.load(cfg.state_path)
    since = parse_since(args.since or cfg.since)
    all_sessions = find_sessions_for_repo(cfg.repo_root, since=since)
    candidates = _filter_sessions(all_sessions, cfg)
    pending = [s for s in candidates if s.session_id not in state.processed]

    print(f"repo: {cfg.repo_root}")
    print(f"output: {cfg.output_path}")
    print(f"state:  {cfg.state_path}")
    print(f"window: {args.since or cfg.since}")
    print()
    print(f"sessions found in window: {len(all_sessions)}")
    print(f"  passing filter:         {len(candidates)}")
    print(f"  already processed:      {len(candidates) - len(pending)}")
    print(f"  pending:                {len(pending)}")
    if pending:
        print("\npending:")
        for s in pending[:20]:
            label = s.title or "(untitled)"
            print(f"  {s.session_id[:8]}  {label}  ({len(s.messages)} msgs)")
        if len(pending) > 20:
            print(f"  ... and {len(pending) - 20} more")
    return 0


def cmd_preview(args: argparse.Namespace) -> int:
    """Run extraction on one session and print to stdout — no write, no state update."""
    cfg = load_config(_find_repo_root(Path.cwd()))

    all_sessions = find_sessions_for_repo(cfg.repo_root, since=None)
    sessions = _filter_sessions(all_sessions, cfg, only_session_id=args.session)
    if not sessions:
        print(f"no session matched id {args.session!r} for this repo", file=sys.stderr)
        return 1
    if len(sessions) > 1:
        print(f"prefix {args.session!r} matched {len(sessions)} sessions; use a longer prefix.",
              file=sys.stderr)
        for s in sessions[:5]:
            print(f"  {s.session_id}  {s.title or '(untitled)'}", file=sys.stderr)
        return 1

    s = sessions[0]
    label = s.title or s.session_id[:8]
    print(f"# preview — {label}  ({len(s.messages)} msgs)\n", file=sys.stderr)
    try:
        ext = extract(
            s,
            model=cfg.model,
            backend=args.backend or cfg.backend,
            existing_lore_path=cfg.output_path,
        )
    except Exception as e:
        print(f"failed: {e}", file=sys.stderr)
        return 2
    print(ext.markdown)
    return 0


def cmd_consolidate(args: argparse.Namespace) -> int:
    """Merge duplicate findings in LORE.md via Claude.

    With --dry-run, prints the consolidated result to stdout without overwriting.
    Without --dry-run, writes a `.bak` backup of the original alongside the new file.
    """
    cfg = load_config(_find_repo_root(Path.cwd()))
    lore_path = cfg.output_path

    if not lore_path.exists():
        print(f"no LORE.md found at {lore_path}", file=sys.stderr)
        print("run `lore extract` first to produce one.", file=sys.stderr)
        return 1

    print(f"consolidating {lore_path} ...", file=sys.stderr)
    try:
        original, consolidated = consolidate(
            lore_path,
            model=cfg.model,
            backend=args.backend or cfg.backend,
        )
    except Exception as e:
        print(f"failed: {e}", file=sys.stderr)
        return 2

    if not consolidated.strip():
        print("consolidation returned empty output — refusing to overwrite.", file=sys.stderr)
        return 2

    if args.dry_run:
        print(consolidated)
        return 0

    backup = write_with_backup(lore_path, consolidated)
    orig_lines = len(original.splitlines())
    new_lines = len(consolidated.splitlines())
    print(f"  backup: {backup}", file=sys.stderr)
    print(f"  wrote:  {lore_path}  ({orig_lines} -> {new_lines} lines)", file=sys.stderr)
    print(f"\nreview the change with: diff {backup} {lore_path}", file=sys.stderr)
    return 0


def cmd_init(args: argparse.Namespace) -> int:
    repo_root = _find_repo_root(Path.cwd())
    target = repo_root / ".lore.toml"
    if target.exists() and not args.force:
        print(f"{target} already exists. use --force to overwrite.", file=sys.stderr)
        return 1
    target.write_text(_DEFAULT_TOML)
    print(f"wrote {target}")
    return 0


_DEFAULT_TOML = """# Configuration for lore.
# All fields optional — these are the defaults.

[output]
path = "docs/LORE.md"          # where the lore file lives
style = "categorized"          # "categorized" or "chronological"

[extraction]
model = "claude-sonnet-4-6"    # which Claude to use
since = "30d"                  # only process sessions in last N days/hours/minutes (e.g. "30d", "24h")
backend = "auto"               # "cli" uses local `claude --print` (free w/ Claude Code subscription)
                               # "api" uses ANTHROPIC_API_KEY (BYOK)
                               # "auto" tries cli first, falls back to api

[filter]
min_messages = 6               # skip sessions with fewer than this many messages
exclude_patterns = []          # session-title globs to skip, e.g. ["*test*"]
"""


# ---------- main ----------

def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="lore", description="Turn Claude Code sessions into a LORE.md file.")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    p_extract = sub.add_parser("extract", help="extract pending sessions into LORE.md")
    p_extract.add_argument("--since", help="time window, e.g. '7d', '24h' (overrides config)")
    p_extract.add_argument("--session", help="extract only this session id (prefix ok)")
    p_extract.add_argument("--backend", choices=["auto", "cli", "api"], default=None,
                           help="'cli' uses local `claude --print` (free w/ subscription); 'api' uses ANTHROPIC_API_KEY; 'auto' tries cli then api")
    p_extract.add_argument("--quiet", "-q", action="store_true",
                           help="suppress progress lines (writes still print). useful for hooks/cron.")
    p_extract.set_defaults(func=cmd_extract)

    p_status = sub.add_parser("status", help="show which sessions are processed/pending")
    p_status.add_argument("--since", help="time window override")
    p_status.set_defaults(func=cmd_status)

    p_preview = sub.add_parser("preview", help="extract one session and print to stdout (dry run, no write)")
    p_preview.add_argument("session", help="session id (prefix ok)")
    p_preview.add_argument("--backend", choices=["auto", "cli", "api"], default=None)
    p_preview.set_defaults(func=cmd_preview)

    p_consolidate = sub.add_parser("consolidate",
        help="merge duplicate findings in LORE.md via Claude (rewrites the file, makes a .bak)")
    p_consolidate.add_argument("--dry-run", action="store_true",
        help="print the consolidated output to stdout without overwriting")
    p_consolidate.add_argument("--backend", choices=["auto", "cli", "api"], default=None)
    p_consolidate.set_defaults(func=cmd_consolidate)

    p_init = sub.add_parser("init", help="write a starter .lore.toml in the repo root")
    p_init.add_argument("--force", action="store_true", help="overwrite existing config")
    p_init.set_defaults(func=cmd_init)

    p_install = sub.add_parser("install-hook",
        help="add a Claude Code Stop hook so lore auto-extracts on session end")
    p_install.set_defaults(func=cmd_install_hook)

    p_uninstall = sub.add_parser("uninstall-hook", help="remove the Stop hook")
    p_uninstall.set_defaults(func=cmd_uninstall_hook)

    p_hookrun = sub.add_parser("hook", help="(internal) Stop-hook handler — reads JSON from stdin")
    p_hookrun.set_defaults(func=cmd_hook)

    args = p.parse_args(argv)
    try:
        return args.func(args)
    except KeyboardInterrupt:
        print("\ninterrupted", file=sys.stderr)
        return 130


if __name__ == "__main__":
    sys.exit(main())
