"""Type annotation pruner pass for Python `TreeArena` CSTs."""

from __future__ import annotations

from ..treesitter.tree_arena import NodeId, TreeArena


class TypeAnnotationPruner:
    """Transforms typed Python CST constructs into their unannotated equivalents."""

    @classmethod
    def prune(cls, arena: TreeArena) -> TreeArena:
        """Prune all type annotations in `arena` in place."""
        cls._visit(arena, arena.root)
        arena.recompute_sibling_indices(arena.root)
        return arena

    @classmethod
    def _visit(cls, arena: TreeArena, node_id: NodeId) -> None:
        nodes = arena.nodes
        for cid in list(nodes[node_id].children):
            cls._visit(arena, cid)

        kind = nodes[node_id].kind
        if kind == "function_definition":
            cls._prune_function_return_type(arena, node_id)
        elif kind == "typed_default_parameter":
            cls._prune_typed_default_parameter(arena, node_id)
        elif kind == "typed_parameter":
            cls._prune_typed_parameter(arena, node_id)
        elif kind == "assignment":
            cls._prune_annotated_assignment(arena, node_id)

    @staticmethod
    def _prune_function_return_type(arena: TreeArena, node_id: NodeId) -> None:
        nodes = arena.nodes
        node = nodes[node_id]
        has_ret = any(
            nodes[cid].field_name == "return_type"
            or (not nodes[cid].is_named and nodes[cid].text.strip() == "->")
            for cid in node.children
        )
        if not has_ret:
            return
        node.children = [
            cid
            for cid in node.children
            if nodes[cid].field_name != "return_type"
            and (nodes[cid].is_named or nodes[cid].text.strip() != "->")
        ]

    @staticmethod
    def _prune_typed_default_parameter(arena: TreeArena, node_id: NodeId) -> None:
        nodes = arena.nodes
        node = nodes[node_id]
        node.kind = "default_parameter"
        node.children = [
            cid
            for cid in node.children
            if nodes[cid].field_name != "type" and nodes[cid].kind != "type"
        ]

    @staticmethod
    def _prune_typed_parameter(arena: TreeArena, node_id: NodeId) -> None:
        nodes = arena.nodes
        node = nodes[node_id]
        replacement_id: NodeId | None = None
        for cid in node.children:
            c = nodes[cid]
            if c.field_name != "type" and c.kind != "type":
                replacement_id = cid
                break
        if replacement_id is None or node.parent is None:
            return
        parent_id = node.parent
        nodes[replacement_id].field_name = node.field_name
        nodes[replacement_id].parent = parent_id
        parent_children = nodes[parent_id].children
        for i, slot in enumerate(parent_children):
            if slot == node_id:
                parent_children[i] = replacement_id
                break

    @staticmethod
    def _prune_annotated_assignment(arena: TreeArena, node_id: NodeId) -> None:
        nodes = arena.nodes
        node = nodes[node_id]
        has_type = any(nodes[cid].field_name == "type" for cid in node.children)
        if not has_type:
            return
        has_assign_or_right = any(
            nodes[cid].field_name == "right"
            or (not nodes[cid].is_named and nodes[cid].text.strip() == "=")
            for cid in node.children
        )
        if has_assign_or_right:
            node.children = [
                cid
                for cid in node.children
                if nodes[cid].field_name != "type" and nodes[cid].kind != "type"
            ]
        else:
            left_id = next(
                (cid for cid in node.children if nodes[cid].field_name == "left"),
                None,
            )
            if left_id is not None and node.parent is not None:
                parent_id = node.parent
                nodes[left_id].field_name = node.field_name
                nodes[left_id].parent = parent_id
                parent_children = nodes[parent_id].children
                for i, slot in enumerate(parent_children):
                    if slot == node_id:
                        parent_children[i] = left_id
                        break


__all__ = ["TypeAnnotationPruner"]
