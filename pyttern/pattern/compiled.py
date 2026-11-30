from __future__ import annotations

import os
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

from antlr4.ParserRuleContext import ParserRuleContext
from antlr4.tree.Tree import Tree

from pyttern.language_processors.base_processor_interface import BaseProcessor
from pyttern.pattern.result import MatchResult
from pyttern.pytternfsm.python.match_set import Match, MatchSet
from pyttern.simulator.Matcher import Matcher
from pyttern.subpattern.catalog import SubPatternCatalog

try:
    from pyttern._rust import RustCompiledPattern
except ImportError:
    RustCompiledPattern = None  # type: ignore[assignment,misc]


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

    def _resolve_target(self, target: Any) -> Any:
        """
        Normalizes target code into a pre-parsed syntax tree using the pattern's processor.
        If no processor is available, returns target as-is.
        """
        if isinstance(target, (ParserRuleContext, Tree)):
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
    _pda: Any
    _processor: BaseProcessor
    catalog: Optional[SubPatternCatalog]
    _rust_pattern: Optional[Any]
    _pattern_code: Optional[str]

    def __init__(
        self,
        name: str,
        pda: Any,
        processor: BaseProcessor,
        catalog: Optional[SubPatternCatalog] = None,
        *,
        _rust_pattern: Optional[Any] = None,
        _pattern_code: Optional[str] = None,
    ) -> None:
        object.__setattr__(self, "name", name)
        object.__setattr__(self, "_pda", pda)
        object.__setattr__(self, "_processor", processor)
        object.__setattr__(self, "catalog", catalog)
        object.__setattr__(self, "_rust_pattern", _rust_pattern)
        object.__setattr__(self, "_pattern_code", _pattern_code)

    @property
    def pda(self) -> Any:
        """Compiled Pushdown Automaton (compiled lazily via ANTLR if created on Rust fast path)."""
        if self._pda is None and self._pattern_code is not None:
            tree = self._processor.generate_tree_from_code(self._pattern_code)
            compiled_pda = self._processor.create_pda(tree, catalog=self.catalog)
            object.__setattr__(self, "_pda", compiled_pda)
        return self._pda

    @property
    def uses_rust(self) -> bool:
        """Whether this leaf pattern executes via the Rust/PyO3 backend."""
        return self._rust_pattern is not None

    @property
    def processor(self) -> BaseProcessor:
        """The language processor injected into this leaf pattern."""
        return self._processor

    @staticmethod
    def _read_target_code(target: Any) -> str:
        if isinstance(target, Path):
            return target.read_text(encoding="utf-8")
        if isinstance(target, str):
            if "\n" not in target and os.path.isfile(target):
                return Path(target).read_text(encoding="utf-8")
            return target
        raise TypeError(
            f"Target must be a CST node, file path, or code string, got {type(target).__name__}"
        )

    def matches(self, target: Any, stop_at_first: Optional[bool] = None) -> MatchResult:
        """
        Executes matching of this leaf pattern against target code.
        """
        stop = False if stop_at_first is None else bool(stop_at_first)

        if self._rust_pattern is not None and not isinstance(target, (ParserRuleContext, Tree)):
            code = self._read_target_code(target)
            rust_res = self._rust_pattern.match_code(code, stop_at_first=stop)
            match_set = MatchSet()
            for m in rust_res.matches:
                match_set.record(Match(m.n_step, dict(m.bindings), []))
            return MatchResult(
                matched=rust_res.matched,
                name=self.name,
                matches=match_set,
                children=(),
            )

        code_tree = self._resolve_target(target)
        match_set = Matcher.match(
            self.pda,
            code_tree,
            stop_at_first=stop,
            catalog=self.catalog,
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
