"""Subpattern simulation operators (`AND`, `OR`, `NOT`) and call evaluation over `TreeArena`."""

from __future__ import annotations

from typing import TYPE_CHECKING

from ..subpattern.SubPattern import SubPattern, SubPatternCallContext, SubPatternKind
from ..treesitter.tree_arena import NodeId, TreeArena
from .configuration import Environment
from .Matcher import Matcher
from .pda.PDA import PDA

if TYPE_CHECKING:
    from ..language_processors.base_processor_interface import BaseProcessor
    from ..subpattern.catalog import SubPatternCatalog


def get_siblings(tree: TreeArena, node_id: NodeId) -> list[NodeId]:
    """Return ``node_id`` and all following sibling node IDs in ``tree``."""
    return tree.siblings_from(node_id)


def _dedup_ordered(items: list[tuple[Environment, int]]) -> list[tuple[Environment, int]]:
    return list(dict.fromkeys(items))


def search(
    tau: PDA,
    siblings: list[NodeId],
    m_sub: Environment,
    catalog: SubPatternCatalog,
    tree: TreeArena,
    processor: BaseProcessor | None = None,
) -> list[tuple[Environment, int]]:
    """Run ``tau`` over each sibling node and return deduplicated ``(env, sibling_idx)`` matches."""
    results: list[tuple[Environment, int]] = []
    for i, node_id in enumerate(siblings):
        match_set = Matcher.match(
            tau,
            tree,
            stop_at_first=False,
            initial_bindings=m_sub,
            catalog=catalog,
            parse_tree_root=node_id,
            wrap_bindings=False,
            processor=processor,
        )
        for m in match_set.matches:
            env = (
                m.bindings
                if isinstance(m.bindings, Environment)
                else Environment.from_dict(m.bindings)
            )
            results.append((env, i))
    return _dedup_ordered(results)


def eval_base(
    tau: PDA,
    siblings: list[NodeId],
    m_sub: Environment,
    catalog: SubPatternCatalog,
    tree: TreeArena,
    processor: BaseProcessor | None = None,
) -> list[tuple[Environment, int]]:
    """Evaluate a single transformation PDA against ``siblings`` and expand skip offsets."""
    results: list[tuple[Environment, int]] = []
    p = max(0, len(siblings) - 1)
    is_stmt = bool(siblings) and tree.is_stmt(siblings[0])

    for m_out, i in search(tau, siblings, m_sub, catalog, tree, processor=processor):
        start_k = i + 1 if is_stmt else i
        end_k = p + 1 if is_stmt else p
        for k in range(start_k, end_k):
            results.append((m_out, k))
    return _dedup_ordered(results)


def not_operator(
    transformations: dict[str, PDA],
    siblings: list[NodeId],
    m_sub: Environment,
    p: int,
    catalog: SubPatternCatalog,
    tree: TreeArena,
    processor: BaseProcessor | None = None,
) -> list[tuple[Environment, int]]:
    """Evaluate a ``NOT`` subpattern, returning skip offsets strictly before any match."""
    all_matches: list[tuple[Environment, int]] = []
    for tau in transformations.values():
        all_matches.extend(search(tau, siblings, m_sub, catalog, tree, processor=processor))

    k_limit = min((i for _, i in all_matches), default=p + 1)
    return [(m_sub, k) for k in range(0, k_limit)]


def tau_calls_not(tau: PDA, catalog: SubPatternCatalog) -> bool:
    """Return True if ``tau`` directly invokes any ``NOT`` subpattern in ``catalog``."""
    return catalog.calls_not(tau)


def or_operator(
    transformations: dict[str, PDA],
    siblings: list[NodeId],
    m_sub: Environment,
    p: int,
    catalog: SubPatternCatalog,
    tree: TreeArena,
    processor: BaseProcessor | None = None,
) -> list[tuple[Environment, int]]:
    """Evaluate an ``OR`` subpattern across all transformation branches."""
    results: list[tuple[Environment, int]] = []
    is_stmt = bool(siblings) and tree.is_stmt(siblings[0])

    for tau in transformations.values():
        if catalog.calls_not(tau):
            if siblings:
                match_set = Matcher.match(
                    tau,
                    tree,
                    stop_at_first=False,
                    initial_bindings=m_sub,
                    catalog=catalog,
                    parse_tree_root=siblings[0],
                    wrap_bindings=False,
                    processor=processor,
                )
                start_k = 1 if is_stmt else 0
                end_k = p + 1 if is_stmt else p
                for m in match_set.matches:
                    env = (
                        m.bindings
                        if isinstance(m.bindings, Environment)
                        else Environment.from_dict(m.bindings)
                    )
                    for k in range(start_k, end_k):
                        results.append((env, k))
        else:
            results.extend(eval_base(tau, siblings, m_sub, catalog, tree, processor=processor))
    return _dedup_ordered(results)


def _cartesian_and(
    lists: list[list[tuple[Environment, int]]],
    depth: int,
    combo: list[tuple[Environment, int]],
    p: int,
    is_stmt: bool,
    tree: TreeArena,
    results: list[tuple[Environment, int]],
) -> None:
    if depth == len(lists):
        n_combo = len(combo)
        for a in range(n_combo):
            env_a, idx_a = combo[a]
            for b in range(a + 1, n_combo):
                env_b, idx_b = combo[b]
                if idx_a == idx_b:
                    for k1, v1 in env_a.mapping.items():
                        if v1 is None:
                            continue
                        for k2, v2 in env_b.mapping.items():
                            if v2 is None:
                                continue
                            if k1 != k2 and v1 == v2:
                                return

        merged = Environment.empty()
        for env, _ in combo:
            next_env = merged.merge(env, tree=tree)
            if next_env is None:
                return
            merged = next_env

        max_idx = max((idx for _, idx in combo), default=0)
        start_k = max_idx + 1 if is_stmt else max_idx
        for k in range(start_k, p + 1):
            results.append((merged, k))
        return

    for item in lists[depth]:
        combo.append(item)
        _cartesian_and(lists, depth + 1, combo, p, is_stmt, tree, results)
        combo.pop()


def and_operator(
    transformations: dict[str, PDA],
    siblings: list[NodeId],
    m_sub: Environment,
    p: int,
    catalog: SubPatternCatalog,
    tree: TreeArena,
    processor: BaseProcessor | None = None,
) -> list[tuple[Environment, int]]:
    """Evaluate an ``AND`` subpattern requiring every transformation branch to match."""
    results: list[tuple[Environment, int]] = []
    is_stmt = bool(siblings) and tree.is_stmt(siblings[0])
    all_matches: list[list[tuple[Environment, int]]] = [
        search(tau, siblings, m_sub, catalog, tree, processor=processor)
        for tau in transformations.values()
    ]
    if not all_matches or any(not m for m in all_matches):
        return results

    combo: list[tuple[Environment, int]] = []
    _cartesian_and(all_matches, 0, combo, p, is_stmt, tree, results)
    return _dedup_ordered(results)


def eval_operator(
    op: SubPatternKind,
    transformations: dict[str, PDA],
    tree: TreeArena,
    node_id: NodeId,
    m_sub: Environment,
    catalog: SubPatternCatalog,
    processor: BaseProcessor | None = None,
) -> list[tuple[Environment, int]]:
    """Dispatch subpattern evaluation to the operator corresponding to ``op``."""
    siblings = get_siblings(tree, node_id)
    p = max(0, len(siblings) - 1)
    if op == SubPatternKind.OR:
        return or_operator(
            transformations, siblings, m_sub, p, catalog, tree, processor=processor
        )
    if op == SubPatternKind.AND:
        return and_operator(
            transformations, siblings, m_sub, p, catalog, tree, processor=processor
        )
    return not_operator(
        transformations, siblings, m_sub, p, catalog, tree, processor=processor
    )


def call_subpattern(
    subpattern: SubPattern,
    tree: TreeArena,
    current_node: NodeId,
    caller_env: Environment,
    args: list[str],
    catalog: SubPatternCatalog,
    context_type: str | None = None,
    call_id: int | None = None,
    processor: BaseProcessor | None = None,
) -> list[tuple[Environment, int]]:
    """Resolve and evaluate a subpattern call at ``current_node`` within ``caller_env``.

    Delegates cache lookup and on-the-fly compilation to
    ``SubPatternCatalog.resolve_compiled`` using ``processor`` (falling back to
    ``tree.language`` when ``processor`` is omitted).
    """
    subpattern_name = subpattern.name
    node_kind = tree.nodes[current_node].kind
    ctx_kind = context_type if context_type is not None else node_kind

    parent_id = tree.parent(current_node)
    ctx = SubPatternCallContext(
        ast_ctx_kind=ctx_kind,
        is_statement_site=tree.is_stmt(current_node),
        is_parameter_site=parent_id is not None and tree.nodes[parent_id].kind == "parameters",
        body_stmts=None,
        args=list(args),
        call_id=call_id,
    )
    transformations = catalog.resolve_compiled(
        subpattern_name,
        ctx,
        node_kind=node_kind,
        processor=processor,
        language=tree.language,
    )

    if subpattern.body_var is not None:
        m_map = dict(caller_env.mapping)
        for arg in args:
            m_map.setdefault(arg, None)
        m_sub = Environment.from_dict(m_map)
    else:
        m_map = {u: None for u in subpattern.args_order}
        for formal, caller_arg in zip(subpattern.args_order, args):
            bound = caller_env.get(caller_arg)
            if bound is not None:
                m_map[formal] = bound
        m_sub = Environment.from_dict(m_map)

    results = eval_operator(
        subpattern.kind,
        transformations,
        tree,
        current_node,
        m_sub,
        catalog,
        processor=processor,
    )
    if not results:
        return []

    new_envs: list[tuple[Environment, int]] = []
    for new_env, k in results:
        if subpattern.kind == SubPatternKind.NOT:
            merged: Environment | None = caller_env
        elif subpattern.body_var is not None:
            filtered = {
                var: val for var, val in new_env.mapping.items() if not var.startswith("__")
            }
            merged = caller_env.merge(Environment.from_dict(filtered), tree=tree)
        else:
            exported: dict[str, object] = {}
            for caller_arg, formal in zip(args, subpattern.args_order):
                if formal in new_env.mapping:
                    exported[caller_arg] = new_env.mapping[formal]
            for var, val in new_env.mapping.items():
                if var not in subpattern.args_order:
                    exported[var] = val
            merged = caller_env.merge(Environment.from_dict(exported), tree=tree)

        if merged is not None:
            new_envs.append((merged, k))

    return new_envs


__all__ = [
    "and_operator",
    "call_subpattern",
    "eval_base",
    "eval_operator",
    "get_siblings",
    "not_operator",
    "or_operator",
    "search",
    "tau_calls_not",
]
