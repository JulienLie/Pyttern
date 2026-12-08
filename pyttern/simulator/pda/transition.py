"""Data structures representing PDA transitions and their matching conditions."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any

from .PDA_alphabets import NavigationAlphabet, StackAlphabet


class TransitionCondition(ABC):
    """Abstract base class for conditions evaluated during a PDA transition."""

    @abstractmethod
    def to_json(self) -> dict[str, Any]:
        """Serialize the transition condition to a JSON-compatible dictionary."""
        ...


@dataclass(slots=True)
class NodeTransition(TransitionCondition):
    """Condition that matches a CST node kind (and optional literal text) with child-count bounds.

    Attributes:
        name: CST node kind or literal token text (`""` matches any node).
        down: Minimum child count.
        up: Maximum child count (`float('inf')` for unbounded).
        text: Optional literal text constraint for named leaf tokens.
    """

    name: str
    down: int | float = 1
    up: int | float = 1
    text: str | None = None

    @classmethod
    def any(cls) -> NodeTransition:
        return cls("", 0, float("inf"), None)

    @classmethod
    def exact(cls, name: str, count: int) -> NodeTransition:
        return cls(name, count, count, None)

    @classmethod
    def with_text(cls, name: str, text: str, count: int) -> NodeTransition:
        return cls(name, count, count, text)

    def to_json(self) -> dict[str, Any]:
        res: dict[str, Any] = {
            "type": "NodeTransition",
            "name": self.name,
            "down": self.down,
            "up": self.up,
        }
        if self.text is not None:
            res["text"] = self.text
        return res


@dataclass(slots=True)
class NamedTransition(TransitionCondition):
    """Condition representing a named wildcard variable match."""

    name: str

    def to_json(self) -> dict[str, Any]:
        return {
            "type": "NamedTransition",
            "name": self.name,
        }


@dataclass(slots=True)
class CallTransition(TransitionCondition):
    """Condition representing a call to an external subpattern."""

    subpattern_name: str
    args: list[str]
    context_type: Any = None
    call_id: int | None = None

    def to_json(self) -> dict[str, Any]:
        if isinstance(self.context_type, str):
            ctx_name: str | None = self.context_type
        elif isinstance(self.context_type, type):
            ctx_name = self.context_type.__name__
        elif self.context_type is not None:
            ctx_name = self.context_type.__class__.__name__
        else:
            ctx_name = None
        res: dict[str, Any] = {
            "type": "CallTransition",
            "subpattern_name": self.subpattern_name,
            "args": self.args,
            "context_type": ctx_name,
        }
        if self.call_id is not None:
            res["call_id"] = self.call_id
        return res

    def __str__(self) -> str:
        if self.call_id is not None:
            return f"{self.subpattern_name}({self.args})#{self.call_id}"
        return f"{self.subpattern_name}({self.args})"


@dataclass(frozen=True, slots=True)
class Transition:
    """Represents a transition in a Pushdown Automaton (PDA).

    A transition is a 6-tuple (q, alpha, A, t, q_prime, beta).
    """

    q: int
    alpha: str | list[StackAlphabet]
    A: TransitionCondition
    t: list[NavigationAlphabet]
    q_prime: int
    beta: str | list[StackAlphabet]


__all__ = [
    "TransitionCondition",
    "NodeTransition",
    "NamedTransition",
    "CallTransition",
    "Transition",
]
