"""Explicit catalog and cache for parsed and compiled subpattern definitions."""

from __future__ import annotations

from collections.abc import ItemsView, Iterator, KeysView, ValuesView
from pathlib import Path
from typing import TYPE_CHECKING, Any

from loguru import logger

from ..simulator.pda.transition import CallTransition
from .SubPattern import SubPattern, SubPatternCallContext, SubPatternKind

if TYPE_CHECKING:
    from ..language_processors.base_processor_interface import BaseProcessor
    from ..language_processors.languages import Languages
    from ..simulator.pda.PDA import PDA


def _is_debug_enabled() -> bool:
    """Return True if any loguru handler is active at DEBUG level or below."""
    core = getattr(logger, "_core", None)
    handlers = getattr(core, "handlers", None)
    return any(h._levelno <= 10 for h in handlers.values()) if handlers else False


def _is_trace_enabled() -> bool:
    """Return True if any loguru handler is active at TRACE level or below."""
    core = getattr(logger, "_core", None)
    handlers = getattr(core, "handlers", None)
    return any(h._levelno <= 5 for h in handlers.values()) if handlers else False


class SubPatternCatalog:
    """An explicit catalog and import table for subpattern definitions."""

    def __init__(self) -> None:
        self._subpatterns: dict[str, SubPattern] = {}
        self._compiled_cache: dict[tuple[str, str | int | None], dict[str, PDA]] = {}
        self._calls_not_cache: dict[int, bool] = {}

    def _invalidate_compiled(self, name: str) -> None:
        """Evict cached compilations for ``name`` and reset catalog-scoped ``calls_not`` cache."""
        removed = 0
        for key in [k for k in self._compiled_cache if k[0] == name]:
            del self._compiled_cache[key]
            removed += 1
        self._calls_not_cache.clear()
        if _is_debug_enabled():
            logger.debug(
                f"Invalidated {removed} cached compilation(s) for subpattern '{name}' and cleared calls_not cache."
            )

    def register(self, subpattern: SubPattern, override: bool = True) -> None:
        """Register a subpattern definition in the catalog.

        Args:
            subpattern: Parsed subpattern definition to store.
            override: If ``True``, replaces any existing definition with the same name
                and invalidates its cached compilations.

        Raises:
            ValueError: If ``override`` is ``False`` and a subpattern with the same name exists.
        """
        already_registered = subpattern.name in self._subpatterns
        if not override and already_registered:
            logger.error(
                f"Subpattern '{subpattern.name}' is already registered in this catalog."
            )
            raise ValueError(
                f"Subpattern '{subpattern.name}' is already registered in this catalog."
            )
        if already_registered:
            self._invalidate_compiled(subpattern.name)
        self._subpatterns[subpattern.name] = subpattern
        if _is_trace_enabled():
            logger.trace(f"Registered subpattern '{subpattern.name}' in catalog.")

    def remove(self, name: str) -> bool:
        """Remove a subpattern and its cached compilations from the catalog.

        Args:
            name: Name of the subpattern to remove.

        Returns:
            ``True`` if the subpattern existed and was removed, ``False`` otherwise.
        """
        if name not in self._subpatterns:
            return False
        del self._subpatterns[name]
        self._invalidate_compiled(name)
        return True

    def get(
        self, name: str, default: SubPattern | None = None
    ) -> SubPattern | None:
        """Return the registered subpattern for ``name``, or ``default`` if absent."""
        return self._subpatterns.get(name, default)

    def __getitem__(self, name: str) -> SubPattern:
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
        """Return a view of registered subpattern names."""
        return self._subpatterns.keys()

    def names(self) -> KeysView[str]:
        """Return a view of registered subpattern names."""
        return self.keys()

    def values(self) -> ValuesView[SubPattern]:
        """Return a view of registered ``SubPattern`` definitions."""
        return self._subpatterns.values()

    def items(self) -> ItemsView[str, SubPattern]:
        """Return a view of ``(name, SubPattern)`` pairs."""
        return self._subpatterns.items()

    def clear(self) -> None:
        """Remove all registered subpatterns and clear all compilation caches."""
        self._subpatterns.clear()
        self._compiled_cache.clear()
        self._calls_not_cache.clear()

    @staticmethod
    def _extract_context_key(context: Any) -> str | None:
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
    ) -> dict[str, PDA] | None:
        """Look up a previously compiled subpattern transformation map.

        Args:
            name: Subpattern name.
            context: Call-site context or AST node kind string.
            call_id: Optional unique call-site identifier for body-scoped calls.

        Returns:
            Compiled transformation ``PDA`` mapping, or ``None`` on cache miss.
        """
        if call_id is not None and (name, call_id) in self._compiled_cache:
            return self._compiled_cache[(name, call_id)]
        ctx_key = self._extract_context_key(context)
        return self._compiled_cache.get((name, ctx_key))

    def find_any_compiled(self, name: str) -> dict[str, PDA] | None:
        """Return any cached compiled transformation map for ``name``, if present."""
        for (cached_name, _), compiled in self._compiled_cache.items():
            if cached_name == name:
                return compiled
        return None

    def get_or_compile(
        self, name: str, context: Any, processor: BaseProcessor
    ) -> dict[str, PDA]:
        """Return cached compiled PDAs for ``name`` and ``context``, compiling via ``processor`` on miss.

        Args:
            name: Registered subpattern name.
            context: Call-site ``SubPatternCallContext`` or context key.
            processor: Language processor responsible for compiling the subpattern.

        Returns:
            Mapping of transformation names to compiled ``PDA`` instances.
        """
        call_id = context.call_id if isinstance(context, SubPatternCallContext) else None
        cache_key: tuple[str, str | int | None] = (
            (name, call_id) if call_id is not None else (name, self._extract_context_key(context))
        )

        if cache_key in self._compiled_cache:
            if _is_trace_enabled():
                logger.trace(f"Reusing cached compiled subpattern '{name}' for key {cache_key}")
            return self._compiled_cache[cache_key]

        subpattern = self[name]
        compiled: dict[str, PDA] = processor.compile_subpattern(subpattern, context, catalog=self)
        self._compiled_cache[cache_key] = compiled
        if _is_debug_enabled():
            logger.debug(f"Compiled and cached subpattern '{name}' for key {cache_key}")
        return compiled

    def resolve_compiled(
        self,
        name: str,
        context: SubPatternCallContext,
        *,
        node_kind: str | None = None,
        processor: BaseProcessor | None = None,
        language: str | None = None,
    ) -> dict[str, PDA]:
        """Resolve compiled transformation PDAs for a runtime subpattern call.

        Checks exact ``context``/``call_id``, then ``node_kind``, then any cached
        compilation for ``name``. On a cache miss, compiles on the fly using
        ``processor`` (or the registered processor for ``language``).

        Args:
            name: Registered subpattern name.
            context: Runtime call-site context.
            node_kind: Optional target CST node kind for secondary cache lookup.
            processor: Optional active ``BaseProcessor`` to compile on miss.
            language: Optional language name used to look up a processor when
                ``processor`` is ``None``.

        Returns:
            Mapping of transformation names to compiled ``PDA`` instances.

        Raises:
            LookupError: If the subpattern is not cached and neither ``processor``
                nor ``language`` was supplied to compile it on the fly.
        """
        compiled = self.get_compiled(name, context.ast_ctx_kind, call_id=context.call_id)
        if compiled is None and node_kind is not None:
            compiled = self.get_compiled(name, node_kind, call_id=context.call_id)
        if compiled is None:
            compiled = self.find_any_compiled(name)
        if compiled is not None:
            if _is_trace_enabled():
                logger.trace(f"Resolved cached subpattern '{name}' (call_id={context.call_id})")
            return compiled

        active_processor = processor
        if active_processor is None:
            if not language:
                raise LookupError(
                    f"Compiled subpattern '{name}' not found in catalog and no processor or "
                    "language was provided for on-the-fly compilation."
                )
            from ..language_processors.registry import get_processor

            active_processor = get_processor(language)

        if _is_debug_enabled():
            logger.debug(
                f"Compiling subpattern '{name}' on the fly via {type(active_processor).__name__}"
            )
        return self.get_or_compile(name, context, active_processor)

    def calls_not(self, tau: PDA) -> bool:
        """Return True if ``tau`` directly invokes any ``NOT`` subpattern in this catalog.

        Results are cached per catalog instance rather than on ``tau`` so reusable
        ``PDA`` instances remain catalog-independent.

        Args:
            tau: Compiled transformation ``PDA`` to inspect.

        Returns:
            ``True`` if ``tau`` contains a ``CallTransition`` targeting a ``NOT`` subpattern.
        """
        tau_key = id(tau)
        cached = self._calls_not_cache.get(tau_key)
        if cached is not None:
            return cached

        result = False
        for transitions in tau.transitions.values():
            for tr in transitions:
                if isinstance(tr.A, CallTransition):
                    called = self.get(tr.A.subpattern_name)
                    if called is not None and called.kind == SubPatternKind.NOT:
                        result = True
                        break
            if result:
                break

        self._calls_not_cache[tau_key] = result
        if _is_trace_enabled():
            logger.trace(f"Computed calls_not={result} for PDA {tau_key}")
        return result

    def clear_cache(self) -> None:
        """Clear all compiled transformation and ``calls_not`` caches."""
        self._compiled_cache.clear()
        self._calls_not_cache.clear()

    def load_string(
        self,
        code: str,
        language: str | Languages | None = None,
        override: bool = True,
    ) -> list[SubPattern]:
        """Parse and register subpattern definitions from a `.myt` source string."""
        from ..language_processors.languages import Languages
        from .subpattern_parser import parse_subpattern_from_string

        lang: str | Languages = language if language is not None else Languages.PYTHON
        return parse_subpattern_from_string(
            code, language=lang, override=override, catalog=self
        )

    def load_file(
        self,
        file: str | Path,
        language: str | Languages | None = None,
        override: bool = True,
    ) -> list[SubPattern]:
        """Parse and register subpattern definitions from a `.myt` file."""
        from ..language_processors.languages import Languages
        from .subpattern_parser import parse_subpattern_from_file

        lang: str | Languages = language if language is not None else Languages.PYTHON
        return parse_subpattern_from_file(
            file, language=lang, override=override, catalog=self
        )


__all__ = ["SubPatternCatalog"]
