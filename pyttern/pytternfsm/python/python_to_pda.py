"""Python pattern-to-PDA compiler translating `tree-sitter-pyttern` TreeArenas into PDAs."""

from __future__ import annotations

from typing import TYPE_CHECKING

from loguru import logger

from ..generic_to_pda import CompoundWildcardSpec, Generic_to_PDA, GrammarSpec
from ...simulator.pda.PDA import PDA
from ...simulator.pda.PDA_alphabets import NavigationAlphabet
from ...simulator.pda.transition import CallTransition, NodeTransition, Transition
from ...treesitter.tree_arena import NodeId, TreeArena

if TYPE_CHECKING:
    from ...language_processors.base_processor_interface import BaseProcessor
    from ...subpattern.catalog import SubPatternCatalog
    from ...subpattern.SubPattern import SubPattern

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


_INF: float = float("inf")

_NON_TYPED_PARAM_KINDS: frozenset[str] = frozenset(
    {
        "typed_parameter",
        "typed_default_parameter",
        "default_parameter",
        "multiple_wildcard",
        "number_wildcard",
        "call_wildcard",
        "compound_call_wildcard",
        "positional_separator",
        "keyword_separator",
    }
)


def _is_trace_enabled() -> bool:
    """Return True if any loguru handler is active at TRACE level or below."""
    core = getattr(logger, "_core", None)
    handlers = getattr(core, "handlers", None)
    return any(h._levelno <= 5 for h in handlers.values()) if handlers else False


def _is_debug_enabled() -> bool:
    """Return True if any loguru handler is active at DEBUG level or below."""
    core = getattr(logger, "_core", None)
    handlers = getattr(core, "handlers", None)
    return any(h._levelno <= 10 for h in handlers.values()) if handlers else False


class Python_to_PDA(Generic_to_PDA):
    """Compiles a pruned `tree-sitter-pyttern` `TreeArena` into a dictionary of PDAs."""

    def __init__(
        self,
        catalog: SubPatternCatalog | None = None,
        prune_type_annotations: bool | None = None,
        is_statement_site: bool = True,
        processor: BaseProcessor | None = None,
    ) -> None:
        """Initialize the Python pattern-to-PDA compiler.

        Args:
            catalog: Optional catalog of subpattern definitions.
            prune_type_annotations: Type annotation mode (`None` enables lossless
                PDA-level transparency, `True` relies on pre-pruning, `False`
                enforces exact type annotations).
            is_statement_site: Whether the root node is compiled in statement position.
            processor: Language processor used to compile referenced subpatterns.
        """
        super().__init__()
        self.catalog: SubPatternCatalog | None = catalog
        self.prune_type_annotations: bool | None = prune_type_annotations
        self.transparent_types: bool = prune_type_annotations is None
        self.root_is_statement: bool = is_statement_site
        self.processor: BaseProcessor | None = processor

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
        if kind in ("function_definition", "class_definition"):
            parent_id = arena.parent(node_id)
            if parent_id is None or arena.nodes[parent_id].kind != "decorated_definition":
                return self._visit_transparent_definition(arena, node_id)
            return self._compile_definition_node(arena, node_id, emit_stmt_loop=False)
        if kind == "decorated_definition":
            return self._visit_decorated_definition(arena, node_id)
        if kind in PYTHON_GRAMMAR.list_containers:
            res = self.visit_zero_or_more_container(
                arena, node_id, PYTHON_GRAMMAR.bound_open, PYTHON_GRAMMAR.bound_close
            )
            if res is not None:
                return res
            if kind == "parameters" and self.transparent_types:
                return self._visit_parameters_container(arena, node_id)
            return self.visit_children(arena, node_id)
        if kind == "default_parameter" and self.transparent_types:
            return self._visit_transparent_default_param(arena, node_id)
        if kind == "assignment" and self.transparent_types:
            if self._is_plain_assignment(arena, node_id):
                return self._visit_transparent_assignment(arena, node_id)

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
        """Compile an internal CST node and its children into PDA transitions."""
        return self._visit_children_inner(arena, node_id, emit_stmt_loop=True)

    def _visit_children_inner(
        self, arena: TreeArena, node_id: NodeId, emit_stmt_loop: bool = True
    ) -> int:
        node = arena.nodes[node_id]
        if not node.children:
            return self.visit_terminal(arena, node_id)

        children = self.prepare_children(arena, node_id, PYTHON_GRAMMAR)
        down, up = self.define_boundaries(arena, node_id, PYTHON_GRAMMAR)

        if emit_stmt_loop:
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

    def _compile_definition_node(
        self, arena: TreeArena, node_id: NodeId, emit_stmt_loop: bool
    ) -> int:
        if arena.nodes[node_id].kind == "function_definition" and self.transparent_types:
            return self._visit_function_definition(arena, node_id, emit_stmt_loop=emit_stmt_loop)
        return self._visit_children_inner(arena, node_id, emit_stmt_loop=emit_stmt_loop)

    def _visit_transparent_definition(self, arena: TreeArena, node_id: NodeId) -> int:
        """Compile an undecorated `def`/`class` so it also matches decorated targets."""
        kind = arena.nodes[node_id].kind
        if _is_debug_enabled():
            logger.debug(f"Compiling decorator-transparent {kind}")
        self.emit_skippable_stmt_loop_if_needed(arena, node_id)

        q_body = self.add_body_transition(False)
        q_def_entry = self.pda.new_state()

        # Undecorated branch
        self.add_epsilon(q_body, q_def_entry)

        # Decorated branch: decorated_definition -> 1+ decorator -> definition
        q_decos = self.pda.new_state()
        self.add_node_lc(q_body, "decorated_definition", 2, _INF, q_decos)
        q_decos_more = self.pda.new_state()
        self.pda.add_transition(
            Transition(
                q_decos,
                [],
                NodeTransition("decorator", 1, _INF),
                [NavigationAlphabet.RIGHT_SIBLING],
                q_decos_more,
                [],
            )
        )
        self.pda.add_transition(
            Transition(
                q_decos_more,
                [],
                NodeTransition("decorator", 1, _INF),
                [NavigationAlphabet.RIGHT_SIBLING],
                q_decos_more,
                [],
            )
        )
        self.add_epsilon(q_decos_more, q_def_entry)

        if _is_trace_enabled():
            logger.trace(
                f"Sharing {kind} subtree via q_body={q_body} -> q_def_entry={q_def_entry}"
            )
        self.current_state = q_def_entry
        self.depth = 0
        return self._compile_definition_node(arena, node_id, emit_stmt_loop=False)

    def _visit_decorated_definition(self, arena: TreeArena, node_id: NodeId) -> int:
        """Compile an explicit `@decorator` definition allowing in-order subset matching."""
        children = self.prepare_children(arena, node_id, PYTHON_GRAMMAR)
        down = max(1, len(children))
        if _is_debug_enabled():
            logger.debug(
                f"Compiling explicit decorated_definition with {len(children)} children (in-order subset)"
            )
        self.emit_skippable_stmt_loop_if_needed(arena, node_id)

        next_state = self.pda.new_state()
        self.add_node_lc(self.current_state, "decorated_definition", down, _INF, next_state)
        self.current_state = next_state

        frame = self.enter_branch()
        last_idx = len(children) - 1
        for i, cid in enumerate(children):
            self.pda.add_transition(
                Transition(
                    self.current_state,
                    [],
                    NodeTransition("decorator", 1, _INF),
                    [NavigationAlphabet.RIGHT_SIBLING],
                    self.current_state,
                    [],
                )
            )
            if i == last_idx:
                self.restore_for_last_child(frame, 1)
            self.visit_node(arena, cid)
        return next_state

    def _emit_optional_type_skip(self) -> int:
        """Emit an optional `type` sibling skip transition and advance `current_state`."""
        q_next = self.pda.new_state()
        self.add_epsilon(self.current_state, q_next)
        self.pda.add_transition(
            Transition(
                self.current_state,
                [],
                NodeTransition("type", 1, _INF),
                [NavigationAlphabet.RIGHT_SIBLING],
                q_next,
                [],
            )
        )
        if _is_trace_enabled():
            logger.trace(f"Added optional type skip {self.current_state} -> {q_next}")
        self.current_state = q_next
        return q_next

    def _visit_function_definition(
        self, arena: TreeArena, node_id: NodeId, emit_stmt_loop: bool
    ) -> int:
        """Compile `function_definition` with transparent return type skipping when unannotated."""
        children = self.prepare_children(arena, node_id, PYTHON_GRAMMAR)
        has_return_type = any(
            arena.nodes[c].field_name == "return_type"
            or (not arena.nodes[c].is_named and arena.nodes[c].text.strip() == "->")
            for c in children
        )
        if (
            has_return_type
            or len(children) < 2
            or arena.nodes[children[-1]].kind != "block"
        ):
            return self._visit_children_inner(arena, node_id, emit_stmt_loop=emit_stmt_loop)

        if _is_debug_enabled():
            logger.debug("Compiling return-type-transparent function_definition")
        down, up = self.define_boundaries(arena, node_id, PYTHON_GRAMMAR)
        up = _INF if up == _INF else up + 2

        if emit_stmt_loop:
            self.emit_skippable_stmt_loop_if_needed(arena, node_id)

        next_state = self.pda.new_state()
        self.add_node_lc(self.current_state, "function_definition", down, up, next_state)
        self.current_state = next_state

        frame = self.enter_branch()
        for cid in children[:-1]:
            self.visit_node(arena, cid)

        # Allow optional `-> <type>` before `block`
        q_before_body = self.pda.new_state()
        self.add_epsilon(self.current_state, q_before_body)
        q_ret_type = self.pda.new_state()
        self.pda.add_transition(
            Transition(
                self.current_state,
                [],
                NodeTransition.exact("->", 1),
                [NavigationAlphabet.RIGHT_SIBLING],
                q_ret_type,
                [],
            )
        )
        self.pda.add_transition(
            Transition(
                q_ret_type,
                [],
                NodeTransition("type", 1, _INF),
                [NavigationAlphabet.RIGHT_SIBLING],
                q_before_body,
                [],
            )
        )
        self.current_state = q_before_body

        self.restore_for_last_child(frame, 1)
        self.visit_node(arena, children[-1])
        return next_state

    def _visit_parameters_container(self, arena: TreeArena, node_id: NodeId) -> int:
        """Compile `parameters` allowing plain parameters to match `typed_parameter` targets."""
        if not arena.nodes[node_id].children:
            return self.visit_terminal(arena, node_id)

        children = self.prepare_children(arena, node_id, PYTHON_GRAMMAR)
        down, up = self.define_boundaries(arena, node_id, PYTHON_GRAMMAR)

        next_state = self.pda.new_state()
        self.add_node_lc(self.current_state, "parameters", down, up, next_state)
        self.current_state = next_state

        frame = self.enter_branch()
        last_idx = len(children) - 1
        for i, cid in enumerate(children):
            if i == last_idx:
                self.restore_for_last_child(frame, 1)
            cnode = arena.nodes[cid]
            if cnode.is_named and cnode.kind not in _NON_TYPED_PARAM_KINDS:
                self._visit_transparent_param(arena, cid)
            else:
                self.visit_node(arena, cid)
        return next_state

    def _visit_transparent_param(self, arena: TreeArena, node_id: NodeId) -> int:
        """Compile a plain parameter to match either itself or `typed_parameter(<self>, type)`."""
        if _is_trace_enabled():
            logger.trace(f"Compiling type-transparent parameter kind={arena.nodes[node_id].kind}")
        entry_state = self.current_state
        saved_depth = self.depth
        saved_move_to_b = list(self.move_to_b)
        saved_is_last = self.is_last_branch

        # Branch 1: unannotated parameter
        self.visit_node(arena, node_id)
        q_end_plain = self.current_state

        # Branch 2: typed_parameter wrapping the parameter and a trailing `type`
        q_in_typed = self.pda.new_state()
        self.add_node_lc(entry_state, "typed_parameter", 2, 2, q_in_typed)
        self.current_state = q_in_typed
        self.depth = 0
        self.move_to_b = []
        self.is_last_branch = False
        self.visit_node(arena, node_id)

        self.depth = saved_depth + 1
        self.move_to_b = saved_move_to_b
        self.is_last_branch = saved_is_last
        self.add_up_transition(NodeTransition("type", 1, _INF))
        q_end_typed = self.current_state

        q_merge = self.pda.new_state()
        self.add_epsilon(q_end_plain, q_merge)
        self.add_epsilon(q_end_typed, q_merge)
        self.current_state = q_merge
        return q_merge

    def _visit_transparent_default_param(self, arena: TreeArena, node_id: NodeId) -> int:
        """Compile `default_parameter` so it also matches `typed_default_parameter` targets."""
        children = self.prepare_children(arena, node_id, PYTHON_GRAMMAR)
        if len(children) != 3:
            return self._visit_children_inner(arena, node_id, emit_stmt_loop=False)

        if _is_trace_enabled():
            logger.trace("Compiling type-transparent default_parameter")
        entry_state = self.current_state
        q_lhs = self.pda.new_state()
        self.add_node_lc(entry_state, "default_parameter", 3, 3, q_lhs)
        self.add_node_lc(entry_state, "typed_default_parameter", 4, 4, q_lhs)
        self.current_state = q_lhs

        frame = self.enter_branch()
        self.visit_node(arena, children[0])
        self._emit_optional_type_skip()
        self.visit_node(arena, children[1])
        self.restore_for_last_child(frame, 1)
        self.visit_node(arena, children[2])
        return q_lhs

    @staticmethod
    def _is_plain_assignment(arena: TreeArena, node_id: NodeId) -> bool:
        """Return True when `assignment` is a 3-child `left = right` without a `type` node."""
        children = arena.nodes[node_id].children
        if len(children) != 3:
            return False
        if any(
            arena.nodes[c].field_name == "type" or arena.nodes[c].kind == "type"
            for c in children
        ):
            return False
        eq_node = arena.nodes[children[1]]
        return not eq_node.is_named and eq_node.text.strip() == "="

    def _visit_transparent_assignment(self, arena: TreeArena, node_id: NodeId) -> int:
        """Compile `left = right` assignment so it also matches `left: T = right` targets."""
        children = arena.nodes[node_id].children
        if _is_debug_enabled():
            logger.debug("Compiling type-transparent assignment")

        self.emit_skippable_stmt_loop_if_needed(arena, node_id)

        next_state = self.pda.new_state()
        self.add_node_lc(self.current_state, "assignment", 3, 4, next_state)
        self.current_state = next_state

        frame = self.enter_branch()
        self.visit_node(arena, children[0])
        self._emit_optional_type_skip()
        self.visit_node(arena, children[1])
        self.restore_for_last_child(frame, 1)
        self.visit_node(arena, children[2])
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

    def _emit_subpattern_call(
        self,
        subpattern: SubPattern,
        args: list[str],
        context_type: str | None = None,
        call_id: int | None = None,
    ) -> int:
        """Validate argument count and append a ``CallTransition`` to ``self.pda``."""
        subpattern.check_args_count(args)
        next_state = self.pda.new_state()
        self.pda.add_transition(
            Transition(
                self.current_state,
                [],
                CallTransition(
                    subpattern_name=subpattern.name,
                    args=list(args),
                    context_type=context_type,
                    call_id=call_id,
                ),
                [],
                next_state,
                [],
            )
        )
        return next_state

    def visit_call_wildcard(self, arena: TreeArena, node_id: NodeId) -> int:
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

        if self.processor is None:
            raise RuntimeError(
                f"Cannot compile subpattern '{name}': Python_to_PDA requires an injected processor."
            )
        transformations = self.catalog.get_or_compile(name, context, self.processor)
        self.dict_pda.update(transformations)

        new_state = self._emit_subpattern_call(
            subpattern,
            args_names,
            context_type=ast_ctx_kind,
            call_id=call_id,
        )
        self.current_state = new_state

        if is_statement_site:
            self.restrict_stmt = True
            return self.current_state
        return self.add_up_transition(None)


__all__ = ["PYTHON_COMPOUND_SPEC", "PYTHON_GRAMMAR", "Python_to_PDA"]
