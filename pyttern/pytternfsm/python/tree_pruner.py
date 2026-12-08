"""Python CST tree pruner for `tree-sitter-pyttern` TreeArenas."""

from __future__ import annotations

from ..generic_tree_pruner import GenericTreePruner
from ...treesitter.tree_arena import NodeId, TreeArena

_WILDCARD_KINDS: frozenset[str] = frozenset(
    {
        "simple_wildcard",
        "multiple_wildcard",
        "number_wildcard",
        "var_wildcard",
        "contains_wildcard",
        "call_wildcard",
    }
)


class TreePruner(GenericTreePruner):
    """Prunes `tree-sitter-pyttern` CSTs into canonical form for pattern compilation and matching."""

    @staticmethod
    def is_unwrappable_wildcard(kind: str) -> bool:
        return kind in _WILDCARD_KINDS

    @classmethod
    def prune(cls, arena: TreeArena) -> TreeArena:
        """Apply tree pruning and attach synthetic `BlockEnd` / `<EOF>` markers in place."""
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
        elif kind == "block":
            kids = node.children
            has_block_end = bool(kids) and nodes[kids[-1]].is_block_end
            sole_multiple = len(kids) == 1 and cls._contains_sole_multiple_wildcard(arena, kids[0])
            if not has_block_end and not sole_multiple:
                block_end = arena.alloc_synthetic("BlockEnd", "BlockEnd", is_block_end=True)
                nodes[block_end].parent = node_id
                node.children.append(block_end)
        elif kind == "module":
            kids = node.children
            has_eof = bool(kids) and nodes[kids[-1]].kind == "<EOF>"
            if not has_eof:
                eof = arena.alloc_synthetic("<EOF>", "<EOF>", is_block_end=False)
                nodes[eof].parent = node_id
                node.children.append(eof)
        elif kind == "class_definition":
            node.children = [
                cid
                for cid in node.children
                if not (nodes[cid].kind == "argument_list" and not nodes[cid].children)
            ]
        elif kind in ("identifier", "pattern", "expression_statement"):
            cls._unwrap_if_single_wildcard(arena, node_id)

    @staticmethod
    def _contains_sole_multiple_wildcard(arena: TreeArena, node_id: NodeId) -> bool:
        nodes = arena.nodes
        curr = node_id
        while True:
            if nodes[curr].kind == "multiple_wildcard":
                return True
            kids = nodes[curr].children
            if len(kids) != 1:
                return False
            curr = kids[0]

    @classmethod
    def _unwrap_if_single_wildcard(cls, arena: TreeArena, node_id: NodeId) -> None:
        nodes = arena.nodes
        if len(nodes[node_id].children) != 1:
            return
        child_id = nodes[node_id].children[0]
        if nodes[child_id].kind not in _WILDCARD_KINDS:
            return
        cls.replace_in_parent(arena, node_id, child_id)


__all__ = ["TreePruner"]
