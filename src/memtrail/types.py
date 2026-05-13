"""Core data types for memtrail."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field, asdict
from typing import Any, Optional


def canonical_json(obj: Any) -> str:
    """Stable JSON serialization for content-addressing."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def content_hash(obj: Any) -> str:
    """SHA-256 of canonical JSON. Returned as a 64-char hex string."""
    return hashlib.sha256(canonical_json(obj).encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class Fact:
    """An atomic memory item. Caller-provided `id` enables targeted blame."""

    id: str
    content: Any
    metadata: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {"id": self.id, "content": self.content, "metadata": dict(self.metadata)}

    @classmethod
    def from_dict(cls, d: dict) -> "Fact":
        return cls(id=d["id"], content=d["content"], metadata=dict(d.get("metadata") or {}))


@dataclass(frozen=True)
class Snapshot:
    """A set of facts at a point in time. Hashed by canonical JSON of sorted facts."""

    facts: tuple[Fact, ...]

    @property
    def hash(self) -> str:
        return content_hash([f.to_dict() for f in self._sorted()])

    def _sorted(self) -> list[Fact]:
        return sorted(self.facts, key=lambda f: f.id)

    def get(self, fact_id: str) -> Optional[Fact]:
        for f in self.facts:
            if f.id == fact_id:
                return f
        return None

    def ids(self) -> set[str]:
        return {f.id for f in self.facts}

    def to_dict(self) -> dict:
        return {"facts": [f.to_dict() for f in self._sorted()]}

    @classmethod
    def from_dict(cls, d: dict) -> "Snapshot":
        return cls(facts=tuple(Fact.from_dict(x) for x in d.get("facts", [])))

    @classmethod
    def empty(cls) -> "Snapshot":
        return cls(facts=())


@dataclass(frozen=True)
class Commit:
    """A versioned snapshot. `hash` is content-addressed over the commit metadata + snapshot."""

    hash: str
    parent_hash: Optional[str]
    snapshot_hash: str
    author: str
    message: str
    timestamp: str  # ISO-8601 UTC

    def short(self) -> str:
        return self.hash[:12]

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class Diff:
    """Difference between two snapshots."""

    added: tuple[Fact, ...]      # facts present in B, not A
    removed: tuple[Fact, ...]    # facts present in A, not B
    changed: tuple[tuple[Fact, Fact], ...]  # (before, after) for facts whose content changed

    def is_empty(self) -> bool:
        return not (self.added or self.removed or self.changed)

    def to_dict(self) -> dict:
        return {
            "added": [f.to_dict() for f in self.added],
            "removed": [f.to_dict() for f in self.removed],
            "changed": [
                {"before": a.to_dict(), "after": b.to_dict()} for a, b in self.changed
            ],
        }


def compute_commit_hash(
    parent_hash: Optional[str],
    snapshot_hash: str,
    author: str,
    message: str,
    timestamp: str,
) -> str:
    return content_hash(
        {
            "parent_hash": parent_hash,
            "snapshot_hash": snapshot_hash,
            "author": author,
            "message": message,
            "timestamp": timestamp,
        }
    )
