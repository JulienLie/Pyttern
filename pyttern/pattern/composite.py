"""Composite patterns (`AndPattern`, `OrPattern`, `NotPattern`) backed by Rust."""
from __future__ import annotations

from abc import ABC
from dataclasses import dataclass
from typing import Any, Optional, Sequence, Union

from pyttern.language_processors.languages import Languages
from pyttern.pattern.compiled import CompiledPattern, LeafPattern
from pyttern.pattern.result import MatchResult


@dataclass(frozen=True, init=False)
class CompositePattern(CompiledPattern, ABC):
    """Abstract base class for immutable composite pattern combinations (AND, OR, NOT)."""

    children: tuple[CompiledPattern, ...]

    def __init__(
        self,
        children: Sequence[CompiledPattern] = (),
        name: str = "composite",
        language: Optional[Languages] = None,
    ) -> None:
        resolved_lang = language
        if resolved_lang is None:
            resolved_lang = children[0].language if children else Languages.PYTHON
        object.__setattr__(self, "name", name)
        object.__setattr__(self, "language", resolved_lang)
        object.__setattr__(self, "children", tuple(children))

    def __repr__(self) -> str:
        return f"{self.__class__.__name__}(name={self.name!r}, children={list(self.children)!r})"


@dataclass(frozen=True, init=False)
class AndPattern(CompositePattern):
    """Logical AND composite pattern: matches iff all child patterns match."""

    def __init__(
        self,
        children: Sequence[CompiledPattern] = (),
        name: str = "and",
        language: Optional[Languages] = None,
    ) -> None:
        super().__init__(children=children, name=name, language=language)

    def matches(self, target: Any, stop_at_first: Optional[bool] = None) -> MatchResult:
        code_str = LeafPattern._read_target(target)
        stop = False if stop_at_first is None else bool(stop_at_first)
        child_results: list[MatchResult] = []
        matched = True

        for child in self.children:
            res = child.matches(code_str, stop_at_first=stop_at_first)
            child_results.append(res)
            if not res.matched:
                matched = False
                if stop:
                    break

        return MatchResult(
            matched=matched,
            name=self.name,
            matches=None,
            children=tuple(child_results),
        )


@dataclass(frozen=True, init=False)
class OrPattern(CompositePattern):
    """Logical OR composite pattern: matches if any child pattern matches."""

    def __init__(
        self,
        children: Sequence[CompiledPattern] = (),
        name: str = "or",
        language: Optional[Languages] = None,
    ) -> None:
        super().__init__(children=children, name=name, language=language)

    def matches(self, target: Any, stop_at_first: Optional[bool] = None) -> MatchResult:
        code_str = LeafPattern._read_target(target)
        child_results: list[MatchResult] = []
        matched = False

        for child in self.children:
            res = child.matches(code_str, stop_at_first=stop_at_first)
            child_results.append(res)
            if res.matched:
                matched = True
                if stop_at_first is None or stop_at_first is True:
                    break

        return MatchResult(
            matched=matched,
            name=self.name,
            matches=None,
            children=tuple(child_results),
        )


@dataclass(frozen=True, init=False)
class NotPattern(CompositePattern):
    """Logical NOT composite pattern: inverts the match outcome of its child pattern(s)."""

    def __init__(
        self,
        child_or_children: Union[CompiledPattern, Sequence[CompiledPattern], None] = None,
        name: str = "not",
        language: Optional[Languages] = None,
        *,
        child: Optional[CompiledPattern] = None,
        children: Optional[Sequence[CompiledPattern]] = None,
    ) -> None:
        resolved_children: tuple[CompiledPattern, ...]
        if child is not None:
            resolved_children = (child,)
        elif children is not None:
            resolved_children = tuple(children)
        elif child_or_children is not None:
            if isinstance(child_or_children, CompiledPattern):
                resolved_children = (child_or_children,)
            else:
                resolved_children = tuple(child_or_children)
        else:
            resolved_children = ()
        super().__init__(children=resolved_children, name=name, language=language)

    @property
    def child(self) -> Optional[CompiledPattern]:
        return self.children[0] if self.children else None

    def matches(self, target: Any, stop_at_first: Optional[bool] = None) -> MatchResult:
        code_str = LeafPattern._read_target(target)
        stop = False if stop_at_first is None else bool(stop_at_first)
        child_results: list[MatchResult] = []
        any_matched = False

        for child in self.children:
            res = child.matches(code_str, stop_at_first=stop_at_first)
            child_results.append(res)
            if res.matched:
                any_matched = True
                if stop:
                    break

        return MatchResult(
            matched=not any_matched,
            name=self.name,
            matches=None,
            children=tuple(child_results),
        )
