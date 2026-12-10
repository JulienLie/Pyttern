"""Generic base tree pruner for TreeArena CSTs."""

from __future__ import annotations

from ..treesitter.tree_arena import NodeId, TreeArena


class GenericTreePruner:
    """Base pruner providing shared in-place TreeArena mutation helpers."""

    @staticmethod
    def replace_in_parent(arena: TreeArena, node_id: NodeId, child_id: NodeId) -> None:
        """Replace `node_id` in its parent's child list (or as `arena.root`) with `child_id`."""
        nodes = arena.nodes
        if node_id == arena.root:
            nodes[child_id].parent = None
            nodes[child_id].field_name = None
            arena.root = child_id
            return
        parent_id = nodes[node_id].parent
        if parent_id is None:
            return
        nodes[child_id].field_name = nodes[node_id].field_name
        nodes[child_id].parent = parent_id
        parent_children = nodes[parent_id].children
        for i, slot in enumerate(parent_children):
            if slot == node_id:
                parent_children[i] = child_id
                break

    @classmethod
    def prune(cls, arena: TreeArena) -> TreeArena:
        """Apply tree pruning in place and return `arena`."""
        raise NotImplementedError


__all__ = ["GenericTreePruner"]
