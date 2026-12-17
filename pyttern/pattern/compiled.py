from __future__ import annotations

import os
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

from pyttern.language_processors.base_processor_interface import BaseProcessor
from pyttern.language_processors.languages import Languages
from pyttern.pattern.result import MatchResult
from pyttern.simulator.Matcher import Matcher
from pyttern.subpattern.catalog import SubPatternCatalog
from pyttern.treesitter.tree_arena import TreeArena


@dataclass(frozen=True)
class CompiledPattern(ABC):
    """
    Abstract base class representing an immutable compiled structural pattern.
    """
    name: str

    @property
    @abstractmethod
    def processor(self) -> Optional[BaseProcessor]:
        """
        The language processor associated with this compiled pattern.
        """
        pass

    @property
    def language(self) -> str:
        """The language identifier associated with this pattern (defaults to ``Languages.PYTHON``)."""
        proc = self.processor
        if proc is not None and proc.language:
            if proc.language in Languages._value2member_map_:
                return Languages(proc.language)
            return proc.language
        return Languages.PYTHON

    def _resolve_target(self, target: Any) -> Any:
        """
        Normalizes target code into a pre-parsed syntax tree using the pattern's processor.
        If no processor is available, returns target as-is.
        """
        if isinstance(target, TreeArena):
            return target

        processor = self.processor
        if processor is None:
            return target

        if isinstance(target, Path):
            return processor.generate_tree_from_file(str(target))
        elif isinstance(target, str):
            if "\n" not in target and os.path.isfile(target):
                return processor.generate_tree_from_file(target)
            else:
                return processor.generate_tree_from_code(target)
        else:
            raise TypeError(
                f"Target must be a CST node, file path, or code string, got {type(target).__name__}"
            )

    @abstractmethod
    def matches(self, target: Any, stop_at_first: Optional[bool] = None) -> MatchResult:
        """
        Executes structural matching against target code or syntax tree.

        :param target: Pre-parsed CST node, file path (str or Path), or raw code string.
        :param stop_at_first: Optional override to short-circuit upon finding the first match.
        :return: An immutable MatchResult instance.
        """
        pass


@dataclass(frozen=True, init=False)
class LeafPattern(CompiledPattern):
    """
    An elementary compiled pattern wrapping a Pushdown Automaton.
    """
    pda: Any
    _processor: BaseProcessor
    catalog: Optional[SubPatternCatalog]

    def __init__(
        self,
        name: str,
        pda: Any,
        processor: BaseProcessor,
        catalog: Optional[SubPatternCatalog] = None,
    ) -> None:
        object.__setattr__(self, "name", name)
        object.__setattr__(self, "pda", pda)
        object.__setattr__(self, "_processor", processor)
        object.__setattr__(self, "catalog", catalog)

    @property
    def processor(self) -> BaseProcessor:
        """The language processor injected into this leaf pattern."""
        return self._processor

    def matches(self, target: Any, stop_at_first: Optional[bool] = None) -> MatchResult:
        """
        Executes matching of this leaf pattern against target code.
        """
        code_tree = self._resolve_target(target)

        stop = False if stop_at_first is None else bool(stop_at_first)
        match_set = Matcher.match(
            self.pda,
            code_tree,
            stop_at_first=stop,
            catalog=self.catalog,
            processor=self._processor,
        )
        matched = match_set.count() > 0
        return MatchResult(
            matched=matched,
            name=self.name,
            matches=match_set,
            children=(),
        )

    def __repr__(self) -> str:
        return f"LeafPattern(name={self.name!r})"
