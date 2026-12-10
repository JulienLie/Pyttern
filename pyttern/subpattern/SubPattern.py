"""Subpattern definitions, call contexts, and TreeArena body/variable transformation helpers."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from ..simulator.pda.PDA import PDA
from ..simulator.pda.transition import CallTransition, Transition
from ..treesitter.tree_arena import NodeId, TreeArena


class SubPatternKind(Enum):
    AND = "AND"
    OR = "OR"
    NOT = "NOT"


@dataclass(slots=True)
class SubPatternArg:
    """Formal argument declaration in a subpattern header (`?arg` or `?arg = default`)."""

    name: str
    has_default: bool = False


@dataclass(slots=True)
class SubPatternCallContext:
    """Context passed when compiling a subpattern at a call site."""

    ast_ctx_kind: str = "stmt"
    is_statement_site: bool = True
    is_parameter_site: bool = False
    body_stmts: list[TreeArena] | None = None
    args: list[str] = field(default_factory=list)
    call_id: int | None = None

    @property
    def ast_ctx(self) -> str:
        return self.ast_ctx_kind

    @property
    def body(self) -> list[TreeArena] | None:
        return self.body_stmts


class BaseSubPattern:
    """A parsed subpattern definition (from a `.myt` file or string)."""

    kind: SubPatternKind = SubPatternKind.AND

    def __init__(
        self,
        name: str,
        args: list[SubPatternArg] | dict[str, Any] | None = None,
        transformations: dict[str, TreeArena] | None = None,
        code: str = "",
        body_var: str | None = None,
        kind: SubPatternKind | None = None,
    ) -> None:
        self.name: str = name
        if kind is not None:
            self.kind = kind
        if isinstance(args, dict):
            self.args: list[SubPatternArg] = [
                SubPatternArg(name=k, has_default=(v is not None)) for k, v in args.items()
            ]
        elif args is not None:
            self.args = list(args)
        else:
            self.args = []
        self.args_order: list[str] = [a.name for a in self.args]
        self.transformations: dict[str, TreeArena] = (
            dict(transformations) if transformations is not None else {}
        )
        self.code: str = code
        self.body_var: str | None = body_var

    @property
    def type(self) -> str:
        return self.kind.value

    def get_operator(self) -> str:
        return self.kind.value

    def check_args_count(self, provided_args: list[str]) -> None:
        required = sum(1 for a in self.args if not a.has_default)
        if len(provided_args) < required:
            raise ValueError(
                f"Subpattern {self.name} requires at least {required} arguments, "
                f"but got {len(provided_args)}"
            )

    def generate_pda_call(
        self,
        pda: PDA,
        args: list[str],
        starting_state: int,
        context_type: str | None = None,
        call_id: int | None = None,
    ) -> int:
        self.check_args_count(args)
        next_state = pda.new_state()
        pda.add_transition(
            Transition(
                starting_state,
                [],
                CallTransition(
                    subpattern_name=self.name,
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

    def __repr__(self) -> str:
        return f"{self.__class__.__name__}(name={self.name!r}, args={self.args_order!r})"


class AndSubPattern(BaseSubPattern):
    kind: SubPatternKind = SubPatternKind.AND


class OrSubPattern(BaseSubPattern):
    kind: SubPatternKind = SubPatternKind.OR


class NotSubPattern(BaseSubPattern):
    kind: SubPatternKind = SubPatternKind.NOT


def is_body_var_stmt(arena: TreeArena, stmt_id: NodeId, body_var: str) -> bool:
    """Return True if `stmt_id` in `arena` represents a placeholder `?body_var` statement."""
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


def substitute_body(
    arena: TreeArena, node_id: NodeId, body_stmts: list[TreeArena], body_var: str
) -> bool:
    """Substitute `?body_var` statements inside `arena` with clones of `body_stmts`."""
    nodes = arena.nodes
    substituted = False

    if nodes[node_id].kind == "block":
        old_children = list(nodes[node_id].children)
        new_children: list[NodeId] = []
        for child_id in old_children:
            if is_body_var_stmt(arena, child_id, body_var):
                substituted = True
                for stmt_arena in body_stmts:
                    cloned_id = arena.clone_subtree_from(stmt_arena, stmt_arena.root)
                    nodes[cloned_id].parent = node_id
                    new_children.append(cloned_id)
            else:
                new_children.append(child_id)
        nodes[node_id].children = new_children

    for cid in list(nodes[node_id].children):
        if substitute_body(arena, cid, body_stmts, body_var):
            substituted = True
    return substituted


def prepare_transformation_tree(
    subpattern: BaseSubPattern,
    trans_arena: TreeArena,
    context: SubPatternCallContext,
) -> TreeArena:
    """Prepare a transformation branch `TreeArena` for a specific call site."""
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
            if is_body_var_stmt(arena, arena.root, subpattern.body_var) and len(context.body_stmts) == 1:
                arena = context.body_stmts[0].clone()
            else:
                substitute_body(arena, arena.root, context.body_stmts, subpattern.body_var)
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


__all__ = [
    "AndSubPattern",
    "BaseSubPattern",
    "NotSubPattern",
    "OrSubPattern",
    "SubPatternArg",
    "SubPatternCallContext",
    "SubPatternKind",
    "is_body_var_stmt",
    "prepare_transformation_tree",
    "substitute_body",
]
