"""Java pattern-to-PDA compiler translating `tree-sitter-jattern` TreeArenas into PDAs."""

from __future__ import annotations

from ..generic_to_pda import CompoundWildcardSpec, Generic_to_PDA, GrammarSpec
from ...simulator.pda.PDA import PDA
from ...simulator.pda.PDA_alphabets import NavigationAlphabet
from ...simulator.pda.transition import NodeTransition, Transition
from ...treesitter.tree_arena import NodeId, TreeArena

_INF: float = float("inf")

JAVA_COMPOUND_STATEMENTS: tuple[str, ...] = (
    "if_statement",
    "for_statement",
    "enhanced_for_statement",
    "while_statement",
    "do_statement",
    "try_statement",
    "try_with_resources_statement",
    "switch_expression",
    "synchronized_statement",
    "labeled_statement",
)

JAVA_GRAMMAR = GrammarSpec(
    bound_open="(",
    bound_close=")",
    unbounded_containers=frozenset(
        {
            "program",
            "class_body",
            "interface_body",
            "record_body",
            "enum_body",
            "block",
            "constructor_body",
        }
    ),
    unbounded_container_min=0,
    unbounded_child_wildcards=frozenset({"multiple_wildcard"}),
    list_containers=frozenset(
        {
            "formal_parameters",
            "argument_list",
            "array_initializer",
            "element_value_array_initializer",
            "block",
            "constructor_body",
            "class_body",
            "interface_body",
            "record_body",
            "enum_body",
        }
    ),
)

JAVA_COMPOUND_SPEC = CompoundWildcardSpec(
    block_kinds=("block", "switch_block_statement_group"),
    compound_stmt_kinds=JAVA_COMPOUND_STATEMENTS,
    clause_kinds=("catch_clause", "finally_clause", "switch_block", "switch_rule"),
    allow_bare_block=True,
    block_depth_increment=0,
    require_non_empty_block=True,
)

JAVA_MULTIPLE_STMT_PARENTS: frozenset[str] = frozenset(
    {"program", "block", "constructor_body", "class_body", "interface_body"}
)


class Java_to_PDA(Generic_to_PDA):
    """Compiles a pruned `tree-sitter-jattern` `TreeArena` into `{ '__main__': PDA }`."""

    def compile(self, arena: TreeArena) -> dict[str, PDA]:
        """Compile `arena` starting at `arena.root` into `{ '__main__': PDA }`."""
        self.visit_node(arena, arena.root)
        return self.finalize()

    def visit(self, arena: TreeArena) -> dict[str, PDA]:
        """Compatibility alias for `compile(arena)`."""
        return self.compile(arena)

    @staticmethod
    def _is_wildcard_declarator_without_dims(arena: TreeArena, node_id: NodeId) -> bool:
        node = arena.nodes[node_id]
        if node.kind != "variable_declarator":
            return False
        has_dims = any(arena.nodes[cid].kind == "dimensions" for cid in node.children)
        has_wildcard_name = bool(node.children) and arena.nodes[node.children[0]].kind in (
            "simple_wildcard",
            "var_wildcard",
        )
        return not has_dims and has_wildcard_name

    def define_java_boundaries(
        self, arena: TreeArena, node_id: NodeId
    ) -> tuple[int, int | float]:
        down, up = self.define_boundaries(arena, node_id, JAVA_GRAMMAR)
        if (
            arena.nodes[node_id].kind not in JAVA_GRAMMAR.unbounded_containers
            and self._is_wildcard_declarator_without_dims(arena, node_id)
        ):
            up = _INF
        return (down, up)

    def visit_node(self, arena: TreeArena, node_id: NodeId) -> int:
        node = arena.nodes[node_id]

        if node.is_block_end:
            return self.visit_block_end(arena, node_id)

        kind = node.kind
        if kind in JAVA_GRAMMAR.list_containers:
            res = self.visit_zero_or_more_container(
                arena, node_id, JAVA_GRAMMAR.bound_open, JAVA_GRAMMAR.bound_close
            )
            if res is not None:
                return res
            return self.visit_children(arena, node_id)

        if kind == "simple_wildcard":
            self.emit_skippable_stmt_loop_if_needed(arena, node_id)
            return self.visit_simple_wildcard()
        if kind == "var_wildcard":
            self.emit_skippable_stmt_loop_if_needed(arena, node_id)
            raw = arena.text(node_id).strip()
            name = raw[1:].strip() if raw.startswith("#") else raw
            return self.visit_var_wildcard(name)
        if kind == "multiple_wildcard":
            return self.visit_multiple_wildcard(arena, node_id)
        if kind == "number_wildcard":
            self.emit_skippable_stmt_loop_if_needed(arena, node_id)
            low, high = self.parse_number_bounds(
                arena.text(node_id), JAVA_GRAMMAR.bound_open, JAVA_GRAMMAR.bound_close
            )
            parent_id = arena.parent(node_id)
            is_last = parent_id is not None and arena.nodes[parent_id].children[-1] == node_id
            return self.visit_number_wildcard(low, high, is_last)
        if kind == "contains_wildcard":
            self.emit_skippable_stmt_loop_if_needed(arena, node_id)
            return self.visit_contains_wildcard(arena, node_id)
        if kind == "compound_wildcard":
            return self.visit_compound_wildcard(arena, node_id)
        if kind == "multiple_compound_wildcard":
            return self.visit_multiple_compound_wildcard(arena, node_id)
        return self.visit_children(arena, node_id)

    def visit_children(self, arena: TreeArena, node_id: NodeId) -> int:
        node = arena.nodes[node_id]
        if not node.children:
            if arena.is_stmt(node_id):
                self.emit_skippable_stmt_loop_if_needed(arena, node_id)
            return self.visit_terminal(arena, node_id)

        children = self.prepare_children(arena, node_id, JAVA_GRAMMAR)
        down, up = self.define_java_boundaries(arena, node_id)

        self.emit_skippable_stmt_loop_if_needed(arena, node_id)

        next_state = self.pda.new_state()
        self.add_node_lc(self.current_state, node.kind, down, up, next_state)
        self.current_state = next_state

        frame = self.enter_branch()
        wildcard_declarator = self._is_wildcard_declarator_without_dims(arena, node_id)
        count = len(children)
        last_idx = count - 1
        for i, cid in enumerate(children):
            if i == last_idx:
                self.restore_for_last_child(frame, 1)
            self.visit_node(arena, cid)
            if i == 0 and wildcard_declarator and count > 1:
                q = self.current_state
                self.pda.add_transition(
                    Transition(
                        q,
                        [],
                        NodeTransition("dimensions", 0, _INF),
                        [NavigationAlphabet.RIGHT_SIBLING],
                        q,
                        [],
                    )
                )

        return next_state

    def visit_multiple_wildcard(self, arena: TreeArena, node_id: NodeId) -> int:
        parent_id = arena.parent(node_id)
        if parent_id is not None and arena.nodes[parent_id].kind in JAVA_MULTIPLE_STMT_PARENTS:
            return self.current_state
        return self.visit_list_wildcard()

    def visit_contains_wildcard(self, arena: TreeArena, node_id: NodeId) -> int:
        self.add_body_transition(True)
        inner_id = next(
            (cid for cid in arena.nodes[node_id].children if arena.nodes[cid].is_named),
            None,
        )
        if inner_id is None:
            raise ValueError("Empty contains_wildcard")
        return self.visit_node(arena, inner_id)

    def visit_compound_wildcard(self, arena: TreeArena, node_id: NodeId) -> int:
        node = arena.nodes[node_id]
        block_id = next(
            (cid for cid in node.children if arena.nodes[cid].kind == "block"),
            None,
        )
        if block_id is None:
            raise ValueError("Missing block body in Java compound_wildcard")

        num_id = next(
            (cid for cid in node.children if arena.nodes[cid].kind == "wildcard_number"),
            None,
        )
        if num_id is not None:
            min_d, max_d = self.parse_number_bounds(
                arena.text(num_id), JAVA_GRAMMAR.bound_open, JAVA_GRAMMAR.bound_close
            )
        else:
            min_d, max_d = (1, 1)

        dummy_state = self.build_compound_wildcard_entry(
            arena, node_id, min_d, max_d, JAVA_COMPOUND_SPEC
        )
        ret = self.visit_block_children_only(arena, block_id)
        if max_d == 0:
            self.add_body_epsilon(dummy_state, ret)
        return ret

    def visit_multiple_compound_wildcard(self, arena: TreeArena, node_id: NodeId) -> int:
        block_id = next(
            (cid for cid in arena.nodes[node_id].children if arena.nodes[cid].kind == "block"),
            None,
        )
        if block_id is None:
            raise ValueError("Body of multiple compound wildcard cannot be empty")
        self.emit_skippable_stmt_loop_if_needed(arena, node_id)
        self.add_body_transition(True)
        return self.visit_block_children_only(arena, block_id)

    def visit_block_children_only(self, arena: TreeArena, block_id: NodeId) -> int:
        children = self.prepare_children(arena, block_id, JAVA_GRAMMAR)
        if JAVA_COMPOUND_SPEC.require_non_empty_block and not children:
            raise ValueError("Body of compound wildcard cannot be empty")
        frame = self.enter_branch()
        last_idx = len(children) - 1
        for i, cid in enumerate(children):
            if i == last_idx:
                self.restore_for_last_child(frame, JAVA_COMPOUND_SPEC.block_depth_increment)
            self.visit_node(arena, cid)
        return self.current_state


__all__ = ["JAVA_COMPOUND_SPEC", "JAVA_GRAMMAR", "Java_to_PDA"]
