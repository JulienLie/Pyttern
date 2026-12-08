"""Java CST tree pruner for `tree-sitter-jattern` TreeArenas."""

from __future__ import annotations

from ..generic_tree_pruner import GenericTreePruner
from ...treesitter.tree_arena import NodeId, TreeArena

_IDENTIFIER_WILDCARD_KINDS: frozenset[str] = frozenset({"simple_wildcard", "var_wildcard"})
_STMT_WILDCARD_KINDS: frozenset[str] = frozenset(
    {
        "simple_wildcard",
        "var_wildcard",
        "multiple_wildcard",
        "number_wildcard",
        "contains_wildcard",
    }
)


class TreePruner(GenericTreePruner):
    """Prunes `tree-sitter-jattern` CSTs into canonical form for pattern compilation and matching."""

    @classmethod
    def prune(cls, arena: TreeArena) -> TreeArena:
        """Apply Java tree pruning and attach synthetic `<EOF>` marker in place."""
        cls._prune_node(arena, arena.root)
        arena.recompute_sibling_indices(arena.root)
        return arena

    def visit(self, arena: TreeArena) -> TreeArena:
        """Compatibility wrapper calling `prune(arena)`."""
        return self.prune(arena)

    @classmethod
    def _prune_node(cls, arena: TreeArena, node_id: NodeId) -> None:
        nodes = arena.nodes
        for cid in list(nodes[node_id].children):
            cls._prune_node(arena, cid)

        node = nodes[node_id]
        kind = node.kind
        if kind == "contains_wildcard":
            inner = [cid for cid in node.children if nodes[cid].is_named]
            if inner:
                node.children = inner
        elif kind == "program":
            kids = node.children
            has_eof = bool(kids) and nodes[kids[-1]].kind == "<EOF>"
            if not has_eof:
                eof = arena.alloc_synthetic("<EOF>", "<EOF>", is_block_end=False)
                nodes[eof].parent = node_id
                node.children.append(eof)
        elif kind in ("identifier", "type_identifier"):
            cls._unwrap_if_single_wildcard(arena, node_id, _IDENTIFIER_WILDCARD_KINDS)
        elif kind == "expression_statement":
            cls._unwrap_if_single_wildcard(arena, node_id, _STMT_WILDCARD_KINDS)
        elif kind == "parenthesized_expression":
            if len(node.children) == 1:
                cls.replace_in_parent(arena, node_id, node.children[0])

    @classmethod
    def _unwrap_if_single_wildcard(
        cls, arena: TreeArena, node_id: NodeId, allowed: frozenset[str]
    ) -> None:
        nodes = arena.nodes
        if len(nodes[node_id].children) != 1:
            return
        child_id = nodes[node_id].children[0]
        if nodes[child_id].kind not in allowed:
            return
        cls.replace_in_parent(arena, node_id, child_id)


JavaTreePruner = TreePruner

__all__ = ["JavaTreePruner", "TreePruner"]
