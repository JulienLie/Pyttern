"""Java language processor for Pyttern backed by `tree-sitter-jattern` and `TreeArena`."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

from loguru import logger

from ..pytternfsm.java.java_to_pda import Java_to_PDA
from ..pytternfsm.java.tree_pruner import JavaTreePruner
from ..pytternfsm.PDA import PDA
from ..treesitter.tree_arena import TreeArena
from .base_processor_interface import BaseProcessor
from .languages import Languages

if TYPE_CHECKING:
    from ..subpattern.catalog import SubPatternCatalog
    from ..subpattern.SubPattern import BaseSubPattern, SubPatternCallContext


class JavaProcessor(BaseProcessor):
    """Language processor implementation for Java and Jattern (Java patterns)."""

    def generate_tree_from_code(self, code: str) -> TreeArena:
        """Parses Java source or Jattern pattern string into a pruned `TreeArena`."""
        logger.debug("Generating Java parse tree (tree-sitter)")
        arena = TreeArena.parse_for_language(code, Languages.JAVA)
        return self.prune_tree(arena)

    def generate_tree_from_file(self, file: str | Path) -> TreeArena:
        """Reads a Java or Jattern file and returns its pruned `TreeArena`."""
        with open(file, "r", encoding="utf-8") as f:
            return self.generate_tree_from_code(f.read())

    def prune_tree(self, arena: TreeArena) -> TreeArena:
        """Apply Java tree pruning in place and return `arena`."""
        JavaTreePruner.prune(arena)
        return arena

    def create_pda(
        self,
        pattern_tree: TreeArena,
        catalog: SubPatternCatalog | None = None,
    ) -> dict[str, PDA]:
        """Compiles a Java pattern `TreeArena` into a dictionary of PDAs."""
        return Java_to_PDA().compile(pattern_tree)

    def compile_subpattern(
        self,
        subpattern: BaseSubPattern,
        context: SubPatternCallContext | None,
        catalog: SubPatternCatalog | None = None,
    ) -> dict[str, PDA]:
        """Subpatterns are not yet supported for Java."""
        raise NotImplementedError("Subpatterns are not yet supported for Java.")

    def get_language_extensions(self) -> list[str]:
        """Returns supported file extensions for Java and Jattern files."""
        return ["java", "jav", "jat"]

    @staticmethod
    def parse_diagnostics(code: str) -> list[dict[str, Any]]:
        """Parses Java/Jattern code and returns syntax diagnostics."""
        from ..editor_support import run_diagnostics

        return run_diagnostics(code, entry_rule="program", language=Languages.JAVA)


__all__ = ["JavaProcessor"]
