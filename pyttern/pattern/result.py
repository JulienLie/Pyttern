"""Immutable match result containers backed by Rust (`RustMatchResult` / `RustMatch`)."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass(frozen=True)
class Match:
    """Single PDA simulation match record."""

    n_step: int
    bindings: dict[str, Any] = field(default_factory=dict)

    @property
    def binding(self) -> dict[str, Any]:
        return self.bindings


@dataclass
class MatchSet:
    """Collection of matches recorded during simulation."""

    matches: list[Match] = field(default_factory=list)

    def count(self) -> int:
        return len(self.matches)

    def __len__(self) -> int:
        return len(self.matches)

    def __bool__(self) -> bool:
        return len(self.matches) > 0


def _convert_rust_result(res: Any) -> "MatchResult":
    if getattr(res, "is_composite", False):
        children = tuple(_convert_rust_result(c) for c in res.children)
        return MatchResult(
            matched=bool(res.matched),
            name=str(res.name),
            matches=None,
            children=children,
        )
    rust_matches = [Match(n_step=int(m.n_step), bindings=dict(m.bindings)) for m in res.matches]
    return MatchResult(
        matched=bool(res.matched),
        name=str(res.name),
        matches=MatchSet(rust_matches),
        children=(),
    )


@dataclass(frozen=True)
class MatchResult:
    """Immutable result object produced by matching a pattern against code."""

    matched: bool
    name: str
    matches: Optional[MatchSet] = None
    children: tuple[MatchResult, ...] = field(default_factory=tuple)

    def __post_init__(self) -> None:
        if not isinstance(self.children, tuple):
            object.__setattr__(self, "children", tuple(self.children))

    def __bool__(self) -> bool:
        return bool(self.matched)

    @property
    def bindings(self) -> list[dict[str, Any]]:
        if self.matches is not None:
            return [m.bindings for m in self.matches.matches]
        return []

    @property
    def binding(self) -> Optional[dict[str, Any]]:
        if self.matches is not None and self.matches.matches:
            return self.matches.matches[0].bindings
        return None

    def count(self) -> int:
        if self.matches is not None:
            return self.matches.count()
        return sum(child.count() for child in self.children)

    @property
    def leaf_results(self) -> list[MatchResult]:
        if not self.children and self.matches is not None:
            return [self]
        if not self.children:
            return [self]
        leaves: list[MatchResult] = []
        for child in self.children:
            leaves.extend(child.leaf_results)
        return leaves

    def __getitem__(self, key: str) -> Any:
        if key in ("matched", "result"):
            return self.matched
        if key == "name":
            return self.name
        if key == "matches":
            return self.matches
        if key == "children":
            return self.children
        if key == "bindings":
            return self.bindings
        raise KeyError(key)

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {
            "name": self.name,
            "result": self.matched,
        }
        if self.children:
            d["children"] = [child.to_dict() for child in self.children]
        if self.matches is not None or not self.children:
            d["matches"] = self.matches
        return d
