"""Tests for the killer-demo flow plus core invariants."""

from __future__ import annotations

import time
from pathlib import Path

import pytest

from memtrail import MemTrail
from memtrail.tools import anthropic_tools, openai_tools


@pytest.fixture
def mt(tmp_path: Path) -> MemTrail:
    db = tmp_path / "test.db"
    repo = MemTrail("test", db_path=db)
    yield repo
    repo.close()


def _commit(mt: MemTrail, facts, message, author="agent", remove=None):
    # Force timestamp uniqueness so log ordering is deterministic on fast machines.
    time.sleep(0.001)
    return mt.commit(facts=facts, remove=remove, message=message, author=author)


def test_first_commit_creates_head(mt: MemTrail):
    assert mt.head() is None
    c = _commit(mt, [{"id": "user.tz", "content": "PST"}], "init")
    assert mt.head() == c
    assert c.parent_hash is None


def test_facts_are_upserted(mt: MemTrail):
    _commit(mt, [{"id": "a", "content": 1}], "a=1")
    _commit(mt, [{"id": "b", "content": 2}], "b=2")
    facts = {f.id: f.content for f in mt.list_facts()}
    assert facts == {"a": 1, "b": 2}

    _commit(mt, [{"id": "a", "content": 99}], "a=99")
    facts = {f.id: f.content for f in mt.list_facts()}
    assert facts == {"a": 99, "b": 2}


def test_remove_drops_fact(mt: MemTrail):
    _commit(mt, [{"id": "a", "content": 1}, {"id": "b", "content": 2}], "init")
    _commit(mt, facts=[], remove=["a"], message="drop a")
    facts = {f.id: f.content for f in mt.list_facts()}
    assert facts == {"b": 2}


def test_log_is_newest_first(mt: MemTrail):
    c1 = _commit(mt, [{"id": "a", "content": 1}], "first")
    c2 = _commit(mt, [{"id": "b", "content": 2}], "second")
    c3 = _commit(mt, [{"id": "c", "content": 3}], "third")
    log = mt.log()
    assert [c.hash for c in log] == [c3.hash, c2.hash, c1.hash]


def test_show_returns_snapshot_at_commit(mt: MemTrail):
    c1 = _commit(mt, [{"id": "a", "content": 1}], "init")
    _commit(mt, [{"id": "a", "content": 2}], "update")
    snap = mt.show(c1.hash)
    assert snap is not None
    assert {f.id: f.content for f in snap.facts} == {"a": 1}


def test_short_hash_resolves(mt: MemTrail):
    c = _commit(mt, [{"id": "a", "content": 1}], "init")
    short = c.short()
    assert mt.show(short) is not None
    assert mt.get_commit(short).hash == c.hash


def test_blame_returns_introducing_commit(mt: MemTrail):
    c1 = _commit(mt, [{"id": "user.tz", "content": "PST"}], "learned tz")
    _commit(mt, [{"id": "user.lang", "content": "en"}], "learned lang")
    blamed = mt.blame("user.tz")
    assert blamed.hash == c1.hash


def test_blame_last_touch_vs_origin(mt: MemTrail):
    c1 = _commit(mt, [{"id": "x", "content": "v1"}], "intro")
    _commit(mt, [{"id": "y", "content": "y"}], "unrelated")
    c3 = _commit(mt, [{"id": "x", "content": "v2"}], "update x")
    assert mt.blame("x").hash == c3.hash
    assert mt.blame("x", origin=True).hash == c1.hash


def test_blame_unknown_fact(mt: MemTrail):
    _commit(mt, [{"id": "a", "content": 1}], "init")
    assert mt.blame("does-not-exist") is None


def test_diff_added_removed_changed(mt: MemTrail):
    c1 = _commit(mt, [{"id": "a", "content": 1}, {"id": "b", "content": 2}], "init")
    c2 = _commit(mt, [{"id": "a", "content": 99}, {"id": "c", "content": 3}], "mutate", )
    # Note: c2 is a patch on c1, so b is still present. Test pure replace via _diff.
    d = mt.diff(c1.hash, c2.hash)
    added_ids = [f.id for f in d.added]
    removed_ids = [f.id for f in d.removed]
    changed_ids = [a.id for a, _ in d.changed]
    assert added_ids == ["c"]
    assert removed_ids == []
    assert changed_ids == ["a"]


def test_revert_creates_new_commit_with_old_snapshot(mt: MemTrail):
    c1 = _commit(mt, [{"id": "a", "content": 1}], "init")
    _commit(mt, [{"id": "a", "content": 2}], "bad change")
    rev = mt.revert(c1.hash, author="agent")
    assert rev.parent_hash != c1.hash  # new commit on top of HEAD-before-revert
    assert mt.head().hash == rev.hash
    assert {f.id: f.content for f in mt.list_facts()} == {"a": 1}


def test_killer_demo_blame_then_revert(mt: MemTrail):
    """The killer demo: agent introduces a wrong fact, blames it, reverts."""
    good = _commit(mt, [{"id": "user.tz", "content": "America/Los_Angeles"}], "from greeting")
    # Hallucinated tool result writes a wrong fact.
    bad = _commit(mt, [{"id": "user.tz", "content": "Mars/Olympus_Mons"}],
                  "tool result (later found to be hallucinated)",
                  author="bad-tool")
    # Agent investigates.
    blamed = mt.blame("user.tz")
    assert blamed.hash == bad.hash
    assert blamed.author == "bad-tool"
    # Revert to the good state.
    rev = mt.revert(good.hash, author="agent")
    facts = {f.id: f.content for f in mt.list_facts()}
    assert facts == {"user.tz": "America/Los_Angeles"}
    # Provenance preserved: bad commit is still in history.
    log_authors = [c.author for c in mt.log()]
    assert "bad-tool" in log_authors


def test_persistence_across_instances(tmp_path: Path):
    db = tmp_path / "persist.db"
    mt1 = MemTrail("p", db_path=db)
    c = mt1.commit(facts=[{"id": "a", "content": 1}], message="init")
    mt1.close()
    mt2 = MemTrail("p", db_path=db)
    assert mt2.head().hash == c.hash
    assert {f.id: f.content for f in mt2.list_facts()} == {"a": 1}
    mt2.close()


def test_content_addressing_dedupes_identical_snapshots(mt: MemTrail):
    c1 = _commit(mt, [{"id": "a", "content": 1}], "first")
    c2 = _commit(mt, [{"id": "a", "content": 1}], "noop")
    # Same snapshot content → same snapshot hash.
    assert c1.snapshot_hash == c2.snapshot_hash
    # But different commit hashes (parent + timestamp + message differ).
    assert c1.hash != c2.hash


# ---- tool adapter tests ----

def test_anthropic_tools_dispatch_round_trip(mt: MemTrail):
    tools, dispatch = anthropic_tools(mt)
    names = {t["name"] for t in tools}
    assert names == {
        "memtrail_commit", "memtrail_log", "memtrail_show",
        "memtrail_blame", "memtrail_diff", "memtrail_revert",
    }
    # All Anthropic tool defs must have input_schema (not parameters).
    assert all("input_schema" in t for t in tools)

    res = dispatch("memtrail_commit", {
        "facts": [{"id": "k", "content": "v"}],
        "message": "from agent",
        "author": "agent",
    })
    assert "hash" in res

    log = dispatch("memtrail_log", {"limit": 5})
    assert len(log) == 1
    assert log[0]["author"] == "agent"

    blamed = dispatch("memtrail_blame", {"fact_id": "k"})
    assert blamed["short"] == res["short"]

    snap = dispatch("memtrail_show", {"commit": res["short"]})
    assert snap["facts"][0]["id"] == "k"


def test_openai_tools_have_function_envelope(mt: MemTrail):
    tools, _ = openai_tools(mt)
    assert all(t["type"] == "function" for t in tools)
    assert all("parameters" in t["function"] for t in tools)


def test_anthropic_dispatch_unknown_tool_raises(mt: MemTrail):
    _, dispatch = anthropic_tools(mt)
    with pytest.raises(ValueError):
        dispatch("not_a_tool", {})


def test_anthropic_dispatch_blame_missing_fact(mt: MemTrail):
    _, dispatch = anthropic_tools(mt)
    dispatch("memtrail_commit", {"facts": [{"id": "a", "content": 1}], "message": "init"})
    res = dispatch("memtrail_blame", {"fact_id": "missing"})
    assert "error" in res
