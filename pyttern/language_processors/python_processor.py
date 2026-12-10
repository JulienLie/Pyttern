"""Python language processor for Pyttern backed by `tree-sitter-pyttern` and `TreeArena`."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

from loguru import logger

from ..pytternfsm.PDA import PDA
from ..pytternfsm.python.python_to_pda import Python_to_PDA
from ..pytternfsm.python.tree_pruner import TreePruner
from ..treesitter.tree_arena import TreeArena
from .base_processor_interface import BaseProcessor
from .languages import Languages
from .type_annotation_pruner import TypeAnnotationPruner

if TYPE_CHECKING:
    from ..subpattern.catalog import SubPatternCatalog
    from ..subpattern.SubPattern import BaseSubPattern, SubPatternCallContext


class PythonProcessor(BaseProcessor):
    """Language processor implementation for Python source and Pyttern pattern files."""

    def __init__(self, prune_type_annotations: bool | None = None) -> None:
        """Initialize the Python processor.

        Args:
            prune_type_annotations: Controls Python type annotation handling:
                ``None`` (default) keeps CSTs lossless and enables PDA-level
                transparent type matching; ``True`` strips type annotations via
                ``TypeAnnotationPruner``; ``False`` preserves annotations and
                requires exact type matches.
        """
        self.prune_type_annotations: bool | None = prune_type_annotations

    def generate_tree_from_code(self, code: str) -> TreeArena:
        """Parses Python code or pattern string into a pruned `TreeArena`."""
        logger.debug("Generating Python parse tree (tree-sitter)")
        normalized = code.strip() + "\n"
        arena = TreeArena.parse_for_language(normalized, Languages.PYTHON)
        return self.prune_tree(arena)

    def generate_tree_from_file(self, file: str | Path) -> TreeArena:
        """Reads a Python or Pyttern file and returns its pruned `TreeArena`."""
        with open(file, "r", encoding="utf-8") as f:
            return self.generate_tree_from_code(f.read())

    def prune_tree(self, arena: TreeArena) -> TreeArena:
        """Apply configured pruning passes (`TypeAnnotationPruner` when `True` + `TreePruner`)."""
        if self.prune_type_annotations is True:
            TypeAnnotationPruner.prune(arena)
        TreePruner.prune(arena)
        return arena

    def create_pda(
        self,
        pattern_tree: TreeArena,
        catalog: SubPatternCatalog | None = None,
    ) -> dict[str, PDA]:
        """Compiles a Python pattern `TreeArena` into a dictionary of PDAs."""
        return Python_to_PDA(
            catalog=catalog,
            prune_type_annotations=self.prune_type_annotations,
        ).compile(pattern_tree)

    def compile_subpattern(
        self,
        subpattern: BaseSubPattern,
        context: SubPatternCallContext | None,
        catalog: SubPatternCatalog | None = None,
    ) -> dict[str, PDA]:
        """Compiles a subpattern definition into a dictionary of PDAs given a call context."""
        from ..subpattern.SubPattern import SubPatternCallContext, prepare_transformation_tree

        call_ctx = context if isinstance(context, SubPatternCallContext) else SubPatternCallContext()
        compiled: dict[str, PDA] = {}
        for name, trans_arena in subpattern.transformations.items():
            prepared = prepare_transformation_tree(subpattern, trans_arena, call_ctx)
            self.prune_tree(prepared)
            pda_map = Python_to_PDA(
                catalog=catalog,
                prune_type_annotations=self.prune_type_annotations,
                is_statement_site=call_ctx.is_statement_site,
            ).compile(prepared)
            pda = pda_map.get("__main__", next(iter(pda_map.values())))
            compiled[name] = pda
        return compiled

    def get_language_extensions(self) -> list[str]:
        """Returns supported file extensions for Python and Pyttern files."""
        return ["py", "pyt"]

    @staticmethod
    def parse_diagnostics(code: str) -> list[dict[str, Any]]:
        """Parses code and returns a list of diagnostic dictionaries for syntax errors."""
        from ..editor_support import run_diagnostics

        return run_diagnostics(code, entry_rule="file_input", language=Languages.PYTHON)

    @staticmethod
    def get_completions(code: str, line: int, character: int) -> list[dict[str, Any]]:
        """Returns auto-completion suggestion dictionaries at the given document position."""
        from ..editor_support import get_editor_completions

        return get_editor_completions(code, line, character, mode="pattern")


__all__ = ["PythonProcessor"]
