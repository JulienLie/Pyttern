"""Python pattern-to-PDA compiler translating Python AST patterns into Pushdown Automata."""
from __future__ import annotations

import math
from typing import Any, Optional

from antlr4.tree.Tree import TerminalNode
from loguru import logger

from .tree_pruner import BlockEndContext, TreePruner
from ...antlr.python import Python3Parser, Python3ParserVisitor
from ...simulator.Matcher import Matcher
from ...simulator.pda.PDA_alphabets import NavigationAlphabet
from ...simulator.pda.transition import NamedTransition, NodeTransition, Transition
from ...subpattern.SubPattern import SubPatternCallContext
from ...subpattern.catalog import SubPatternCatalog
from ..generic_to_pda import Generic_to_PDA


def _is_trace_enabled() -> bool:
    return any(h._levelno <= 5 for h in logger._core.handlers.values()) if logger._core.handlers else False


def _is_debug_enabled() -> bool:
    return any(h._levelno <= 10 for h in logger._core.handlers.values()) if logger._core.handlers else False


class Python_to_PDA(Generic_to_PDA, Python3ParserVisitor):
    """Compiles Python AST patterns into Pushdown Automata (PDAs)."""

    def __init__(self, catalog: Optional[SubPatternCatalog] = None) -> None:
        """Initialize the Python compiler with grammar rules, skippable nodes, and pruner."""
        grammar = Python3Parser
        skippable_nodes = [
            "StmtContext",
            "DecoratorContext",
        ]
        remove_double_wildcard = [
            grammar.List_wildcardContext,
            grammar.Double_wildcardContext
        ]
        tree_pruner = TreePruner()
        self._subpattern_call_counter = 0

        super().__init__(grammar, skippable_nodes, remove_double_wildcard, tree_pruner)
        self.catalog = catalog if catalog is not None else SubPatternCatalog()

    def _next_call_id(self) -> int:
        self._subpattern_call_counter += 1
        return self._subpattern_call_counter

    def define_boundaries(self, ctx: Any) -> tuple[int, int | float]:
        """Compute the minimum down and maximum up traversal bounds for an AST context.

        Args:
            ctx: Python AST rule context.

        Returns:
            tuple[int, int | float]: (down_limit, up_limit) bounds.
        """
        trace_enabled = _is_trace_enabled()
        if trace_enabled:
            logger.trace(f"Defining boundaries for {ctx.__class__.__name__} {hash(ctx)}: {ctx.getText()}")
        down = up = 0
        if isinstance(ctx, (self.grammar.File_inputContext, self.grammar.BlockContext)):
            if trace_enabled:
                logger.trace(f"Context {ctx.__class__.__name__} is a file input or block, setting boundaries to 1 and inf")
            down = 1
            up = math.inf
        elif isinstance(ctx, self.grammar.If_stmtContext):
            if trace_enabled:
                logger.trace(f"Context {ctx.__class__.__name__} is an if statement, setting boundaries to 1 and inf")
            down = 1
            up = math.inf
        elif isinstance(ctx, self.grammar.ExprContext):  # TODO: generalize this probably
            if trace_enabled:
                logger.trace(f"Context {ctx.__class__.__name__} is an Expression context, setting boundaries to 1 and inf")
            down = 1
            up = math.inf
        elif isinstance(ctx, self.grammar.DecoratorsContext):
            if trace_enabled:
                logger.trace(f"Context DecoratorsContext, setting boundaries to {len(ctx.children)} and inf")
            down = len(ctx.children)
            up = math.inf
        elif (
            isinstance(ctx, self.grammar.FuncdefContext)
            and not any(isinstance(c, TerminalNode) and str(c) == "->" for c in ctx.children)
            and len(self._prepare_children(ctx)) == 4
        ):
            if trace_enabled:
                logger.trace("Context FuncdefContext without return annotation, setting boundaries to 4 and 6")
            down = 4
            up = 6
        elif isinstance(ctx, self.grammar.Expr_stmtContext) and self._is_simple_single_assign(ctx):
            if trace_enabled:
                logger.trace("Context Expr_stmtContext is a simple assignment, setting boundaries to 2 and 3")
            down = 2
            up = 3
        else:
            for child in ctx.children:
                if self.lookahead(
                    child,
                    (self.grammar.Double_wildcardContext, self.grammar.List_wildcardContext, self.grammar.Subpattern_callContext),
                ) is not None:
                    if trace_enabled:
                        logger.trace(f"Child {child.__class__.__name__} is a double wildcard or subpattern call, setting boundaries to 0 and inf")
                    up = math.inf
                    continue

                only_wildcard = lambda c: "wildcard" in c.__class__.__name__
                everything = lambda _: True
                predicate = everything if "list" in ctx.__class__.__name__ else only_wildcard

                simple_node = self.lookahead(child, self.grammar.Number_wildcardContext, predicate)
                if simple_node is not None:
                    numbers_node = simple_node.getChild(0, self.grammar.Wildcard_numberContext)
                    if numbers_node is not None:
                        if trace_enabled:
                            logger.trace(f"Child {child.__class__.__name__} has wildcard numbers, visiting numbers node")
                        min_n, max_n = numbers_node.accept(self)
                        up += max_n
                        down += min_n
                        continue
                down += 1
                up += 1

        return down, up

    def _find_direct_subpattern_calls(self, node: Any) -> list[Any]:
        """Recursively find direct subpattern call nodes without entering nested blocks.

        Args:
            node: Parse tree node.

        Returns:
            list[Any]: Matching subpattern call context nodes.
        """
        if isinstance(node, Python3Parser.Subpattern_callContext):
            return [node]
        if isinstance(node, Python3Parser.BlockContext):
            return []
        if not hasattr(node, "children") or node.children is None:
            return []
        calls = []
        for child in node.children:
            calls.extend(self._find_direct_subpattern_calls(child))
        return calls

    def visitBlockEnd(self, ctx: BlockEndContext) -> Any:
        """Visit synthetic block end node and attach right-sibling loop transition.

        Args:
            ctx: BlockEndContext instance.

        Returns:
            Any: Child visit result.
        """
        if _is_debug_enabled():
            logger.debug("Visiting BlockEnd")
        node = self.current_state
        self_transition = Transition(node, "", NodeTransition(""), [NavigationAlphabet.RIGHT_SIBLING], node, "")
        self.pda.add_transition(self_transition)
        return self.visitChildren(ctx)

    @staticmethod
    def _extract_subpattern_args(subpattern_call: Any) -> list[str]:
        """Extract argument variable names from a subpattern call node.

        Args:
            subpattern_call: Subpattern_callContext AST node.

        Returns:
            list[str]: Cleaned argument parameter names without leading '$' or '?'.
        """
        args_container = subpattern_call.subpattern_args()
        if args_container is not None and args_container.subpattern_arg() is not None:
            return [arg_node.getChild(0).getText()[1:] for arg_node in args_container.subpattern_arg()]
        return []

    @staticmethod
    def _is_simple_single_assign(ctx: Any) -> bool:
        """Check whether an Expr_stmtContext is a plain single-target assignment `lhs = rhs_expr`."""
        children = getattr(ctx, "children", None)
        if not children or len(children) != 3:
            return False
        if not (isinstance(children[1], TerminalNode) and str(children[1]) == "="):
            return False
        rhs = children[2]
        if not isinstance(rhs, Python3Parser.Testlist_star_exprContext):
            return False
        rhs_children = getattr(rhs, "children", None)
        return bool(rhs_children and len(rhs_children) == 1 and isinstance(rhs_children[0], Python3Parser.ExprContext))

    @staticmethod
    def _is_unannotated_param_target(child: Any) -> bool:
        """Check whether a parameter AST child is an unannotated name or simple/var wildcard."""
        if isinstance(child, Python3Parser.NameContext):
            return True
        if isinstance(child, Python3Parser.Expr_wildcardContext):
            inner = child.getChild(0) if child.getChildCount() > 0 else None
            return isinstance(inner, (Python3Parser.Var_wildcardContext, Python3Parser.Simple_wildcardContext))
        return False

    @staticmethod
    def _needs_docstring_skip(stmt: Any) -> bool:
        """Return True when a leading statement needs an explicit optional docstring-skip path."""
        if Matcher._is_docstring_stmt(stmt):
            return False
        return (
            Generic_to_PDA.lookahead(
                stmt,
                (
                    Python3Parser.Subpattern_callContext,
                    Python3Parser.Compound_subpattern_callContext,
                    Python3Parser.Number_wildcardContext,
                    Python3Parser.Multiple_compound_wildcardContext,
                ),
            )
            is not None
        )

    def _emit_path(
        self,
        start: int,
        steps: list[tuple[NodeTransition, list[NavigationAlphabet], str]],
    ) -> int:
        """Emit a linear chain of transitions from start and return the final state."""
        curr = start
        for condition, nav, push in steps:
            nxt = self.pda.new_state()
            self.pda.add_transition(Transition(curr, "", condition, nav, nxt, push))
            curr = nxt
        return curr

    def _emit_path_to(
        self,
        start: int,
        steps: list[tuple[NodeTransition, list[NavigationAlphabet], str]],
        target: int,
    ) -> None:
        """Emit a linear chain of transitions from start terminating at target."""
        curr = start
        for condition, nav, push in steps[:-1]:
            nxt = self.pda.new_state()
            self.pda.add_transition(Transition(curr, "", condition, nav, nxt, push))
            curr = nxt
        condition, nav, push = steps[-1]
        self.pda.add_transition(Transition(curr, "", condition, nav, target, push))

    def _visit_with_context(
        self,
        node: Any,
        state: int,
        depth: int,
        move_to_B: list[int],
        is_last_branch: bool,
    ) -> int:
        """Visit node starting from the given PDA state and traversal context."""
        self.current_state = state
        self.depth = depth
        self.move_to_B = list(move_to_B)
        self._set_is_last_branch(is_last_branch)
        node.accept(self)
        return self.current_state

    def _visit_sequence(
        self,
        nodes: list[Any],
        state: int,
        old_depth: int,
        old_move_to_B: list[int],
        is_last_branch: bool,
    ) -> int:
        """Visit nodes sequentially, restoring outer depth/branch state on the last node."""
        curr = state
        last_idx = len(nodes) - 1
        for i, node in enumerate(nodes):
            if i == last_idx:
                curr = self._visit_with_context(node, curr, old_depth + 1, old_move_to_B, is_last_branch)
            else:
                curr = self._visit_with_context(node, curr, 0, [], False)
        return curr

    def _emit_optional_docstring_skip(self) -> None:
        """Emit an optional transition that skips a single leading docstring statement."""
        q_start = self.current_state
        q_after = self.pda.new_state()
        if _is_trace_enabled():
            logger.trace(f"Adding optional leading docstring skip transition {q_start} -> {q_after}")
        self.pda.add_transition(
            Transition(q_start, "", NodeTransition("__DOCSTRING__"), [NavigationAlphabet.RIGHT_SIBLING], q_after, "")
        )
        self.pda.add_transition(Transition(q_start, "", NodeTransition(""), [], q_after, ""))
        self.current_state = q_after

    def _visit_children_with_optional_docstring(self, ctx: Any, children: list[Any], emit_docstring_skip: bool) -> int:
        """Enter ctx, optionally skip a leading docstring, and visit all prepared children."""
        old_depth, old_move_to_B, is_last_branch = self.depth, list(self.move_to_B), self._get_is_last_branch()
        down, up = self.define_boundaries(ctx)
        next_state = self._enter_node(ctx.__class__.__name__, down, up)
        if emit_docstring_skip:
            self._emit_optional_docstring_skip()
        self._visit_sequence(children, self.current_state, old_depth, old_move_to_B, is_last_branch)
        return next_state

    def visitFile_input(self, ctx: Python3Parser.File_inputContext) -> Any:
        """Visit top-level file input and handle file-level subpattern invocations.

        Args:
            ctx: File_input context.

        Returns:
            Any: Compiled PDA entry transition result or standard child visit.
        """
        lookahead_compound = self.lookahead(ctx, Python3Parser.Compound_subpattern_callContext)
        if lookahead_compound is not None:
            subpattern_call = lookahead_compound.subpattern_call()
        else:
            subpattern_call = self.lookahead(ctx, Python3Parser.Subpattern_callContext)

        if _is_trace_enabled():
            logger.trace(f"Checking for subpatterns in {ctx.getText()} -> {subpattern_call}")

        if subpattern_call:
            name = subpattern_call.NAME().getText()
            subpattern = self.catalog.get(name)
            if subpattern is None:
                raise ValueError(f"Calling {name} subpattern, but was not loaded. Available subpatterns: {list(self.catalog.keys())}")
            logger.debug(f"Handling {subpattern} at block level")

            body = lookahead_compound.block() if lookahead_compound is not None else None
            args_names = self._extract_subpattern_args(subpattern_call)

            call_id = self._next_call_id()
            context = SubPatternCallContext(ctx, body=body, args=args_names, call_id=call_id)
            from ...language_processors.python_processor import PythonProcessor
            transformations = self.catalog.get_or_compile(name, context, PythonProcessor())
            self.dict_pda.update(transformations)

            new_state = subpattern.generate_pda(self.pda, args_names, self.current_state, context_type=type(ctx), call_id=call_id)
            self.current_state = new_state
            return self._add_up_transition(NodeTransition(ctx.__class__.__name__))

        if not ctx.children:
            return super().visitChildren(ctx)
        children = self._prepare_children(ctx)
        if children and self._needs_docstring_skip(children[0]):
            if _is_trace_enabled():
                logger.trace("Enabling optional leading docstring skip for File_inputContext")
            return self._visit_children_with_optional_docstring(ctx, children, emit_docstring_skip=True)
        return super().visitChildren(ctx)

    def visitStmt(self, ctx: Python3Parser.StmtContext) -> Any:
        """Visit statement context and route subpattern calls or double wildcards.

        Args:
            ctx: Stmt context node.

        Returns:
            Any: Target state index.

        Raises:
            ValueError: If a called subpattern is not registered.
        """
        if _is_trace_enabled():
            logger.trace(f"Visiting Stmt {hash(ctx)}: {ctx.getText()}")

        lookahead_double_wildcard = self.lookahead(ctx, self.grammar.Double_wildcardContext)
        if lookahead_double_wildcard:
            return self.visitDouble_wildcard(lookahead_double_wildcard)

        lookahead_compound = self.lookahead(ctx, Python3Parser.Compound_subpattern_callContext)
        if lookahead_compound is not None:
            lookahead_call_transition = lookahead_compound.subpattern_call()
        else:
            lookahead_call_transition = self.lookahead(ctx, Python3Parser.Subpattern_callContext)

        if lookahead_call_transition:
            name = lookahead_call_transition.NAME().getText()
            subpattern = self.catalog.get(name)
            if subpattern is None:
                logger.error(f"Calling {name} subpattern, but was not loaded. Available subpatterns: {list(self.catalog.keys())}")
                raise ValueError(f"Calling {name} subpattern, but was not loaded. Available subpatterns: {list(self.catalog.keys())}")

            body = lookahead_compound.block() if lookahead_compound is not None else None
            args_names = self._extract_subpattern_args(lookahead_call_transition)

            call_id = self._next_call_id()
            context = SubPatternCallContext(ctx, body=body, args=args_names, call_id=call_id)
            from ...language_processors.python_processor import PythonProcessor
            transformations = self.catalog.get_or_compile(name, context, PythonProcessor())
            self.dict_pda.update(transformations)

            new_state = subpattern.generate_pda(self.pda, args_names, self.current_state, context_type=type(ctx), call_id=call_id)
            self.current_state = new_state

            self._restrict_stmt = True
            if _is_trace_enabled():
                logger.trace("Restricting self transition on next stmt")
            return self.current_state

        return super().visitStatement(ctx)

    def visitAtom_wildcard(self, ctx: Python3Parser.Atom_wildcardContext) -> Any:
        """Visit atom wildcard context node and delegate to child.

        Args:
            ctx: Atom wildcard context.

        Returns:
            Any: Result of visiting child wildcard node.
        """
        return ctx.getChild(0).accept(self)

    def visitExpr(self, ctx: Python3Parser.ExprContext) -> Any:
        """Visit expression context and compile subpatterns or delegate to children.

        Args:
            ctx: Expr context node.

        Returns:
            Any: Target state or child visit result.

        Raises:
            ValueError: If a called subpattern is not registered.
        """
        wildcard = self.lookahead(ctx, (Python3Parser.Number_wildcardContext))
        if wildcard is not None:
            return wildcard.accept(self)

        subpattern_call = self.lookahead(ctx, Python3Parser.Subpattern_callContext)
        if subpattern_call is not None:
            name = subpattern_call.NAME().getText()
            subpattern = self.catalog.get(name)
            if subpattern is None:
                raise ValueError(f"Calling {name} subpattern, but was not loaded. Available subpatterns: {list(self.catalog.keys())}")

            args_names = self._extract_subpattern_args(subpattern_call)
            call_id = self._next_call_id()
            context = SubPatternCallContext(ctx, body=None, args=args_names, call_id=call_id)
            from ...language_processors.python_processor import PythonProcessor
            transformations = self.catalog.get_or_compile(name, context, PythonProcessor())
            self.dict_pda.update(transformations)

            new_state = subpattern.generate_pda(self.pda, args_names, self.current_state, context_type=type(ctx), call_id=call_id)
            self.current_state = new_state
            return self._add_up_transition(ctx)

        return self.visitChildren(ctx)

    def visitSimple_compound_wildcard(self, ctx: Python3Parser.Simple_compound_wildcardContext) -> Any:
        """Visit simple compound wildcard ($*) and link downward and right-sibling transitions.

        Args:
            ctx: Simple compound wildcard context node.

        Returns:
            Any: Result of visiting child block context.
        """
        # Go to children
        child_state = self.pda.new_state()
        child_transition = Transition(self.current_state, "", NodeTransition(''), [NavigationAlphabet.LEFT_CHILD],
                                                                             child_state, 'I')
        self.pda.add_transition(child_transition)
        self.current_state = child_state
        self.depth += 1

        # Find body node
        self_transition = Transition(child_state, "", NodeTransition(''), [NavigationAlphabet.RIGHT_SIBLING],
                                                                     child_state, '')
        self.pda.add_transition(self_transition)

        # Explore body
        return ctx.getChild(0, self.grammar.BlockContext).accept(self)

    def visitDouble_wildcard(self, ctx: Python3Parser.Double_wildcardContext) -> int:
        """Visit double wildcard ($$) and add upward transition if it terminates parent block.

        Args:
            ctx: Double wildcard context.

        Returns:
            int: Current state index.
        """
        # Handle a case when the double wildcard is the only statement
        parent_block = self.lookbehind(ctx, self.grammar.BlockContext)
        if parent_block is None:
            logger.error("Double wildcard not in a block")
            return self.current_state

        last_child = parent_block.getChild(parent_block.getChildCount() - 1)
        maybe_this = self.lookahead(last_child, self.grammar.Double_wildcardContext)
        if maybe_this is not None and maybe_this == ctx:
            # If the double wildcard is the last statement of the block, we need to add a transition to the end of the
            # block
            self._add_up_transition(ctx)
        return self.current_state

    def visitFuncdef(self, ctx: Python3Parser.FuncdefContext) -> Any:
        """Visit function definition with transparent optional return-type annotations."""
        if any(isinstance(c, TerminalNode) and str(c) == "->" for c in ctx.children):
            return super().visitChildren(ctx)

        children = self._prepare_children(ctx)
        if len(children) < 4:
            return super().visitChildren(ctx)

        if _is_debug_enabled():
            logger.debug(f"Compiling FuncdefContext with optional return annotation skip: {ctx.getText()}")

        old_depth, old_move_to_B, is_last_branch = self.depth, list(self.move_to_B), self._get_is_last_branch()
        next_state = self._enter_node(ctx.__class__.__name__, 4, 6)

        q_curr = next_state
        for child in children[:3]:
            q_curr = self._visit_with_context(child, q_curr, 0, [], False)

        q_skip_expr = self._emit_path(q_curr, [(NodeTransition("->"), [NavigationAlphabet.RIGHT_SIBLING], "")])
        if _is_trace_enabled():
            logger.trace(f"Adding optional '-> <expr>' skip transitions {q_curr} -> {q_skip_expr} -> {q_curr}")
        self.pda.add_transition(
            Transition(q_skip_expr, "", NodeTransition(""), [NavigationAlphabet.RIGHT_SIBLING], q_curr, "")
        )

        self._visit_with_context(children[3], q_curr, old_depth + 1, old_move_to_B, is_last_branch)
        return next_state

    def visitCompound_stmt(self, ctx: Python3Parser.Compound_stmtContext) -> Any:
        """Visit compound statement, allowing undecorated def/class/async def to match decorated forms."""
        children = getattr(ctx, "children", None)
        if not children or len(children) != 1:
            return super().visitChildren(ctx)

        child = children[0]
        is_func_or_class = isinstance(child, (Python3Parser.FuncdefContext, Python3Parser.ClassdefContext))
        is_async_def = (
            isinstance(child, Python3Parser.Async_stmtContext)
            and len(getattr(child, "children", []) or []) == 2
            and isinstance(child.children[1], Python3Parser.FuncdefContext)
        )
        if not is_func_or_class and not is_async_def:
            return super().visitChildren(ctx)

        if _is_debug_enabled():
            logger.debug(f"Compiling decorator-transparent Compound_stmtContext for {child.__class__.__name__}")

        old_depth = self.depth
        q_in_compound = self._enter_node(ctx.__class__.__name__, 1, 1)
        self.depth = old_depth + 1
        q_body = self.add_body_transition(allow_multiple_compound=False)
        q_target = self.pda.new_state()

        if is_func_or_class:
            self.pda.add_transition(Transition(q_body, "", NodeTransition(""), [], q_target, ""))
            self._emit_path_to(
                q_body,
                [
                    (NodeTransition("DecoratedContext", 2, 2), [NavigationAlphabet.LEFT_CHILD], "I"),
                    (NodeTransition("DecoratorsContext", 1, math.inf), [NavigationAlphabet.RIGHT_SIBLING], ""),
                ],
                q_target,
            )
            target_node = child
        else:
            self._emit_path_to(
                q_body,
                [
                    (NodeTransition("Async_stmtContext", 2, 2), [NavigationAlphabet.LEFT_CHILD], "I"),
                    (NodeTransition("async"), [NavigationAlphabet.RIGHT_SIBLING], ""),
                ],
                q_target,
            )
            self._emit_path_to(
                q_body,
                [
                    (NodeTransition("DecoratedContext", 2, 2), [NavigationAlphabet.LEFT_CHILD], "I"),
                    (NodeTransition("DecoratorsContext", 1, math.inf), [NavigationAlphabet.RIGHT_SIBLING], ""),
                    (NodeTransition("Async_funcdefContext", 2, 2), [NavigationAlphabet.LEFT_CHILD], "I"),
                    (NodeTransition("async"), [NavigationAlphabet.RIGHT_SIBLING], ""),
                ],
                q_target,
            )
            target_node = child.children[1]

        if _is_trace_enabled():
            logger.trace(f"Sharing compiled subtree for {target_node.__class__.__name__} via q_body={q_body} -> q_target={q_target}")
        self.current_state = q_target
        self.depth = 0
        target_node.accept(self)
        return q_in_compound

    def visitBlock(self, ctx: Python3Parser.BlockContext) -> Any:
        """Visit block node with transparent leading docstrings and single-line-to-multiline support."""
        if not ctx.children:
            return super().visitChildren(ctx)

        children = self._prepare_children(ctx)
        if not children:
            return super().visitChildren(ctx)

        if isinstance(children[0], Python3Parser.Simple_stmtsContext):
            if _is_debug_enabled():
                logger.debug("Compiling single-line BlockContext with single-line and multi-line branches")
            old_depth, old_move_to_B, is_last_branch = self.depth, list(self.move_to_B), self._get_is_last_branch()
            down, up = self.define_boundaries(ctx)
            q_in_block = self._enter_node(ctx.__class__.__name__, down, up)

            q_end_single = self._visit_sequence(children, q_in_block, old_depth, old_move_to_B, is_last_branch)

            q_multi = self._emit_path(q_in_block, [(NodeTransition(""), [], "")])
            self.pda.add_transition(
                Transition(q_multi, "", NodeTransition(""), [NavigationAlphabet.RIGHT_SIBLING], q_multi, "")
            )
            q_in_stmt = self._emit_path(
                q_multi, [(NodeTransition("StmtContext", 1, 1), [NavigationAlphabet.LEFT_CHILD], "I")]
            )
            if len(children) == 1:
                q_end_multi = self._visit_with_context(
                    children[0], q_in_stmt, old_depth + 2, old_move_to_B, is_last_branch
                )
            else:
                q_after_first = self._visit_with_context(children[0], q_in_stmt, 1, [], False)
                q_end_multi = self._visit_sequence(
                    children[1:], q_after_first, old_depth, old_move_to_B, is_last_branch
                )

            if _is_trace_enabled():
                logger.trace(f"Single-line BlockContext branches completed: single={q_end_single}, multi={q_end_multi}")
            self._merge_states([q_end_single, q_end_multi])
            return q_in_block

        if (
            isinstance(ctx.parentCtx, (Python3Parser.FuncdefContext, Python3Parser.ClassdefContext))
            and self._needs_docstring_skip(children[0])
        ):
            if _is_trace_enabled():
                logger.trace(
                    f"Enabling optional leading docstring skip for {ctx.parentCtx.__class__.__name__} BlockContext"
                )
            return self._visit_children_with_optional_docstring(ctx, children, emit_docstring_skip=True)

        return super().visitChildren(ctx)

    def visitExpr_stmt(self, ctx: Python3Parser.Expr_stmtContext) -> Any:
        """Visit expression statement, allowing plain assignments to match annotated assignments."""
        if not self._is_simple_single_assign(ctx):
            return super().visitChildren(ctx)

        if _is_debug_enabled():
            logger.debug(f"Compiling assignment Expr_stmtContext with optional AnnassignContext branch: {ctx.getText()}")

        old_depth, old_move_to_B, is_last_branch = self.depth, list(self.move_to_B), self._get_is_last_branch()
        children = self._prepare_children(ctx)
        next_state = self._enter_node(ctx.__class__.__name__, 2, 3)

        q_after_lhs = self._visit_with_context(children[0], next_state, 0, [], False)
        self.current_state = q_after_lhs
        self.depth = old_depth + 1
        self.move_to_B = old_move_to_B
        self._set_is_last_branch(is_last_branch)
        q_body = self.add_body_transition(allow_multiple_compound=False)
        q_rhs_entry = self.pda.new_state()

        self._emit_path_to(
            q_body,
            [
                (NodeTransition("="), [NavigationAlphabet.RIGHT_SIBLING], ""),
                (NodeTransition("Testlist_star_exprContext", 1, 1), [NavigationAlphabet.LEFT_CHILD], "I"),
            ],
            q_rhs_entry,
        )
        self._emit_path_to(
            q_body,
            [
                (NodeTransition("AnnassignContext", 3, 3), [NavigationAlphabet.LEFT_CHILD], "I"),
                (NodeTransition(""), [NavigationAlphabet.RIGHT_SIBLING], ""),
                (NodeTransition("="), [NavigationAlphabet.RIGHT_SIBLING], ""),
            ],
            q_rhs_entry,
        )

        if _is_trace_enabled():
            logger.trace(f"Sharing RHS ExprContext subtree via q_body={q_body} -> q_rhs_entry={q_rhs_entry}")
        self.current_state = q_rhs_entry
        self.depth = 0
        children[2].children[0].accept(self)
        return next_state

    def visitParameters(self, ctx: Python3Parser.ParametersContext) -> Any:
        """Visit formal parameters context with transparent parameter-type annotations.

        Args:
            ctx: Parameters context.

        Returns:
            Any: Target state or child visit result.
        """
        if self.lookahead(ctx, self.grammar.List_wildcardContext) is not None:
            logger.trace("Handling empty list")
            return self._add_up_transition(ctx)

        if not ctx.children:
            return super().visitChildren(ctx)

        old_depth, old_move_to_B, is_last_branch = self.depth, list(self.move_to_B), self._get_is_last_branch()
        down, up = self.define_boundaries(ctx)
        children = self._prepare_children(ctx)
        next_state = self._enter_node(ctx.__class__.__name__, down, up)
        q_curr = next_state

        for i, child in enumerate(children):
            is_last = i == len(children) - 1
            child_depth = old_depth + 1 if is_last else 0
            child_move_to_B = old_move_to_B if is_last else []
            child_is_last = is_last_branch if is_last else False

            if not self._is_unannotated_param_target(child):
                q_curr = self._visit_with_context(child, q_curr, child_depth, child_move_to_B, child_is_last)
                continue

            if _is_debug_enabled():
                logger.debug(
                    f"Compiling transparent parameter target {child.__class__.__name__} ({child.getText()}) at state {q_curr}"
                )

            q_plain_start = (
                self._emit_path(q_curr, [(NodeTransition("NameContext", 1, 1), [], "")])
                if isinstance(child, Python3Parser.Expr_wildcardContext)
                else q_curr
            )
            q_end_plain = self._visit_with_context(child, q_plain_start, child_depth, child_move_to_B, child_is_last)

            q_in_tfpdef = self._emit_path(
                q_curr, [(NodeTransition("TfpdefContext", 2, 2), [NavigationAlphabet.LEFT_CHILD], "I")]
            )
            q_end_tfpdef = self._visit_with_context(
                child, q_in_tfpdef, child_depth + 1, child_move_to_B, child_is_last
            )

            if _is_trace_enabled():
                logger.trace(
                    f"Parameter {child.__class__.__name__} branches completed: plain={q_end_plain}, annotated={q_end_tfpdef}"
                )
            q_curr = self._merge_states([q_end_plain, q_end_tfpdef])

        return next_state

    def visitVarargslist(self, ctx: Python3Parser.VarargslistContext) -> Any:
        """Visit variable argument list context and handle empty list cases.

        Args:
            ctx: Varargslist context.

        Returns:
            Any: Target state or child visit result.
        """
        return self.handle_empty_list(ctx)

    def visitArgument(self, ctx: Python3Parser.ArgumentContext) -> Any:
        """Visit call argument context and handle empty list cases.

        Args:
            ctx: Argument context.

        Returns:
            Any: Target state or child visit result.
        """
        return self.handle_empty_list(ctx)

    def visitVar_wildcard(self, ctx: Python3Parser.Var_wildcardContext) -> int:
        """Visit named wildcard variable ($var) and record variable binding in PDA.

        Args:
            ctx: Named variable wildcard context.

        Returns:
            int: Current state index.
        """
        label = ctx.NAME().getText()
        self.pda.named_wildcards.add(label)
        self._add_up_transition(ctx, NamedTransition(f"{label}"))
        return self.current_state

    def visitMultiple_compound_wildcard(self, ctx: Python3Parser.Multiple_compound_wildcardContext) -> Any:
        """Visit multiple compound wildcard ($**) and delegate to generic handler.

        Args:
            ctx: Multiple compound wildcard context.

        Returns:
            Any: Target state index.
        """
        blockChild = ctx.getChild(0, self.grammar.BlockContext)
        return super().visitGenericMultiple_compound_wildcard(ctx, blockChild)

    def visitSubpattern_call(self, ctx: Python3Parser.Subpattern_callContext) -> int:
        """Compile a subpattern call invocation into PDA transitions.

        Args:
            ctx: Subpattern call context node.

        Returns:
            int: Newly generated target state index.

        Raises:
            ValueError: If subpattern is not found or arguments count does not match requirements.
        """
        subpattern_name = ctx.NAME().getText()
        if _is_debug_enabled():
            logger.debug(f"Calling subpattern {subpattern_name}")
        subpattern = self.catalog.get(subpattern_name)
        if subpattern is None:
            raise ValueError(f"SubPattern {subpattern_name} is not defined. Available subpatterns: {list(self.catalog.keys())}")

        args_names = self._extract_subpattern_args(ctx)

        if hasattr(ctx, "block") and ctx.block() is not None:
            body = ctx.block()
        elif hasattr(ctx.parentCtx, "block") and ctx.parentCtx.block() is not None:
            body = ctx.parentCtx.block()
        else:
            body = None

        ast_ctx = ctx.parentCtx
        while "wildcard" in ast_ctx.__class__.__name__:
            ast_ctx = ast_ctx.parentCtx
        call_id = self._next_call_id()
        context = SubPatternCallContext(ast_ctx, body=body, args=args_names, call_id=call_id)

        from ...language_processors.python_processor import PythonProcessor
        transformations = self.catalog.get_or_compile(subpattern_name, context, PythonProcessor())
        self.dict_pda.update(transformations)
        n_args_req = sum(1 for key in subpattern.args if subpattern.args[key] is None)
        if len(args_names) < n_args_req:
            logger.error(f"Subpattern {subpattern_name} requires at least {n_args_req} arguments, but got {len(args_names)}")
            raise ValueError(f"Subpattern {subpattern_name} requires at least {n_args_req} arguments, but got {len(args_names)}")

        self.current_state = subpattern.generate_pda(
            self.pda, args_names, self.current_state, context_type=type(ast_ctx), call_id=call_id
        )
        return self._add_up_transition(ctx)
