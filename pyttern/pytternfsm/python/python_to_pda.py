"""Python pattern-to-PDA compiler translating `tree-sitter-pyttern` TreeArenas into PDAs."""

from __future__ import annotations

from typing import TYPE_CHECKING

from ..generic_to_pda import CompoundWildcardSpec, Generic_to_PDA, GrammarSpec
from ...simulator.pda.PDA import PDA
from ...treesitter.tree_arena import NodeId, TreeArena

if TYPE_CHECKING:
    from ...subpattern.catalog import SubPatternCatalog

PYTHON_GRAMMAR = GrammarSpec(
    bound_open="{",
    bound_close="}",
    unbounded_containers=frozenset(
        {
            "module",
            "block",
            "if_statement",
            "try_statement",
            "match_statement",
            "decorated_definition",
            "comparison_operator",
        }
    ),
    unbounded_container_min=1,
    unbounded_child_wildcards=frozenset(
        {"multiple_wildcard", "call_wildcard", "compound_call_wildcard"}
    ),
    list_containers=frozenset(
        {"parameters", "argument_list", "list", "tuple", "set", "dictionary"}
    ),
)

PYTHON_COMPOUND_SPEC = CompoundWildcardSpec(
    block_kinds=("block",),
    compound_stmt_kinds=None,
    clause_kinds=(
        "elif_clause",
        "else_clause",
        "except_clause",
        "finally_clause",
        "case_clause",
    ),
    allow_bare_block=False,
    block_depth_increment=1,
    require_non_empty_block=False,
)


class Python_to_PDA(Generic_to_PDA):
    """Compiles a pruned `tree-sitter-pyttern` `TreeArena` into a dictionary of PDAs."""

    def __init__(
        self,
        catalog: SubPatternCatalog | None = None,
        prune_type_annotations: bool = True,
        is_statement_site: bool = True,
    ) -> None:
        super().__init__()
        self.catalog: SubPatternCatalog | None = catalog
        self.prune_type_annotations: bool = prune_type_annotations
        self.root_is_statement: bool = is_statement_site

    def compile(self, arena: TreeArena) -> dict[str, PDA]:
        """Compile `arena` starting at `arena.root` into `{ '__main__': PDA, ... }`."""
        self.visit_node(arena, arena.root)
        return self.finalize()

    def visit(self, arena: TreeArena) -> dict[str, PDA]:
        """Compatibility alias for `compile(arena)`."""
        return self.compile(arena)

    def visit_node(self, arena: TreeArena, node_id: NodeId) -> int:
        node = arena.nodes[node_id]

        if node.is_block_end:
            return self.visit_block_end(arena, node_id)

        kind = node.kind
        if kind in PYTHON_GRAMMAR.list_containers:
            res = self.visit_zero_or_more_container(
                arena, node_id, PYTHON_GRAMMAR.bound_open, PYTHON_GRAMMAR.bound_close
            )
            if res is not None:
                return res
            return self.visit_children(arena, node_id)

        if kind == "simple_wildcard":
            return self.visit_simple_wildcard()
        if kind == "var_wildcard":
            self.emit_skippable_stmt_loop_if_needed(arena, node_id)
            raw = arena.text(node_id).strip()
            name = raw[1:].strip() if raw.startswith("?") else raw
            return self.visit_var_wildcard(name)
        if kind == "multiple_wildcard":
            return self.visit_multiple_wildcard(arena, node_id)
        if kind == "number_wildcard":
            low, high = self.parse_number_bounds(
                arena.text(node_id), PYTHON_GRAMMAR.bound_open, PYTHON_GRAMMAR.bound_close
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
        if kind in ("call_wildcard", "compound_call_wildcard"):
            return self.visit_call_wildcard(arena, node_id)
        return self.visit_children(arena, node_id)

    def visit_children(self, arena: TreeArena, node_id: NodeId) -> int:
        node = arena.nodes[node_id]
        if not node.children:
            return self.visit_terminal(arena, node_id)

        children = self.prepare_children(arena, node_id, PYTHON_GRAMMAR)
        down, up = self.define_boundaries(arena, node_id, PYTHON_GRAMMAR)

        self.emit_skippable_stmt_loop_if_needed(arena, node_id)

        next_state = self.pda.new_state()
        self.add_node_lc(self.current_state, node.kind, down, up, next_state)
        self.current_state = next_state

        frame = self.enter_branch()
        last_idx = len(children) - 1
        for i, cid in enumerate(children):
            if i == last_idx:
                self.restore_for_last_child(frame, 1)
            self.visit_node(arena, cid)

        return next_state

    def visit_multiple_wildcard(self, arena: TreeArena, node_id: NodeId) -> int:
        parent_id = arena.parent(node_id)
        if parent_id is None:
            return self.current_state
        parent = arena.nodes[parent_id]
        if parent.kind == "block":
            if parent.children[-1] == node_id:
                return self.add_up_transition(None)
            return self.current_state
        if parent.kind == "module":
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
            raise ValueError("Missing block body in compound_wildcard")

        num_id = next(
            (cid for cid in node.children if arena.nodes[cid].kind == "wildcard_number"),
            None,
        )
        if num_id is not None:
            min_d, max_d = self.parse_number_bounds(
                arena.text(num_id), PYTHON_GRAMMAR.bound_open, PYTHON_GRAMMAR.bound_close
            )
        else:
            min_d, max_d = (1, 1)

        dummy_state = self.build_compound_wildcard_entry(
            arena, node_id, min_d, max_d, PYTHON_COMPOUND_SPEC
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
        dummy_state = self.add_body_transition(True)
        ret = self.visit_node(arena, block_id)
        self.add_body_epsilon(dummy_state, ret)
        return ret

    def visit_block_children_only(self, arena: TreeArena, block_id: NodeId) -> int:
        children = self.prepare_children(arena, block_id, PYTHON_GRAMMAR)
        frame = self.enter_branch()
        last_idx = len(children) - 1
        for i, cid in enumerate(children):
            if i == last_idx:
                self.restore_for_last_child(frame, PYTHON_COMPOUND_SPEC.block_depth_increment)
            self.visit_node(arena, cid)
        return self.current_state

    @staticmethod
    def _extract_subpattern_args(arena: TreeArena, call_id: NodeId) -> list[str]:
        args: list[str] = []
        args_id = next(
            (
                cid
                for cid in arena.nodes[call_id].children
                if arena.nodes[cid].kind == "subpattern_args"
            ),
            None,
        )
        if args_id is not None:
            for arg_id in arena.nodes[args_id].children:
                if arena.nodes[arg_id].kind == "subpattern_arg" and arena.nodes[arg_id].children:
                    first_id = arena.nodes[arg_id].children[0]
                    raw = arena.text(first_id).strip()
                    cleaned = raw[1:].strip() if raw.startswith("?") else raw
                    args.append(cleaned)
        return args

    def visit_call_wildcard(self, arena: TreeArena, node_id: NodeId) -> int:
        from ...language_processors.python_processor import PythonProcessor
        from ...subpattern.SubPattern import SubPatternCallContext

        node = arena.nodes[node_id]
        name_id = next(
            (cid for cid in node.children if arena.nodes[cid].field_name == "name"),
            None,
        )
        if name_id is None:
            raise ValueError("Missing subpattern name in call_wildcard")
        name = arena.text(name_id).strip()

        if self.catalog is None or name not in self.catalog:
            available = list(self.catalog.names()) if self.catalog is not None else []
            raise ValueError(
                f"Calling {name} subpattern, but was not loaded. Available subpatterns: {available}"
            )
        subpattern = self.catalog.get(name)
        assert subpattern is not None

        args_names = self._extract_subpattern_args(arena, node_id)
        body_stmts: list[TreeArena] | None = None
        if node.kind == "compound_call_wildcard":
            block_id = next(
                (cid for cid in node.children if arena.nodes[cid].kind == "block"),
                None,
            )
            if block_id is None:
                raise ValueError("Missing block body in compound_call_wildcard")
            body_stmts = [
                arena.extract_subtree_arena(cid)
                for cid in arena.nodes[block_id].children
                if not arena.nodes[cid].is_block_end
            ]

        is_statement_site = self.root_is_statement if node_id == arena.root else arena.is_stmt(node_id)
        parent_id = arena.parent(node_id)
        parent_kind = (
            arena.nodes[parent_id].kind
            if parent_id is not None
            else ("stmt" if self.root_is_statement else "expr")
        )
        is_parameter_site = parent_kind == "parameters"
        ast_ctx_kind = "stmt" if is_statement_site else parent_kind

        call_id = self.next_call_id()
        context = SubPatternCallContext(
            ast_ctx_kind=ast_ctx_kind,
            is_statement_site=is_statement_site,
            is_parameter_site=is_parameter_site,
            body_stmts=body_stmts,
            args=args_names,
            call_id=call_id,
        )

        processor = PythonProcessor(prune_type_annotations=self.prune_type_annotations)
        transformations = self.catalog.get_or_compile(name, context, processor)
        self.dict_pda.update(transformations)

        new_state = subpattern.generate_pda_call(
            self.pda,
            args_names,
            self.current_state,
            context_type=ast_ctx_kind,
            call_id=call_id,
        )
        self.current_state = new_state

        if is_statement_site:
            self.restrict_stmt = True
            return self.current_state
        return self.add_up_transition(None)


__all__ = ["PYTHON_COMPOUND_SPEC", "PYTHON_GRAMMAR", "Python_to_PDA"]
