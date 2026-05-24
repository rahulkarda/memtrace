"""
memtrail visual demo — runs the killer-flow as an animated terminal walkthrough.

Pure stdlib + ANSI escapes. No external deps.
"""
from __future__ import annotations

import os
import shutil
import sys
import time
from pathlib import Path

from memtrail import MemTrail


# --- terminal helpers --------------------------------------------------------

CSI = "\033["

class C:
    R = f"{CSI}0m"
    BOLD = f"{CSI}1m"
    DIM = f"{CSI}2m"
    ITAL = f"{CSI}3m"
    UNDR = f"{CSI}4m"

    BLACK = f"{CSI}30m"
    RED = f"{CSI}31m"
    GREEN = f"{CSI}32m"
    YELLOW = f"{CSI}33m"
    BLUE = f"{CSI}34m"
    MAGENTA = f"{CSI}35m"
    CYAN = f"{CSI}36m"
    WHITE = f"{CSI}37m"
    GREY = f"{CSI}90m"

    BG_RED = f"{CSI}41m"
    BG_GREEN = f"{CSI}42m"
    BG_YELLOW = f"{CSI}43m"
    BG_BLUE = f"{CSI}44m"
    BG_GREY = f"{CSI}100m"


def cols() -> int:
    try:
        return shutil.get_terminal_size().columns
    except Exception:
        return 80


def hr(char: str = "─", color: str = C.GREY) -> None:
    print(color + char * cols() + C.R)


def banner(title: str, color: str = C.CYAN) -> None:
    width = cols()
    bar = "═" * (width - len(title) - 4)
    print()
    print(f"{color}{C.BOLD}╔══ {title} {bar}{C.R}")


def step(msg: str, delay: float = 0.0) -> None:
    print(f"  {C.YELLOW}▸{C.R} {msg}")
    if delay:
        time.sleep(delay)


def slow_print(s: str, per_char: float = 0.0):
    if per_char <= 0:
        print(s)
        return
    for ch in s:
        sys.stdout.write(ch)
        sys.stdout.flush()
        time.sleep(per_char)
    sys.stdout.write("\n")


def pause(seconds: float = 0.6) -> None:
    time.sleep(seconds)


# --- domain helpers ----------------------------------------------------------

def author_color(author: str) -> str:
    return {
        "agent":        C.GREEN,
        "weather-tool": C.RED,
        "bad-tool":     C.RED,
    }.get(author, C.MAGENTA)


def commit_node(c, *, marker: str = "●", highlight: bool = False) -> str:
    col = author_color(c.author)
    short = c.short()[:8]
    msg = c.message
    if len(msg) > 50:
        msg = msg[:47] + "..."
    if highlight:
        return f"{C.BOLD}{C.BG_YELLOW}{C.BLACK} {marker} {short}  {c.author:14}  {msg} {C.R}"
    return f"{col}{marker}{C.R} {C.DIM}{short}{C.R}  {col}{c.author:14}{C.R}  {msg}"


def render_graph(mt: MemTrail, *, blame_hash: str | None = None, head_label: str = "HEAD") -> None:
    commits = mt.log()
    if not commits:
        print(f"  {C.DIM}(empty){C.R}")
        return
    print()
    for i, c in enumerate(commits):
        is_head = (i == 0)
        is_blamed = blame_hash and c.hash == blame_hash
        prefix_label = ""
        if is_head:
            prefix_label = f"{C.BOLD}{C.CYAN}{head_label}{C.R} "
        if is_blamed:
            print(f"        {C.RED}{C.BOLD}↓ blame points here{C.R}")
        line = commit_node(c, highlight=is_blamed)
        print(f"  {prefix_label}{line}")
        # parent edge
        if i < len(commits) - 1:
            print(f"  {C.DIM}│{C.R}")
    print()


def render_facts(mt: MemTrail, *, highlight_id: str | None = None) -> None:
    facts = list(mt.list_facts())
    if not facts:
        print(f"  {C.DIM}(no facts){C.R}")
        return
    print()
    print(f"  {C.BOLD}{C.UNDR}current memory{C.R}")
    for f in facts:
        if f.id == highlight_id:
            print(f"    {C.BG_RED}{C.WHITE}{C.BOLD} {f.id} = {f.content!r} {C.R}  {C.RED}← suspicious{C.R}")
        else:
            print(f"    {C.GREEN}{f.id}{C.R} = {C.YELLOW}{f.content!r}{C.R}")
    print()


def render_diff(mt: MemTrail, before, after) -> None:
    d = mt.diff(before.hash, after.hash)
    print()
    print(f"  {C.BOLD}diff {C.DIM}{before.short()[:8]}{C.R}{C.BOLD} → {C.DIM}{after.short()[:8]}{C.R}")
    for f in d.added:
        print(f"    {C.GREEN}+ {f.id} = {f.content!r}{C.R}")
    for f in d.removed:
        print(f"    {C.RED}- {f.id} = {f.content!r}{C.R}")
    for old, new in d.changed:
        print(f"    {C.RED}~ {old.id}: {old.content!r}{C.R}")
        print(f"    {C.GREEN}                {new.content!r}{C.R}")
    print()


# --- the demo ----------------------------------------------------------------

def run():
    # fresh db each run
    db = Path("/tmp/memtrail_visual.db")
    if db.exists():
        db.unlink()

    mt = MemTrail("visual-demo", db_path=db)

    # title splash
    print()
    title = "memtrail — audit & time-travel for AI agent memory"
    print(f"  {C.BOLD}{C.CYAN}{title}{C.R}")
    print(f"  {C.DIM}{'─' * len(title)}{C.R}")
    print(f"  {C.DIM}install: pip install memtrail   |   github: rahulkarda/memtrail{C.R}")
    pause(1.2)

    # ============================================================
    banner("Act I — agent learns about the user", C.GREEN)
    # ============================================================
    step("user says: \"hey, I'm in LA — what time is the meeting?\"", 0.4)
    step("agent commits the timezone it just inferred...", 0.4)
    c1 = mt.commit(
        facts=[{"id": "user.tz", "content": "America/Los_Angeles"}],
        message="learned tz from greeting",
        author="agent",
    )
    pause(0.4)
    render_graph(mt)
    render_facts(mt)
    pause(0.8)

    step("a few turns later, the agent picks up another fact...", 0.4)
    c2 = mt.commit(
        facts=[{"id": "user.lang", "content": "en"}],
        message="user typed in english",
        author="agent",
    )
    pause(0.3)
    render_graph(mt)
    render_facts(mt)
    pause(1.0)

    # ============================================================
    banner("Act II — a hallucinating tool poisons memory", C.RED)
    # ============================================================
    step("an external tool returns a bogus result and overwrites user.tz...", 0.5)
    pause(0.3)
    c3 = mt.commit(
        facts=[{"id": "user.tz", "content": "Mars/Olympus_Mons"}],
        message="tool result (later found hallucinated)",
        author="weather-tool",
    )
    pause(0.4)
    render_graph(mt)
    render_facts(mt, highlight_id="user.tz")
    pause(1.0)

    # ============================================================
    banner("Act III — agent investigates with blame", C.YELLOW)
    # ============================================================
    step("agent: \"wait, user.tz looks wrong. who wrote that?\"", 0.5)
    pause(0.3)
    blamed = mt.blame("user.tz")
    print(f"\n  {C.BOLD}> mt.blame(\"user.tz\"){C.R}")
    pause(0.5)
    render_graph(mt, blame_hash=blamed.hash)
    print(f"  {C.RED}{C.BOLD}culprit:{C.R} {blamed.author}  ({blamed.short()[:8]})")
    print(f"  {C.DIM}message: \"{blamed.message}\"{C.R}")
    pause(1.0)

    step("agent: \"and what was it before this commit?\"", 0.4)
    origin = mt.blame("user.tz", origin=True)
    print(f"\n  {C.BOLD}> mt.blame(\"user.tz\", origin=True){C.R}")
    pause(0.3)
    render_graph(mt, blame_hash=origin.hash)
    print(f"  {C.GREEN}{C.BOLD}original:{C.R} {origin.author}  ({origin.short()[:8]})")
    print(f"  {C.DIM}message: \"{origin.message}\"{C.R}")
    pause(1.0)

    # ============================================================
    banner("Act IV — diff confirms the damage", C.MAGENTA)
    # ============================================================
    step("agent compares the two commits to see what changed exactly...", 0.4)
    render_diff(mt, c2, c3)
    pause(1.2)

    # ============================================================
    banner("Act V — revert restores trust", C.CYAN)
    # ============================================================
    step("agent reverts to the last good snapshot...", 0.4)
    rev = mt.revert(c2.hash, author="agent")
    pause(0.5)
    print(f"\n  {C.BOLD}> mt.revert({c2.short()[:8]}){C.R}")
    pause(0.3)
    render_graph(mt)
    render_facts(mt)
    pause(0.5)

    print(f"  {C.GREEN}{C.BOLD}✓ memory restored.{C.R} the bad commit is still in history — provenance preserved.")
    pause(1.0)

    # ============================================================
    banner("recap — six tools, callable from inside the agent loop", C.BLUE)
    # ============================================================
    tools = [
        ("commit", "persist a memory change as a versioned commit"),
        ("log",    "list recent commits, newest first"),
        ("show",   "return all facts at a specific commit"),
        ("blame",  "find the commit that introduced/touched a fact"),
        ("diff",   "compare two commits — added / removed / changed"),
        ("revert", "create a new commit restoring a prior state"),
    ]
    print()
    for name, desc in tools:
        print(f"   {C.CYAN}●{C.R} {C.BOLD}memtrail_{name:7}{C.R}  {C.DIM}{desc}{C.R}")
    print()
    print(f"  {C.DIM}ships in both Anthropic (input_schema) and OpenAI (function-tool) shapes.{C.R}")
    print()
    print(f"  {C.BOLD}{C.GREEN}pip install memtrail{C.R}  •  {C.DIM}https://pypi.org/project/memtrail/{C.R}")
    print()

    mt.close()


if __name__ == "__main__":
    try:
        run()
    except KeyboardInterrupt:
        print(f"\n{C.DIM}aborted.{C.R}")
        sys.exit(1)
