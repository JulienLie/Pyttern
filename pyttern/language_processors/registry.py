"""Central language specification registry and plugin discovery for Pyttern."""

from __future__ import annotations

from dataclasses import dataclass
from importlib import metadata
from typing import TYPE_CHECKING, Any, Callable

import tree_sitter
from loguru import logger

from ..treesitter.syntax_config import TreeSyntaxConfig
from .languages import Languages

if TYPE_CHECKING:
    from .base_processor_interface import BaseProcessor


ENTRY_POINT_GROUP = "pyttern.languages"


def _is_debug_enabled() -> bool:
    """Return True if any loguru handler is active at DEBUG level or below."""
    core = getattr(logger, "_core", None)
    handlers = getattr(core, "handlers", None)
    return any(h._levelno <= 10 for h in handlers.values()) if handlers else False


@dataclass(frozen=True)
class LanguageSpec:
    """Immutable descriptor defining a language's parser, syntax rules, and processor.

    Attributes:
        name: Canonical lowercase language identifier (e.g., ``"python"``).
        extensions: File extensions without leading dots (e.g., ``("py", "pyt")``).
        grammar_name: Human-readable Tree-sitter grammar label for diagnostics/errors.
        grammar_loader: Zero-argument callable returning a ``tree_sitter.Language``.
            Invoked lazily on first parse and cached by the registry.
        syntax: Declarative ``TreeSyntaxConfig`` for CST flattening and statement detection.
        processor_factory: Factory callable returning a configured ``BaseProcessor``.
        aliases: Optional alternative names accepted when resolving this language.
        entry_rule: Optional Tree-sitter entry rule name used by editor diagnostics.
        supports_subpatterns: Whether subpattern definitions (``.myt``) are supported.
    """

    name: str
    extensions: tuple[str, ...]
    grammar_name: str
    grammar_loader: Callable[[], tree_sitter.Language]
    syntax: TreeSyntaxConfig
    processor_factory: Callable[..., BaseProcessor]
    aliases: tuple[str, ...] = ()
    entry_rule: str | None = None
    supports_subpatterns: bool = False


def _load_python_grammar() -> tree_sitter.Language:
    import tree_sitter_pyttern

    return tree_sitter.Language(tree_sitter_pyttern.language())


def _load_java_grammar() -> tree_sitter.Language:
    import tree_sitter_jattern

    return tree_sitter.Language(tree_sitter_jattern.language())


def _create_python_processor(**options: Any) -> BaseProcessor:
    from .python_processor import PythonProcessor

    return PythonProcessor(**options)


def _create_java_processor(**options: Any) -> BaseProcessor:
    from .java_processor import JavaProcessor

    return JavaProcessor(**options)


def _register_builtin_languages(registry: LanguageRegistry) -> None:
    """Register Pyttern's built-in Python and Java language specifications."""
    registry.register(
        LanguageSpec(
            name=Languages.PYTHON.value,
            extensions=("py", "pyt"),
            grammar_name="tree-sitter-pyttern",
            grammar_loader=_load_python_grammar,
            syntax=TreeSyntaxConfig(
                stmt_parent_kinds=frozenset({"module", "block"}),
            ),
            processor_factory=_create_python_processor,
            entry_rule="file_input",
            supports_subpatterns=True,
        ),
        overwrite=True,
    )
    registry.register(
        LanguageSpec(
            name=Languages.JAVA.value,
            extensions=("java", "jav", "jat"),
            grammar_name="tree-sitter-jattern",
            grammar_loader=_load_java_grammar,
            syntax=TreeSyntaxConfig(
                kept_delimiters=frozenset({("block", ";")}),
                stmt_parent_kinds=frozenset(
                    {
                        "program",
                        "block",
                        "constructor_body",
                        "class_body",
                        "interface_body",
                        "enum_body",
                        "switch_block_statement_group",
                    }
                ),
                non_stmt_kinds=frozenset({"switch_label", "package_declaration"}),
            ),
            processor_factory=_create_java_processor,
            entry_rule="program",
            supports_subpatterns=False,
        ),
        overwrite=True,
    )


class LanguageRegistry:
    """Registry storing ``LanguageSpec`` descriptors and lazily cached Tree-sitter parsers."""

    def __init__(self, *, load_builtins: bool = True, load_entry_points: bool = True) -> None:
        self._specs: dict[str, LanguageSpec] = {}
        self._aliases: dict[str, str] = {}
        self._parsers: dict[str, tree_sitter.Parser] = {}
        self._load_builtins: bool = load_builtins
        self._load_entry_points: bool = load_entry_points
        self._builtins_loaded: bool = False
        self._entry_points_loaded: bool = False

    def _ensure_loaded(self) -> None:
        if self._load_builtins and not self._builtins_loaded:
            self._builtins_loaded = True
            _register_builtin_languages(self)
        if self._load_entry_points and not self._entry_points_loaded:
            self._entry_points_loaded = True
            self._discover_entry_points()

    def _discover_entry_points(self) -> None:
        """Discover external language plugins registered under ``pyttern.languages``."""
        try:
            eps = metadata.entry_points(group=ENTRY_POINT_GROUP)
        except Exception as exc:
            logger.warning(f"Failed to query entry points for '{ENTRY_POINT_GROUP}': {exc}")
            return

        for ep in eps:
            try:
                loaded = ep.load()
                spec = loaded() if callable(loaded) and not isinstance(loaded, LanguageSpec) else loaded
                if not isinstance(spec, LanguageSpec):
                    logger.warning(
                        f"Ignoring entry point '{ep.name}' in '{ENTRY_POINT_GROUP}': "
                        f"expected LanguageSpec, got {type(spec).__name__}"
                    )
                    continue
                if spec.name.strip().lower() in self._specs:
                    if _is_debug_enabled():
                        logger.debug(
                            f"Skipping entry point '{ep.name}' for already-registered language '{spec.name}'"
                        )
                    continue
                self.register(spec, overwrite=False)
            except Exception as exc:
                logger.warning(f"Failed to load language plugin entry point '{ep.name}': {exc}")

    def register(self, spec: LanguageSpec, *, overwrite: bool = False) -> None:
        """Register a ``LanguageSpec`` by canonical name and optional aliases.

        Args:
            spec: Language specification to register.
            overwrite: When ``True``, replaces an existing registration with the same name.

        Raises:
            ValueError: If ``spec.name`` is empty or already registered and ``overwrite`` is ``False``.
        """
        self._ensure_loaded()
        key = spec.name.strip().lower()
        if not key:
            raise ValueError("LanguageSpec.name must not be empty.")
        if key in self._specs and not overwrite:
            raise ValueError(f"Language '{key}' is already registered.")

        if key in self._specs:
            self._remove_aliases_for(key)
        self._parsers.pop(key, None)

        self._specs[key] = spec
        self._aliases[key] = key
        for alias in spec.aliases:
            alias_key = alias.strip().lower()
            if not alias_key:
                continue
            existing = self._aliases.get(alias_key)
            if existing is not None and existing != key and not overwrite:
                raise ValueError(
                    f"Alias '{alias_key}' is already registered for language '{existing}'."
                )
            self._aliases[alias_key] = key

        if _is_debug_enabled():
            logger.debug(f"Registered language '{key}' (extensions={spec.extensions})")

    def _remove_aliases_for(self, canonical_name: str) -> None:
        stale = [alias for alias, target in self._aliases.items() if target == canonical_name]
        for alias in stale:
            del self._aliases[alias]

    def unregister(self, name: str) -> None:
        """Remove a registered language, its aliases, and any cached parser."""
        key = name.strip().lower()
        self._specs.pop(key, None)
        self._parsers.pop(key, None)
        self._remove_aliases_for(key)

    def resolve_name(self, lang: str | Languages) -> str:
        """Resolve a language name, alias, or ``Languages`` enum to its canonical key."""
        self._ensure_loaded()
        raw = lang.value if isinstance(lang, Languages) else str(lang)
        key = raw.strip().lower()
        canonical = self._aliases.get(key)
        if canonical is None or canonical not in self._specs:
            raise ValueError(f"Unsupported language: {lang}")
        return canonical

    def get_spec(self, lang: str | Languages) -> LanguageSpec:
        """Return the ``LanguageSpec`` for ``lang``."""
        canonical = self.resolve_name(lang)
        return self._specs[canonical]

    def get_ts_parser(self, lang: str | Languages) -> tree_sitter.Parser:
        """Return a cached ``tree_sitter.Parser`` for ``lang``, loading its grammar lazily."""
        spec = self.get_spec(lang)
        key = spec.name.strip().lower()
        parser = self._parsers.get(key)
        if parser is None:
            if _is_debug_enabled():
                logger.debug(f"Lazily loading Tree-sitter grammar '{spec.grammar_name}' for '{key}'")
            ts_lang = spec.grammar_loader()
            parser = tree_sitter.Parser(ts_lang)
            self._parsers[key] = parser
        return parser

    def get_processor(self, lang: str | Languages, **options: Any) -> BaseProcessor:
        """Instantiate a ``BaseProcessor`` for ``lang`` with optional keyword arguments."""
        spec = self.get_spec(lang)
        return spec.processor_factory(**options)

    def list_languages(self) -> list[str]:
        """Return all registered canonical language identifiers."""
        self._ensure_loaded()
        return list(self._specs.keys())

    def find_by_extension(self, extension: str) -> LanguageSpec | None:
        """Find the first registered ``LanguageSpec`` matching ``extension``."""
        self._ensure_loaded()
        clean_ext = extension.lstrip(".").strip().lower()
        if not clean_ext:
            return None
        for spec in self._specs.values():
            if any(ext.lstrip(".").lower() == clean_ext for ext in spec.extensions):
                return spec
        return None


_DEFAULT_REGISTRY = LanguageRegistry()


def get_registry() -> LanguageRegistry:
    """Return the global default ``LanguageRegistry``."""
    return _DEFAULT_REGISTRY


def register_language(spec: LanguageSpec, *, overwrite: bool = False) -> None:
    """Register a language specification in the global registry."""
    _DEFAULT_REGISTRY.register(spec, overwrite=overwrite)


def unregister_language(name: str) -> None:
    """Unregister a language from the global registry."""
    _DEFAULT_REGISTRY.unregister(name)


def resolve_language(lang: str | Languages) -> str:
    """Resolve a language name, alias, or ``Languages`` enum using the global registry."""
    return _DEFAULT_REGISTRY.resolve_name(lang)


def get_language_spec(lang: str | Languages) -> LanguageSpec:
    """Return the ``LanguageSpec`` for ``lang`` from the global registry."""
    return _DEFAULT_REGISTRY.get_spec(lang)


def get_ts_parser(lang: str | Languages) -> tree_sitter.Parser:
    """Return the lazily cached ``tree_sitter.Parser`` for ``lang``."""
    return _DEFAULT_REGISTRY.get_ts_parser(lang)


def get_processor(lang: str | Languages, **options: Any) -> BaseProcessor:
    """Return a ``BaseProcessor`` instance for ``lang`` from the global registry."""
    return _DEFAULT_REGISTRY.get_processor(lang, **options)


def list_languages() -> list[str]:
    """Return all registered language identifiers in the global registry."""
    return _DEFAULT_REGISTRY.list_languages()


def find_language_by_extension(extension: str) -> LanguageSpec | None:
    """Find a registered ``LanguageSpec`` by file extension in the global registry."""
    return _DEFAULT_REGISTRY.find_by_extension(extension)


__all__ = [
    "ENTRY_POINT_GROUP",
    "LanguageRegistry",
    "LanguageSpec",
    "find_language_by_extension",
    "get_language_spec",
    "get_processor",
    "get_registry",
    "get_ts_parser",
    "list_languages",
    "register_language",
    "resolve_language",
    "unregister_language",
]
