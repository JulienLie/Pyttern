"""Java language processor for Pyttern backed by `tree-sitter-jattern` and `TreeArena`."""

from __future__ import annotations

from typing import TYPE_CHECKING

from ..pytternfsm.java.java_to_pda import Java_to_PDA
from ..pytternfsm.java.tree_pruner import JavaTreePruner
from ..pytternfsm.PDA import PDA
from ..treesitter.tree_arena import TreeArena
from .base_processor_interface import BaseProcessor
from .languages import Languages

if TYPE_CHECKING:
    from ..subpattern.catalog import SubPatternCatalog
    from ..subpattern.SubPattern import SubPattern, SubPatternCallContext


class JavaProcessor(BaseProcessor):
    """Language processor implementation for Java and Jattern (Java patterns)."""

    language: str = Languages.JAVA.value

    def prune_tree(self, arena: TreeArena) -> TreeArena:
        """Apply Java tree pruning in place and return `arena`."""
        JavaTreePruner.prune(arena)
        return arena

    def create_pda(
        self,
        pattern_tree: TreeArena,
        catalog: SubPatternCatalog | None = None,
    ) -> dict[str, PDA]:
        """Compile a Java pattern `TreeArena` into a dictionary of PDAs."""
        return Java_to_PDA().compile(pattern_tree)

    def compile_subpattern(
        self,
        subpattern: SubPattern,
        context: SubPatternCallContext | None,
        catalog: SubPatternCatalog | None = None,
    ) -> dict[str, PDA]:
        """Subpatterns are not yet supported for Java."""
        raise NotImplementedError("Subpatterns are not yet supported for Java.")


__all__ = ["JavaProcessor"]
