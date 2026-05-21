"""memtrail CLI.

Usage:
    memtrail --repo <name> log [--limit N]
    memtrail --repo <name> show <commit>
    memtrail --repo <name> blame <fact_id> [--origin]
    memtrail --repo <name> diff <a> <b>
    memtrail --repo <name> revert <commit> [--message MSG]
    memtrail --repo <name> facts [<commit>]
    memtrail --repo <name> commit --fact id=value [...] [--remove id ...] -m MSG [--author A]
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Optional

from memtrail import MemTrail, __version__


def _make_repo_parent() -> argparse.ArgumentParser:
    """A parent parser exposing --repo / --db. Subcommands inherit it via `parents=`."""
    parent = argparse.ArgumentParser(add_help=False)
    parent.add_argument(
        "--repo",
        default="default",
        help="Repo name (default: 'default'). Stored at ~/.memtrail/<repo>.db",
    )
    parent.add_argument(
        "--db",
        default=None,
        help="Override the database path entirely.",
    )
    return parent


def _open(args) -> MemTrail:
    return MemTrail(args.repo, db_path=args.db)


def _print_commit_line(c) -> None:
    print(f"{c.short()}  {c.timestamp}  {c.author:<24}  {c.message}")


def _parse_fact_arg(s: str) -> dict:
    """Parse `id=value` or `id=@file.json`. Plain values are stored as strings."""
    if "=" not in s:
        raise SystemExit(f"--fact must be id=value, got: {s!r}")
    fid, _, raw = s.partition("=")
    fid = fid.strip()
    if not fid:
        raise SystemExit(f"--fact id is empty in: {s!r}")
    if raw.startswith("@"):
        with open(raw[1:], "r", encoding="utf-8") as fh:
            content = json.load(fh)
    else:
        try:
            content = json.loads(raw)
        except json.JSONDecodeError:
            content = raw
    return {"id": fid, "content": content}


def cmd_log(args) -> int:
    mt = _open(args)
    commits = mt.log(limit=args.limit)
    if not commits:
        print("(no commits yet)")
        return 0
    for c in commits:
        _print_commit_line(c)
    return 0


def cmd_show(args) -> int:
    mt = _open(args)
    snap = mt.show(args.commit)
    if snap is None:
        print(f"unknown commit: {args.commit}", file=sys.stderr)
        return 1
    print(json.dumps(snap.to_dict(), indent=2, ensure_ascii=False))
    return 0


def cmd_blame(args) -> int:
    mt = _open(args)
    c = mt.blame(args.fact_id, origin=args.origin)
    if c is None:
        print(f"no commit touches fact_id: {args.fact_id}", file=sys.stderr)
        return 1
    _print_commit_line(c)
    return 0


def cmd_diff(args) -> int:
    mt = _open(args)
    d = mt.diff(args.a, args.b)
    print(json.dumps(d.to_dict(), indent=2, ensure_ascii=False))
    return 0


def cmd_revert(args) -> int:
    mt = _open(args)
    c = mt.revert(args.commit, message=args.message, author=args.author)
    _print_commit_line(c)
    return 0


def cmd_facts(args) -> int:
    mt = _open(args)
    facts = mt.list_facts(commit_ref=args.commit)
    if not facts:
        print("(no facts)")
        return 0
    for f in sorted(facts, key=lambda x: x.id):
        print(f"{f.id}\t{json.dumps(f.content, ensure_ascii=False)}")
    return 0


def cmd_commit(args) -> int:
    mt = _open(args)
    facts = [_parse_fact_arg(s) for s in (args.fact or [])]
    c = mt.commit(
        facts=facts,
        remove=args.remove or [],
        message=args.message,
        author=args.author,
    )
    _print_commit_line(c)
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="memtrail", description="Audit and time-travel for AI memory.")
    p.add_argument("--version", action="version", version=f"memtrail {__version__}")
    repo_parent = _make_repo_parent()
    sub = p.add_subparsers(dest="cmd", required=True)

    pl = sub.add_parser("log", parents=[repo_parent], help="List recent commits.")
    pl.add_argument("--limit", type=int, default=20)
    pl.set_defaults(func=cmd_log)

    ps = sub.add_parser("show", parents=[repo_parent], help="Show snapshot at commit.")
    ps.add_argument("commit")
    ps.set_defaults(func=cmd_show)

    pb = sub.add_parser("blame", parents=[repo_parent], help="Find commit that introduced/touched a fact.")
    pb.add_argument("fact_id")
    pb.add_argument("--origin", action="store_true", help="Return the introducing commit.")
    pb.set_defaults(func=cmd_blame)

    pd = sub.add_parser("diff", parents=[repo_parent], help="Diff two commits.")
    pd.add_argument("a")
    pd.add_argument("b")
    pd.set_defaults(func=cmd_diff)

    pr = sub.add_parser("revert", parents=[repo_parent], help="Revert to a prior commit (creates a new commit).")
    pr.add_argument("commit")
    pr.add_argument("-m", "--message", default=None)
    pr.add_argument("--author", default="cli")
    pr.set_defaults(func=cmd_revert)

    pf = sub.add_parser("facts", parents=[repo_parent], help="List facts at a commit (default HEAD).")
    pf.add_argument("commit", nargs="?", default=None)
    pf.set_defaults(func=cmd_facts)

    pc = sub.add_parser("commit", parents=[repo_parent], help="Create a commit from CLI input.")
    pc.add_argument("--fact", action="append", help="Repeatable: id=value or id=@file.json")
    pc.add_argument("--remove", action="append", help="Repeatable: fact id to remove.")
    pc.add_argument("-m", "--message", required=True)
    pc.add_argument("--author", default="cli")
    pc.set_defaults(func=cmd_commit)

    return p


def main(argv: Optional[list[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
