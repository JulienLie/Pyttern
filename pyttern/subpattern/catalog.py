"""Explicit catalog and cache for parsed and compiled subpattern definitions."""

from __future__ import annotations

from collections.abc import ItemsView, Iterator, KeysView, ValuesView
from pathlib import Path
from typing import TYPE_CHECKING, Any

from loguru import logger

from .SubPattern import BaseSubPattern, SubPatternCallContext

if TYPE_CHECKING:
    from ..language_processors.base_processor_interface import BaseProcessor
    from ..language_processors.languages import Languages


class SubPatternCatalog:
    """An explicit catalog and import table for subpattern definitions."""

    def __init__(self) -> None:
        self._subpatterns: dict[str, BaseSubPattern] = {}
        self._compiled_cache: dict[tuple[str, Any], dict[str, Any]] = {}

    def register(self, subpattern: BaseSubPattern, override: bool = True) -> None:
        if not override and subpattern.name in self._subpatterns:
            logger.error(
                f"Subpattern '{subpattern.name}' is already registered in this catalog."
            )
            raise ValueError(
                f"Subpattern '{subpattern.name}' is already registered in this catalog."
            )
        self._subpatterns[subpattern.name] = subpattern
        logger.trace(f"Registered subpattern '{subpattern.name}' in catalog.")

    def remove(self, name: str) -> bool:
        """Remove a subpattern and its cached compilations from the catalog."""
        if name not in self._subpatterns:
            return False
        del self._subpatterns[name]
        for key in [k for k in self._compiled_cache if k[0] == name]:
            del self._compiled_cache[key]
        return True

    def get(
        self, name: str, default: BaseSubPattern | None = None
    ) -> BaseSubPattern | None:
        return self._subpatterns.get(name, default)

    def __getitem__(self, name: str) -> BaseSubPattern:
        if name not in self._subpatterns:
            available = list(self._subpatterns.keys())
            raise KeyError(
                f"Subpattern '{name}' not found in catalog. Available subpatterns: {available}"
            )
        return self._subpatterns[name]

    def __contains__(self, name: object) -> bool:
        return name in self._subpatterns

    def __len__(self) -> int:
        return len(self._subpatterns)

    def __iter__(self) -> Iterator[str]:
        return iter(self._subpatterns)

    def keys(self) -> KeysView[str]:
        return self._subpatterns.keys()

    def names(self) -> KeysView[str]:
        return self.keys()

    def values(self) -> ValuesView[BaseSubPattern]:
        return self._subpatterns.values()

    def items(self) -> ItemsView[str, BaseSubPattern]:
        return self._subpatterns.items()

    def clear(self) -> None:
        self._subpatterns.clear()
        self._compiled_cache.clear()

    @staticmethod
    def _extract_context_key(context: Any) -> Any:
        if isinstance(context, SubPatternCallContext):
            return context.ast_ctx_kind
        if isinstance(context, str):
            return context
        if isinstance(context, type):
            return context.__name__
        if context is not None:
            return context.__class__.__name__
        return None

    def get_compiled(
        self, name: str, context: Any = None, call_id: int | None = None
    ) -> dict[str, Any] | None:
        if call_id is not None and (name, call_id) in self._compiled_cache:
            return self._compiled_cache[(name, call_id)]
        ctx_key = self._extract_context_key(context)
        return self._compiled_cache.get((name, ctx_key))

    def find_any_compiled(self, name: str) -> dict[str, Any] | None:
        for (cached_name, _), compiled in self._compiled_cache.items():
            if cached_name == name:
                return compiled
        return None

    def get_or_compile(
        self, name: str, context: Any, processor: BaseProcessor
    ) -> dict[str, Any]:
        call_id = context.call_id if isinstance(context, SubPatternCallContext) else None
        if call_id is not None:
            cache_key: tuple[str, Any] = (name, call_id)
        else:
            cache_key = (name, self._extract_context_key(context))

        if cache_key in self._compiled_cache:
            logger.trace(f"Reusing cached compiled subpattern '{name}' for key {cache_key}")
            return self._compiled_cache[cache_key]

        subpattern = self[name]
        compiled: dict[str, Any] = processor.compile_subpattern(subpattern, context, catalog=self)
        self._compiled_cache[cache_key] = compiled
        logger.trace(f"Compiled and cached subpattern '{name}' for key {cache_key}")
        return compiled

    def clear_cache(self) -> None:
        self._compiled_cache.clear()

    def load_string(
        self,
        code: str,
        language: Languages | None = None,
        override: bool = True,
    ) -> list[BaseSubPattern]:
        from ..language_processors.languages import Languages
        from .subpattern_parser import parse_subpattern_from_string

        lang = language if language is not None else Languages.PYTHON
        return parse_subpattern_from_string(
            code, language=lang, override=override, catalog=self
        )

    def load_file(
        self,
        file: str | Path,
        language: Languages | None = None,
        override: bool = True,
    ) -> list[BaseSubPattern]:
        from ..language_processors.languages import Languages
        from .subpattern_parser import parse_subpattern_from_file

        lang = language if language is not None else Languages.PYTHON
        return parse_subpattern_from_file(
            file, language=lang, override=override, catalog=self
        )


__all__ = ["SubPatternCatalog"]
