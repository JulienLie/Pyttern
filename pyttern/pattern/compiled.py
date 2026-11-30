"""Compiled leaf pattern wrapper backed by Rust `RustCompiledPattern`."""
from __future__ import annotations

import json
import os
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from pyttern._rust import RustCompiledPattern
from pyttern.language_processors.languages import Languages
from pyttern.pattern.result import MatchResult, _convert_rust_result
from pyttern.subpattern.catalog import SubPatternCatalog


@dataclass(frozen=True)
class CompiledPattern(ABC):
    """Abstract base class representing an immutable compiled structural pattern."""

    name: str
    language: Languages = field(default=Languages.PYTHON, kw_only=True)

    @abstractmethod
    def matches(self, target: Any, stop_at_first: Optional[bool] = None) -> MatchResult:
        """Execute structural matching against target code or file path."""
        ...


@dataclass(frozen=True, init=False)
class LeafPattern(CompiledPattern):
    """Elementary compiled pattern backed by a Rust Pushdown Automaton."""

    _rust_pattern: RustCompiledPattern
    catalog: Optional[SubPatternCatalog]

    def __init__(
        self,
        name: str,
        rust_pattern: RustCompiledPattern,
        language: Languages = Languages.PYTHON,
        catalog: Optional[SubPatternCatalog] = None,
    ) -> None:
        object.__setattr__(self, "name", name)
        object.__setattr__(self, "language", language)
        object.__setattr__(self, "_rust_pattern", rust_pattern)
        object.__setattr__(self, "catalog", catalog)

    @property
    def pda(self) -> dict[str, Any]:
        """Swagger-compatible PDA JSON dict mapping (`'__main__'` and subpatterns)."""
        parsed = json.loads(self._rust_pattern.to_swagger_pda_json())
        return dict(parsed.get("__main__", parsed))

    def to_pda_json(self) -> str:
        return self._rust_pattern.to_pda_json()

    @staticmethod
    def _read_target(target: Any) -> str:
        if isinstance(target, Path):
            return target.read_text(encoding="utf-8")
        if isinstance(target, str):
            if "\n" not in target and os.path.isfile(target):
                return Path(target).read_text(encoding="utf-8")
            return target
        raise TypeError(
            f"Target must be a file path or code string, got {type(target).__name__}"
        )

    def matches(self, target: Any, stop_at_first: Optional[bool] = None) -> MatchResult:
        code_str = self._read_target(target)
        stop = False if stop_at_first is None else bool(stop_at_first)
        rust_res = self._rust_pattern.match_code(code_str, stop_at_first=stop)
        return _convert_rust_result(rust_res)

    def match_batch(
        self,
        codes: list[str],
        stop_at_first: Optional[bool] = None,
        parallel: bool = True,
    ) -> list[MatchResult]:
        stop = False if stop_at_first is None else bool(stop_at_first)
        return [
            _convert_rust_result(r)
            for r in self._rust_pattern.match_batch(codes, stop_at_first=stop, parallel=parallel)
        ]

    def __repr__(self) -> str:
        return f"LeafPattern(name={self.name!r}, language={self.language.value!r})"
