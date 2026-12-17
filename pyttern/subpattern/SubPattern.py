"""Language-agnostic subpattern definitions and call-site contexts."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from ..treesitter.tree_arena import TreeArena


class SubPatternKind(Enum):
    """Logical aggregation operator for a subpattern's transformations."""

    AND = "AND"
    OR = "OR"
    NOT = "NOT"


@dataclass(slots=True)
class SubPatternArg:
    """Formal argument declaration in a subpattern header (`?arg` or `?arg = default`)."""

    name: str
    has_default: bool = False


@dataclass(slots=True)
class SubPatternCallContext:
    """Context passed when compiling a subpattern at a call site."""

    ast_ctx_kind: str = "stmt"
    is_statement_site: bool = True
    is_parameter_site: bool = False
    body_stmts: list[TreeArena] | None = None
    args: list[str] = field(default_factory=list)
    call_id: int | None = None


class SubPattern:
    """A parsed subpattern definition (from a `.myt` file or string)."""

    def __init__(
        self,
        name: str,
        args: list[SubPatternArg] | dict[str, Any] | None = None,
        transformations: dict[str, TreeArena] | None = None,
        code: str = "",
        body_var: str | None = None,
        kind: SubPatternKind = SubPatternKind.AND,
    ) -> None:
        """Initialize a parsed subpattern definition.

        Args:
            name: Subpattern identifier as declared in its header.
            args: Formal argument list or legacy mapping of argument names to defaults.
            transformations: Mapping of transformation names to parsed ``TreeArena``s.
            code: Original subpattern source text.
            body_var: Optional wildcard name bound to caller body statements.
            kind: Logical operator (``AND``, ``OR``, or ``NOT``).
        """
        self.name: str = name
        self.kind: SubPatternKind = kind
        if isinstance(args, dict):
            self.args: list[SubPatternArg] = [
                SubPatternArg(name=k, has_default=(v is not None)) for k, v in args.items()
            ]
        elif args is not None:
            self.args = list(args)
        else:
            self.args = []
        self.args_order: list[str] = [a.name for a in self.args]
        self.transformations: dict[str, TreeArena] = (
            dict(transformations) if transformations is not None else {}
        )
        self.code: str = code
        self.body_var: str | None = body_var

    @property
    def type(self) -> str:
        """Return the string representation of this subpattern's logical operator."""
        return self.kind.value

    def check_args_count(self, provided_args: list[str]) -> None:
        """Validate that the caller passed at least the required number of arguments.

        Args:
            provided_args: Argument names supplied at the call site.

        Raises:
            ValueError: If fewer arguments were supplied than required.
        """
        required = sum(1 for a in self.args if not a.has_default)
        if len(provided_args) < required:
            raise ValueError(
                f"Subpattern {self.name} requires at least {required} arguments, "
                f"but got {len(provided_args)}"
            )

    def __repr__(self) -> str:
        return f"SubPattern(name={self.name!r}, kind={self.kind.value!r}, args={self.args_order!r})"


__all__ = [
    "SubPattern",
    "SubPatternArg",
    "SubPatternCallContext",
    "SubPatternKind",
]
