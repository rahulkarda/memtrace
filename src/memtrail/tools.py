"""Agent-callable tool adapters for memtrail.

Returns tool schemas in provider-native shapes plus a `dispatch` callable that
routes a tool invocation to the right MemTrail method.
"""

from __future__ import annotations

from typing import Any, Callable

from memtrail.api import MemTrail


ToolSchema = dict[str, Any]
Dispatcher = Callable[[str, dict], Any]


def _tool_definitions() -> list[ToolSchema]:
    """Provider-neutral tool definitions. Adapters re-shape these."""
    return [
        {
            "name": "memtrail_commit",
            "description": (
                "Persist a memory change as a versioned commit. Use this when the "
                "agent learns a new fact, updates an existing one, or wants to "
                "make a memory state durable and auditable."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "facts": {
                        "type": "array",
                        "description": (
                            "Facts to add or update. Each fact has a stable id, content, "
                            "and optional metadata. Same-id facts overwrite previous values."
                        ),
                        "items": {
                            "type": "object",
                            "properties": {
                                "id": {"type": "string"},
                                "content": {},
                                "metadata": {"type": "object"},
                            },
                            "required": ["id", "content"],
                        },
                    },
                    "remove": {
                        "type": "array",
                        "description": "Fact ids to remove from the memory.",
                        "items": {"type": "string"},
                    },
                    "message": {
                        "type": "string",
                        "description": "Why this change is being committed.",
                    },
                    "author": {
                        "type": "string",
                        "description": "Identifier of the author (model name, user, etc.).",
                    },
                },
                "required": ["message"],
            },
        },
        {
            "name": "memtrail_log",
            "description": (
                "List recent memory commits, newest first. Use to understand "
                "how the memory has evolved over time."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "limit": {"type": "integer", "default": 20},
                },
            },
        },
        {
            "name": "memtrail_show",
            "description": (
                "Return all facts in the memory at a specific commit (full snapshot). "
                "Use to inspect past states."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "commit": {
                        "type": "string",
                        "description": "Commit hash (full or short) or ref name.",
                    },
                },
                "required": ["commit"],
            },
        },
        {
            "name": "memtrail_blame",
            "description": (
                "Return the commit that introduced or last touched a given fact id. "
                "Use to investigate WHY the agent believes a particular thing."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "fact_id": {"type": "string"},
                    "origin": {
                        "type": "boolean",
                        "default": False,
                        "description": (
                            "If true, return the FIRST commit that introduced the fact. "
                            "Default returns the most recent commit that changed it."
                        ),
                    },
                },
                "required": ["fact_id"],
            },
        },
        {
            "name": "memtrail_diff",
            "description": (
                "Compare two commits and return added / removed / changed facts."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "a": {"type": "string", "description": "Earlier commit hash or ref."},
                    "b": {"type": "string", "description": "Later commit hash or ref."},
                },
                "required": ["a", "b"],
            },
        },
        {
            "name": "memtrail_revert",
            "description": (
                "Create a new commit restoring the memory state at a given commit. "
                "Use to roll back after discovering a bad fact."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "commit": {"type": "string"},
                    "message": {"type": "string"},
                    "author": {"type": "string"},
                },
                "required": ["commit"],
            },
        },
    ]


def _make_dispatcher(mt: MemTrail) -> Dispatcher:
    def dispatch(name: str, args: dict) -> Any:
        args = args or {}
        if name == "memtrail_commit":
            commit = mt.commit(
                facts=args.get("facts") or [],
                remove=args.get("remove") or [],
                message=args.get("message", ""),
                author=args.get("author", "agent"),
            )
            return {
                "hash": commit.hash,
                "short": commit.short(),
                "parent": commit.parent_hash,
                "timestamp": commit.timestamp,
                "message": commit.message,
                "author": commit.author,
            }
        if name == "memtrail_log":
            limit = int(args.get("limit", 20))
            return [
                {
                    "hash": c.hash,
                    "short": c.short(),
                    "parent": c.parent_hash,
                    "timestamp": c.timestamp,
                    "author": c.author,
                    "message": c.message,
                }
                for c in mt.log(limit=limit)
            ]
        if name == "memtrail_show":
            snap = mt.show(args["commit"])
            if snap is None:
                return {"error": f"unknown commit: {args['commit']}"}
            return snap.to_dict()
        if name == "memtrail_blame":
            commit = mt.blame(args["fact_id"], origin=bool(args.get("origin", False)))
            if commit is None:
                return {"error": f"no commit found for fact_id: {args['fact_id']}"}
            return {
                "hash": commit.hash,
                "short": commit.short(),
                "timestamp": commit.timestamp,
                "author": commit.author,
                "message": commit.message,
            }
        if name == "memtrail_diff":
            return mt.diff(args["a"], args["b"]).to_dict()
        if name == "memtrail_revert":
            commit = mt.revert(
                args["commit"],
                message=args.get("message"),
                author=args.get("author", "agent"),
            )
            return {
                "hash": commit.hash,
                "short": commit.short(),
                "message": commit.message,
            }
        raise ValueError(f"unknown tool: {name}")

    return dispatch


def anthropic_tools(mt: MemTrail) -> tuple[list[ToolSchema], Dispatcher]:
    """Return (tools, dispatch) shaped for Anthropic's `messages.create(tools=...)`."""
    out: list[ToolSchema] = []
    for t in _tool_definitions():
        out.append(
            {
                "name": t["name"],
                "description": t["description"],
                "input_schema": t["parameters"],
            }
        )
    return out, _make_dispatcher(mt)


def openai_tools(mt: MemTrail) -> tuple[list[ToolSchema], Dispatcher]:
    """Return (tools, dispatch) shaped for OpenAI's `chat.completions(tools=...)`."""
    out: list[ToolSchema] = []
    for t in _tool_definitions():
        out.append(
            {
                "type": "function",
                "function": {
                    "name": t["name"],
                    "description": t["description"],
                    "parameters": t["parameters"],
                },
            }
        )
    return out, _make_dispatcher(mt)
