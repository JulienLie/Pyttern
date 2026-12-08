"""Generic TreeArena-to-Pushdown Automaton (PDA) compiler base.

Mirrors `crates/pyttern-core/src/pytternfsm/generic_to_pda.rs` using the formal PDA model
`(Q, T, Γ, δ, q0, qf)`:
- `NavigationAlphabet`: `PARENT` (P), `RIGHT_SIBLING` (RS), `LEFT_CHILD` (LC)
- `StackAlphabet`: `EPSILON` (""), `BODY` ("B"), `INDENT` ("I")
"""

from __future__ import annotations

from dataclasses import dataclass

from ..simulator.pda.PDA import PDA
from ..simulator.pda.PDA_alphabets import NavigationAlphabet, StackAlphabet
from ..simulator.pda.transition import (
    NamedTransition,
    NodeTransition,
    Transition,
    TransitionCondition,
)
from ..treesitter.tree_arena import NodeId, TreeArena

_INF: float = float("inf")

_EMPTY_PRUNED_CONTAINERS: frozenset[str] = frozenset(
    {
        "block",
        "constructor_body",
        "class_body",
        "interface_body",
        "record_body",
        "enum_body",
        "switch_block",
        "formal_parameters",
        "argument_list",
        "array_initializer",
        "element_value_array_initializer",
        "type_arguments",
        "type_parameters",
        "parameters",
    }
)


@dataclass(frozen=True, slots=True)
class GrammarSpec:
    """Language-specific Tree-sitter CST grammar configuration consumed by `Generic_to_PDA`."""

    bound_open: str
    bound_close: str
    unbounded_containers: frozenset[str]
    unbounded_container_min: int
    unbounded_child_wildcards: frozenset[str]
    list_containers: frozenset[str]


@dataclass(frozen=True, slots=True)
class CompoundWildcardSpec:
    """Configuration for building `?:` / `#` / `?:{m,n}` / `#(m,n)` compound-statement PDAs."""

    block_kinds: tuple[str, ...]
    compound_stmt_kinds: tuple[str, ...] | None
    clause_kinds: tuple[str, ...]
    allow_bare_block: bool
    block_depth_increment: int
    require_non_empty_block: bool


@dataclass(slots=True)
class BranchFrame:
    """Saved depth/branch state for visiting sibling sequences under a parent or block node."""

    saved_is_last: bool
    saved_move_to_b: list[int]
    saved_depth: int


class Generic_to_PDA:
    """Generic compiler state shared by language-specific CST-to-PDA visitors."""

    def __init__(self) -> None:
        self.pda: PDA = PDA()
        self.current_state: int = 0
        self.depth: int = 0
        self.move_to_b: list[int] = []
        self.dict_pda: dict[str, PDA] = {}
        self.restrict_stmt: bool = False
        self.is_last_branch: bool = True
        self.call_counter: int = 0

    def next_call_id(self) -> int:
        self.call_counter += 1
        return self.call_counter

    def finalize(self) -> dict[str, PDA]:
        self.depth = 0
        self.pda.final_states = self.current_state
        self.dict_pda["__main__"] = self.pda
        return self.dict_pda

    def is_last_node(self) -> bool:
        return self.is_last_branch

    def add_any_rs_loop(self, state: int) -> None:
        self.pda.add_transition(
            Transition(
                state,
                [],
                NodeTransition.any(),
                [NavigationAlphabet.RIGHT_SIBLING],
                state,
                [],
            )
        )

    def add_node_lc(
        self, from_state: int, kind: str, down: int, up: int | float, to_state: int
    ) -> None:
        self.pda.add_transition(
            Transition(
                from_state,
                [],
                NodeTransition(kind, down, up),
                [NavigationAlphabet.LEFT_CHILD],
                to_state,
                [StackAlphabet.INDENT],
            )
        )

    def add_any_lc(self, from_state: int, to_state: int) -> None:
        self.pda.add_transition(
            Transition(
                from_state,
                [],
                NodeTransition.any(),
                [NavigationAlphabet.LEFT_CHILD],
                to_state,
                [StackAlphabet.INDENT],
            )
        )

    def add_epsilon(self, from_state: int, to_state: int) -> None:
        self.pda.add_transition(
            Transition(from_state, [], NodeTransition.any(), [], to_state, [])
        )

    def add_body_epsilon(self, from_state: int, to_state: int) -> None:
        self.pda.add_transition(
            Transition(
                from_state,
                [StackAlphabet.BODY],
                NodeTransition.any(),
                [],
                to_state,
                [StackAlphabet.BODY],
            )
        )

    @staticmethod
    def parse_number_bounds(raw: str, open_ch: str, close_ch: str) -> tuple[int, int | float]:
        trimmed = raw.strip()
        start = trimmed.find(open_ch)
        end = trimmed.rfind(close_ch)
        inner = trimmed[start + 1 : end] if start != -1 and end > start else ""
        if "," in inner:
            left, right = inner.split(",", 1)
            low = int(left.strip()) if left.strip().isdigit() else 0
            right_s = right.strip()
            if not right_s:
                return (low, _INF)
            high = int(right_s) if right_s.isdigit() else low
            return (low, high)
        exact = int(inner.strip()) if inner.strip().isdigit() else 1
        return (exact, exact)

    @classmethod
    def define_boundaries(
        cls, arena: TreeArena, node_id: NodeId, spec: GrammarSpec
    ) -> tuple[int, int | float]:
        node = arena.nodes[node_id]
        if node.kind in spec.unbounded_containers:
            return (spec.unbounded_container_min, _INF)
        down = 0
        up: int | float = 0
        for cid in node.children:
            ckind = arena.nodes[cid].kind
            if ckind in spec.unbounded_child_wildcards:
                up = _INF
                continue
            if ckind == "number_wildcard":
                min_n, max_n = cls.parse_number_bounds(
                    arena.text(cid), spec.bound_open, spec.bound_close
                )
                down += min_n
                up = _INF if (up == _INF or max_n == _INF) else up + max_n
                continue
            down += 1
            if up != _INF:
                up += 1
        return (down, up)

    def visit_block_end(self, arena: TreeArena, node_id: NodeId) -> int:
        self.add_any_rs_loop(self.current_state)
        return self.visit_terminal(arena, node_id)

    @classmethod
    def is_trailing_skippable_wildcard(
        cls, arena: TreeArena, node_id: NodeId, open_ch: str, close_ch: str
    ) -> bool:
        kind = arena.nodes[node_id].kind
        if kind == "multiple_wildcard":
            return True
        if kind == "number_wildcard":
            low, _ = cls.parse_number_bounds(arena.text(node_id), open_ch, close_ch)
            return low == 0
        return False

    @classmethod
    def prepare_children(
        cls, arena: TreeArena, node_id: NodeId, spec: GrammarSpec
    ) -> list[NodeId]:
        children = list(arena.nodes[node_id].children)
        while len(children) > 1 and cls.is_trailing_skippable_wildcard(
            arena, children[-1], spec.bound_open, spec.bound_close
        ):
            children.pop()
        return children

    def enter_branch(self) -> BranchFrame:
        frame = BranchFrame(
            saved_is_last=self.is_last_branch,
            saved_move_to_b=self.move_to_b,
            saved_depth=self.depth,
        )
        self.move_to_b = []
        self.is_last_branch = False
        self.depth = 0
        return frame

    def restore_for_last_child(self, frame: BranchFrame, depth_increment: int) -> None:
        self.depth = frame.saved_depth + depth_increment
        self.move_to_b = list(frame.saved_move_to_b)
        self.is_last_branch = frame.saved_is_last

    def build_compound_wildcard_entry(
        self,
        arena: TreeArena,
        node_id: NodeId,
        min_depth: int,
        max_depth: int | float,
        spec: CompoundWildcardSpec,
    ) -> int:
        if max_depth != _INF and min_depth > max_depth:
            raise ValueError(f"Invalid compound_wildcard bounds: {min_depth} > {max_depth}")

        self.emit_skippable_stmt_loop_if_needed(arena, node_id)

        dummy_state = self.add_body_transition(False)
        after_block_enter = self.pda.new_state()

        if min_depth == 0:
            self.add_body_epsilon(dummy_state, after_block_enter)

        finite_levels = int(max_depth) if max_depth != _INF else max(min_depth, 1)

        lvl_state = dummy_state
        for level in range(1, finite_levels + 1):
            header_scan = self.pda.new_state()
            if spec.allow_bare_block and level >= min_depth:
                self.add_node_lc(lvl_state, "block", 1, _INF, after_block_enter)

            if spec.compound_stmt_kinds is not None:
                for stmt_kind in spec.compound_stmt_kinds:
                    self.add_node_lc(lvl_state, stmt_kind, 1, _INF, header_scan)
            else:
                self.add_any_lc(lvl_state, header_scan)

            self.add_any_rs_loop(header_scan)
            for clause in spec.clause_kinds:
                self.add_node_lc(header_scan, clause, 1, _INF, header_scan)

            if level >= min_depth:
                for body_kind in spec.block_kinds:
                    self.add_node_lc(header_scan, body_kind, 1, _INF, after_block_enter)

            if level < finite_levels or max_depth == _INF:
                next_lvl = self.pda.new_state()
                for body_kind in spec.block_kinds:
                    self.add_node_lc(header_scan, body_kind, 1, _INF, next_lvl)
                self.add_any_rs_loop(next_lvl)
                lvl_state = next_lvl

        if max_depth == _INF:
            explore = self.pda.new_state()
            self.add_epsilon(lvl_state, explore)
            self.add_any_rs_loop(explore)
            self.add_any_lc(explore, lvl_state)
            for body_kind in spec.block_kinds:
                self.add_node_lc(explore, body_kind, 1, _INF, after_block_enter)

        self.current_state = after_block_enter
        return dummy_state

    def add_up_transition(self, label: TransitionCondition | None = None) -> int:
        cond: TransitionCondition = label if label is not None else NodeTransition.any()

        if self.is_last_node():
            q = self.current_state
            self.add_any_rs_loop(q)
            last_state = self.pda.new_state()
            self.pda.add_transition(Transition(q, [], cond, [], last_state, []))
            self.current_state = last_state
            return last_state

        if self.move_to_b:
            return self.add_up_to_b_transition(cond)

        return self.add_up_default_transition(cond)

    def add_up_default_transition(self, cond: TransitionCondition) -> int:
        next_state = self.pda.new_state()
        to_pop = [StackAlphabet.INDENT] * self.depth
        to_up = [NavigationAlphabet.PARENT] * self.depth + [NavigationAlphabet.RIGHT_SIBLING]
        self.depth = 0
        self.pda.add_transition(
            Transition(self.current_state, to_pop, cond, to_up, next_state, [])
        )
        self.current_state = next_state
        return next_state

    def add_up_to_b_transition(self, cond: TransitionCondition) -> int:
        saved_depth = self.move_to_b.pop() if self.move_to_b else 0
        self.depth = saved_depth

        q_before_end = self.current_state

        match_state = self.pda.new_state()
        self.pda.add_transition(
            Transition(self.current_state, [], cond, [], match_state, [])
        )
        self.current_state = match_state

        self.pda.add_transition(
            Transition(
                self.current_state,
                [StackAlphabet.INDENT],
                NodeTransition.any(),
                [NavigationAlphabet.PARENT],
                self.current_state,
                [],
            )
        )

        next_state = self.pda.new_state()
        self.pda.add_transition(
            Transition(
                self.current_state,
                [StackAlphabet.BODY],
                NodeTransition.any(),
                [],
                next_state,
                [],
            )
        )
        self.current_state = next_state

        self.add_up_transition(None)
        q_after = self.current_state

        # Bypass transition for depth 0 (when `B` is already on top of stack).
        self.pda.add_transition(
            Transition(
                q_before_end,
                [StackAlphabet.BODY],
                NodeTransition.any(),
                [],
                q_after,
                [],
            )
        )

        return match_state

    def add_body_transition(self, allow_multiple_compound: bool) -> int:
        dummy_state = self.pda.new_state()
        self.pda.add_transition(
            Transition(
                self.current_state,
                [],
                NodeTransition.any(),
                [],
                dummy_state,
                [StackAlphabet.BODY],
            )
        )
        self.current_state = dummy_state
        self.move_to_b.append(self.depth)

        if allow_multiple_compound:
            next_state = self.pda.new_state()
            self.add_epsilon(self.current_state, next_state)
            self.add_any_rs_loop(next_state)
            self.add_any_lc(next_state, self.current_state)
            self.current_state = next_state

        return dummy_state

    def emit_skippable_stmt_loop_if_needed(self, arena: TreeArena, node_id: NodeId) -> None:
        if arena.is_stmt(node_id):
            if not self.restrict_stmt:
                self.add_any_rs_loop(self.current_state)
            else:
                self.restrict_stmt = False

    def visit_zero_or_more_container(
        self, arena: TreeArena, node_id: NodeId, open_ch: str, close_ch: str
    ) -> int | None:
        node = arena.nodes[node_id]
        kids = node.children
        if len(kids) != 1:
            return None
        sole = kids[0]
        skind = arena.nodes[sole].kind

        if skind == "multiple_wildcard":
            if arena.is_stmt(node_id):
                self.emit_skippable_stmt_loop_if_needed(arena, node_id)
            return self.add_up_transition(NodeTransition(node.kind, 0, _INF))

        if skind == "number_wildcard":
            low, high = self.parse_number_bounds(arena.text(sole), open_ch, close_ch)
            if low == 0:
                if arena.is_stmt(node_id):
                    self.emit_skippable_stmt_loop_if_needed(arena, node_id)
                entry_state = self.current_state
                saved_depth = self.depth
                saved_move_to_b = list(self.move_to_b)
                saved_last = self.is_last_branch

                # Path A: 0 children
                zero_match = self.pda.new_state()
                self.pda.add_transition(
                    Transition(
                        entry_state,
                        [],
                        NodeTransition.exact(node.kind, 0),
                        [],
                        zero_match,
                        [],
                    )
                )
                self.current_state = zero_match
                zero_end = self.add_up_transition(None)

                if high == 0:
                    return zero_end

                # Path B: >= 1 children
                self.current_state = entry_state
                self.depth = saved_depth
                self.move_to_b = saved_move_to_b
                self.is_last_branch = saved_last

                child_enter = self.pda.new_state()
                self.add_node_lc(entry_state, node.kind, 1, high, child_enter)
                self.current_state = child_enter
                self.depth = saved_depth + 1
                self.visit_number_wildcard(1, high, True)
                non_zero_end = self.current_state

                if saved_last:
                    unified = self.pda.new_state()
                    self.add_epsilon(zero_end, unified)
                    self.add_epsilon(non_zero_end, unified)
                    self.current_state = unified
                    return unified
                self.add_epsilon(zero_end, non_zero_end)
                self.current_state = non_zero_end
                return non_zero_end
        return None

    def visit_terminal(self, arena: TreeArena, node_id: NodeId) -> int:
        node = arena.nodes[node_id]
        if node.is_block_end:
            cond = NodeTransition.exact("BlockEnd", 0)
        elif node.kind == "<EOF>":
            cond = NodeTransition.exact("<EOF>", 1)
        elif not node.is_named:
            cond = NodeTransition.exact(node.text.strip(), 1)
        elif node.kind in _EMPTY_PRUNED_CONTAINERS:
            cond = NodeTransition.exact(node.kind, 0)
        elif not node.children:
            cond = NodeTransition.with_text(node.kind, node.text.strip(), 0)
        else:
            cond = NodeTransition.exact(node.kind, 0)
        return self.add_up_transition(cond)

    def visit_simple_wildcard(self) -> int:
        return self.add_up_transition(None)

    def visit_var_wildcard(self, name: str) -> int:
        self.pda.named_wildcards.add(name)
        return self.add_up_transition(NamedTransition(name))

    def visit_list_wildcard(self) -> int:
        q = self.current_state
        self.add_any_rs_loop(q)
        return q

    def visit_number_wildcard(
        self, low: int, high: int | float, is_last_in_parent: bool
    ) -> int:
        if high != _INF and low > high:
            raise ValueError(f"Invalid number wildcard bounds: low={low} > high={high}")

        if low == 0:
            if high == 0:
                if is_last_in_parent:
                    return self.add_up_transition(None)
                return self.current_state
            if high == _INF:
                return self.visit_list_wildcard()
            h = int(high)
            done_state = self.pda.new_state()
            self.add_epsilon(self.current_state, done_state)
            cur = self.current_state
            steps = range(1, h) if is_last_in_parent else range(0, h)
            for _ in steps:
                nxt = self.pda.new_state()
                self.pda.add_transition(
                    Transition(
                        cur,
                        [],
                        NodeTransition.any(),
                        [NavigationAlphabet.RIGHT_SIBLING],
                        nxt,
                        [],
                    )
                )
                self.add_epsilon(nxt, done_state)
                cur = nxt
            self.current_state = done_state
            if is_last_in_parent:
                return self.add_up_transition(None)
            return done_state

        for _ in range(1, low):
            next_state = self.pda.new_state()
            self.pda.add_transition(
                Transition(
                    self.current_state,
                    [],
                    NodeTransition.any(),
                    [NavigationAlphabet.RIGHT_SIBLING],
                    next_state,
                    [],
                )
            )
            self.current_state = next_state

        if high != _INF and high <= low:
            return self.add_up_transition(None)
        if high == _INF:
            self.visit_list_wildcard()
            return self.add_up_transition(None)

        h = int(high)
        dummy_state = self.pda.new_state()
        self.add_epsilon(self.current_state, dummy_state)
        for _ in range(low, h):
            next_state = self.pda.new_state()
            self.pda.add_transition(
                Transition(
                    self.current_state,
                    [],
                    NodeTransition.any(),
                    [NavigationAlphabet.RIGHT_SIBLING],
                    next_state,
                    [],
                )
            )
            self.add_epsilon(next_state, dummy_state)
            self.current_state = next_state
        self.current_state = dummy_state
        return self.add_up_transition(None)


__all__ = ["BranchFrame", "CompoundWildcardSpec", "Generic_to_PDA", "GrammarSpec"]
