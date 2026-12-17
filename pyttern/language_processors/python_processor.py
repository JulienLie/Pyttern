"""Python language processor for Pyttern backed by `tree-sitter-pyttern` and `TreeArena`."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from ..pytternfsm.python.python_to_pda import Python_to_PDA
from ..pytternfsm.python.tree_pruner import TreePruner
from ..simulator.pda.PDA import PDA
from ..treesitter.tree_arena import NodeId, TreeArena
from .base_processor_interface import BaseProcessor
from .languages import Languages
from .type_annotation_pruner import TypeAnnotationPruner

if TYPE_CHECKING:
    from ..subpattern.catalog import SubPatternCatalog
    from ..subpattern.SubPattern import SubPattern, SubPatternCallContext


def _is_body_var_stmt(arena: TreeArena, stmt_id: NodeId, body_var: str) -> bool:
    """Return True if ``stmt_id`` in ``arena`` represents a placeholder ``?body_var`` statement."""
    nodes = arena.nodes
    curr = stmt_id
    while True:
        n = nodes[curr]
        if n.kind == "var_wildcard":
            raw = n.text.strip()
            name = raw[1:].strip() if raw.startswith("?") else raw
            return name == body_var
        if len(n.children) == 1:
            curr = n.children[0]
        else:
            return False


def _substitute_body(
    arena: TreeArena, node_id: NodeId, body_stmts: list[TreeArena], body_var: str
) -> bool:
    """Substitute ``?body_var`` statements inside ``arena`` with clones of ``body_stmts``."""
    nodes = arena.nodes
    substituted = False

    if nodes[node_id].kind == "block":
        old_children = list(nodes[node_id].children)
        new_children: list[NodeId] = []
        for child_id in old_children:
            if _is_body_var_stmt(arena, child_id, body_var):
                substituted = True
                for stmt_arena in body_stmts:
                    cloned_id = arena.clone_subtree_from(stmt_arena, stmt_arena.root)
                    nodes[cloned_id].parent = node_id
                    new_children.append(cloned_id)
            else:
                new_children.append(child_id)
        nodes[node_id].children = new_children

    for cid in list(nodes[node_id].children):
        if _substitute_body(arena, cid, body_stmts, body_var):
            substituted = True
    return substituted


def _prepare_transformation_tree(
    subpattern: SubPattern,
    trans_arena: TreeArena,
    context: SubPatternCallContext,
) -> TreeArena:
    """Prepare a Python subpattern transformation ``TreeArena`` for a specific call site.

    Args:
        subpattern: Subpattern definition being compiled.
        trans_arena: Raw transformation CST arena.
        context: Call-site context carrying caller arguments, body statements, and CST site flags.

    Returns:
        A cloned and adapted ``TreeArena`` ready for pruning and PDA compilation.

    Raises:
        ValueError: If the subpattern body requirement does not match ``context.body_stmts``.
    """
    arena = trans_arena.clone()

    if subpattern.body_var is not None:
        if context.body_stmts is None:
            raise ValueError(
                f"Subpattern '{subpattern.name}' requires a body wildcard '(?{subpattern.body_var})', "
                "but no body was provided at call site."
            )
        formal_params = set(subpattern.args_order)
        call_id = context.call_id if context.call_id is not None else 0
        arena.isolate_internal_wildcards(arena.root, formal_params, subpattern.body_var, call_id)

        param_to_arg: dict[str, str] = {}
        for caller_arg, formal_param in zip(context.args, subpattern.args_order):
            if caller_arg != formal_param:
                param_to_arg[formal_param] = caller_arg
        if param_to_arg:
            arena.rename_vars(arena.root, param_to_arg)

        if context.body_stmts:
            if (
                _is_body_var_stmt(arena, arena.root, subpattern.body_var)
                and len(context.body_stmts) == 1
            ):
                arena = context.body_stmts[0].clone()
            else:
                _substitute_body(arena, arena.root, context.body_stmts, subpattern.body_var)
    elif context.body_stmts is not None:
        raise ValueError(
            f"Subpattern '{subpattern.name}' does not accept a body, but a body was provided."
        )

    if context.is_parameter_site:
        root_node = arena.nodes[arena.root]
        if root_node.kind == "expression_statement" and len(root_node.children) == 1:
            arena = arena.extract_subtree_arena(root_node.children[0])
            root_node = arena.nodes[arena.root]
        if root_node.kind == "assignment":
            has_type = any(
                arena.nodes[cid].field_name == "type" or arena.nodes[cid].kind == "type"
                for cid in root_node.children
            )
            if has_type:
                root_node.kind = "typed_parameter"
                root_node.children = [
                    cid
                    for cid in root_node.children
                    if arena.nodes[cid].field_name in ("left", "type")
                    or arena.nodes[cid].kind == "type"
                ]
            elif root_node.children:
                arena = arena.extract_subtree_arena(root_node.children[0])
    elif (
        not context.is_statement_site
        and arena.nodes[arena.root].kind == "expression_statement"
        and len(arena.nodes[arena.root].children) == 1
    ):
        arena = arena.extract_subtree_arena(arena.nodes[arena.root].children[0])

    arena.recompute_sibling_indices(arena.root)
    return arena


class PythonProcessor(BaseProcessor):
    """Language processor implementation for Python source and Pyttern pattern files."""

    language: str = Languages.PYTHON.value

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
        """Compile a Python pattern `TreeArena` into a dictionary of PDAs."""
        return Python_to_PDA(
            catalog=catalog,
            prune_type_annotations=self.prune_type_annotations,
            processor=self,
        ).compile(pattern_tree)

    def compile_subpattern(
        self,
        subpattern: SubPattern,
        context: SubPatternCallContext | None,
        catalog: SubPatternCatalog | None = None,
    ) -> dict[str, PDA]:
        """Compile a subpattern definition into a dictionary of PDAs given a call context."""
        from ..subpattern.SubPattern import SubPatternCallContext

        call_ctx = context if isinstance(context, SubPatternCallContext) else SubPatternCallContext()
        compiled: dict[str, PDA] = {}
        for name, trans_arena in subpattern.transformations.items():
            prepared = _prepare_transformation_tree(subpattern, trans_arena, call_ctx)
            self.prune_tree(prepared)
            pda_map = Python_to_PDA(
                catalog=catalog,
                prune_type_annotations=self.prune_type_annotations,
                is_statement_site=call_ctx.is_statement_site,
                processor=self,
            ).compile(prepared)
            pda = pda_map.get("__main__", next(iter(pda_map.values())))
            compiled[name] = pda
        return compiled

    @staticmethod
    def get_completions(code: str, line: int, character: int) -> list[dict[str, Any]]:
        """Return auto-completion suggestion dictionaries at the given document position."""
        from ..editor_support import get_editor_completions

        return get_editor_completions(code, line, character, mode="pattern")


__all__ = ["PythonProcessor"]
