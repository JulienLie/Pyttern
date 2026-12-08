"""Data models representing match results and collections of pattern matches."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from ...simulator.configuration import Environment
    from ...simulator.pda.transition import Transition
    from ...treesitter.tree_arena import NodeId


@dataclass(slots=True)
class Match:
    """Represents an individual pattern match trace in the target `TreeArena`."""

    n_step: int
    bindings: dict[str, Any] | Environment
    matches: list[tuple[Transition | int, NodeId | Any]]


class MatchSet:
    """Collection container for accumulating multiple match candidates."""

    def __init__(self) -> None:
        self.matches: list[Match] = []

    def record(self, match: Match) -> None:
        self.matches.append(match)

    def count(self) -> int:
        return len(self.matches)

    def __str__(self) -> str:
        return f"MatchSet with {self.count()} matches: {self.matches}"

    def __repr__(self) -> str:
        return self.__str__()


__all__ = ["Match", "MatchSet"]
