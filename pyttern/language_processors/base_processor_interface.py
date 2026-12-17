"""Base language processor interface for Pyttern."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

from loguru import logger

from ..pytternfsm.PDA import PDA
from ..treesitter.tree_arena import TreeArena

if TYPE_CHECKING:
    from ..subpattern.catalog import SubPatternCatalog
    from ..subpattern.SubPattern import SubPattern, SubPatternCallContext
    from .registry import LanguageSpec


class BaseProcessor:
    """Abstract base processor handling parsing, tree generation, and PDA compilation.

    Subclasses typically declare ``language: str = "<name>"`` matching a registered
    ``LanguageSpec``, inheriting default tree generation, extension lookup, and
    diagnostics from the registry.
    """

    language: str = ""

    @property
    def spec(self) -> LanguageSpec:
        """Return the ``LanguageSpec`` registered for ``self.language``."""
        if not self.language:
            raise NotImplementedError(
                f"{type(self).__name__} must define a non-empty 'language' attribute."
            )
        from .registry import get_language_spec

        return get_language_spec(self.language)

    def generate_tree_from_code(self, code: str) -> TreeArena:
        """Generate a pruned ``TreeArena`` from a source code string."""
        spec = self.spec
        logger.debug(f"Generating {spec.name} parse tree (tree-sitter)")
        normalized = spec.syntax.normalize_source(code)
        arena = TreeArena.parse_for_language(normalized, spec.name)
        return self.prune_tree(arena)

    def generate_tree_from_file(self, file: str | Path) -> TreeArena:
        """Generate a pruned ``TreeArena`` from a source file."""
        with open(file, "r", encoding="utf-8") as f:
            return self.generate_tree_from_code(f.read())

    def prune_tree(self, arena: TreeArena) -> TreeArena:
        """Apply configured tree pruning passes in place and return ``arena``."""
        raise NotImplementedError

    def create_pda(
        self,
        pattern_tree: TreeArena,
        catalog: SubPatternCatalog | None = None,
    ) -> dict[str, PDA]:
        """Compile a pattern ``TreeArena`` into a Pushdown Automaton mapping."""
        raise NotImplementedError

    def compile_subpattern(
        self,
        subpattern: SubPattern,
        context: SubPatternCallContext | None,
        catalog: SubPatternCatalog | None = None,
    ) -> dict[str, PDA]:
        """Compile a subpattern definition into a Pushdown Automaton mapping."""
        raise NotImplementedError

    def create_matcher(self, fsm: Any, code_tree: TreeArena) -> Any:
        """Create a Matcher instance for the given compiled PDA and code tree."""
        from ..simulator.Matcher import Matcher

        return Matcher(fsm, code_tree)

    def get_language_extensions(self) -> list[str]:
        """Return supported file extensions (without leading dot)."""
        return list(self.spec.extensions)

    @classmethod
    def parse_diagnostics(cls, code: str) -> list[dict[str, Any]]:
        """Parse code and return syntax diagnostic dictionaries."""
        if not cls.language:
            raise NotImplementedError(
                f"{cls.__name__} must define a non-empty 'language' attribute."
            )
        from ..editor_support import run_diagnostics
        from .registry import get_language_spec

        spec = get_language_spec(cls.language)
        return run_diagnostics(code, entry_rule=spec.entry_rule or "", language=spec.name)


BaseProcessorInterface = BaseProcessor

__all__ = ["BaseProcessor", "BaseProcessorInterface"]
