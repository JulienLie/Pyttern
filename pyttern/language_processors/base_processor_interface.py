"""Base language processor interface for Pyttern."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

from ..pytternfsm.PDA import PDA
from ..treesitter.tree_arena import TreeArena

if TYPE_CHECKING:
    from ..subpattern.catalog import SubPatternCatalog
    from ..subpattern.SubPattern import BaseSubPattern, SubPatternCallContext


class BaseProcessor:
    """Abstract base processor handling parsing, tree generation, and PDA compilation."""

    def generate_tree_from_code(self, code: str) -> TreeArena:
        """Generates a pruned `TreeArena` from a source code string."""
        raise NotImplementedError

    def generate_tree_from_file(self, file: str | Path) -> TreeArena:
        """Generates a pruned `TreeArena` from a source file."""
        with open(file, "r", encoding="utf-8") as f:
            return self.generate_tree_from_code(f.read())

    def prune_tree(self, arena: TreeArena) -> TreeArena:
        """Applies configured tree pruning passes in place and returns `arena`."""
        raise NotImplementedError

    def create_pda(
        self,
        pattern_tree: TreeArena,
        catalog: SubPatternCatalog | None = None,
    ) -> dict[str, PDA]:
        """Compiles a pattern `TreeArena` into a Pushdown Automaton mapping."""
        raise NotImplementedError

    def compile_subpattern(
        self,
        subpattern: BaseSubPattern,
        context: SubPatternCallContext | None,
        catalog: SubPatternCatalog | None = None,
    ) -> dict[str, PDA]:
        """Compiles a subpattern definition into a Pushdown Automaton mapping."""
        raise NotImplementedError

    def create_matcher(self, fsm: Any, code_tree: TreeArena) -> Any:
        """Creates a Matcher instance for the given compiled PDA and code tree."""
        from ..simulator.Matcher import Matcher

        return Matcher(fsm, code_tree)

    def get_language_extensions(self) -> list[str]:
        """Returns supported file extensions (without leading dot)."""
        raise NotImplementedError


BaseProcessorInterface = BaseProcessor

__all__ = ["BaseProcessor", "BaseProcessorInterface"]
