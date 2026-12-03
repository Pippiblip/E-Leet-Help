from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from pathlib import Path
from typing import Any, Callable

from flask import current_app


ROOT = Path(__file__).parent
REFS = ROOT / "refs"
PATTERN_TAGS = {
    "hash-map",
    "two-pointers",
    "sliding-window",
    "binary-search",
    "prefix-sum",
    "sorting",
    "monotonic-stack",
    "stack",
    "queue",
    "heap",
    "graph-traversal",
    "dynamic-programming",
    "backtracking",
    "greedy",
    "union-find",
    "tree-traversal",
    "trie",
    "bit-manipulation",
    "math",
    "simulation",
    "other",
}
_TIME_ORDER = {
    "O(1)": 0,
    "O(log n)": 1,
    "O(n)": 2,
    "O(n log n)": 3,
    "O(n^2)": 4,
    "O(n^3)": 5,
    "O(2^n)": 6,
    "O(n!)": 7,
    "other": 8,
}
_TIERS = {"optimal": 10, "tradeoff": 8, "slower": 5, "brute": 3}


def valid_slug(slug: str) -> bool:
    return re.fullmatch(r"[a-z0-9-]{1,100}", slug) is not None


def ladder_hash(ladder: dict[str, Any]) -> str:
    data = json.dumps(ladder, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def get_ladder(
    slug: str,
    generate: Callable[[dict[str, Any]], dict[str, Any]],
    *,
    statement: str | None = None,
    share_statement_ladder: bool = False,
) -> tuple[dict[str, Any], str]:
    if not valid_slug(slug):
        raise ValueError("Problem slug must match ^[a-z0-9-]{1,100}$.")
    if statement is not None and not share_statement_ladder:
        raise ValueError("A problem statement requires explicit sharing consent.")

    override_path = REFS / "overrides" / f"{slug}.json"
    cached_path = REFS / f"{slug}.json"
    ladder = None
    if statement is None:
        ladder = _read_ladder(override_path)
        if ladder is None:
            ladder = _read_ladder(cached_path)
    if ladder is not None and ladder["slug"] != slug:
        current_app.logger.warning("Ignoring ladder cache with mismatched slug requested=%s", slug)
        ladder = None
    if ladder is None:
        ladder = generate({
            "slug": slug,
            **({"statement": statement} if statement is not None else {}),
        })
        ladder = validate_ladder(ladder)
        if statement is None:
            _write_cache(cached_path, ladder)
    return ladder, ladder_hash(ladder)


def validate_ladder(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict) or set(value) != {"slug", "confidence", "rungs"}:
        raise ValueError("Ladder must contain slug, confidence, and rungs only.")
    slug = value["slug"]
    if not isinstance(slug, str) or not valid_slug(slug):
        raise ValueError("Ladder slug is invalid.")
    if value["confidence"] not in {"high", "low"}:
        raise ValueError("Ladder confidence must be high or low.")
    rungs = value["rungs"]
    if not isinstance(rungs, list) or not 2 <= len(rungs) <= 5:
        raise ValueError("Ladder must contain 2 to 5 rungs.")
    clean = []
    seen = set()
    for rung in rungs:
        if not isinstance(rung, dict) or set(rung) != {"id", "name", "pattern", "time", "space", "tier"}:
            raise ValueError("Each rung must contain id, name, pattern, time, space, and tier only.")
        if not isinstance(rung["id"], str) or not re.fullmatch(r"[a-z0-9-]{1,40}", rung["id"]):
            raise ValueError("Rung id is invalid.")
        if rung["id"] in seen:
            raise ValueError("Rung ids must be unique.")
        seen.add(rung["id"])
        if not isinstance(rung["name"], str) or not 1 <= len(rung["name"]) <= 80:
            raise ValueError("Rung name must contain 1 to 80 characters.")
        if rung["pattern"] not in PATTERN_TAGS:
            raise ValueError("Rung pattern is not a recognized fixed tag.")
        if rung["time"] not in _TIME_ORDER or rung["space"] not in _TIME_ORDER:
            raise ValueError("Rung complexity is unsupported.")
        if rung["tier"] not in _TIERS:
            raise ValueError("Rung tier is unsupported.")
        clean.append(dict(rung))
    for faster in clean:
        for slower in clean:
            if (
                _TIME_ORDER[faster["time"]] < _TIME_ORDER[slower["time"]]
                and _TIERS[faster["tier"]] < _TIERS[slower["tier"]]
            ):
                raise ValueError("A slower rung cannot outrank a faster rung.")
    return {"slug": slug, "confidence": value["confidence"], "rungs": clean}


def _read_ladder(path: Path) -> dict[str, Any] | None:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, json.JSONDecodeError) as exc:
        current_app.logger.warning("Ignoring invalid ladder cache path=%s error=%s", path.name, type(exc).__name__)
        return None
    try:
        return validate_ladder(value)
    except ValueError as exc:
        current_app.logger.warning("Ignoring invalid ladder cache path=%s error=%s", path.name, str(exc))
        return None


def _write_cache(path: Path, ladder: dict[str, Any]) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        descriptor, temporary = tempfile.mkstemp(prefix=f".{path.stem}.", suffix=".tmp", dir=path.parent)
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
                json.dump(ladder, stream, sort_keys=True, separators=(",", ":"))
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
    except OSError as exc:
        current_app.logger.warning("Could not cache ladder slug=%s error=%s", ladder["slug"], type(exc).__name__)
