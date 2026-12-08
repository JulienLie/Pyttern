"""Subpattern definition parser for `.myt` files using `tree-sitter-pyttern` and `TreeArena`."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from ..language_processors.languages import Languages
from ..treesitter.tree_arena import NodeId, TreeArena
from .SubPattern import (
    AndSubPattern,
    BaseSubPattern,
    NotSubPattern,
    OrSubPattern,
    SubPatternArg,
    SubPatternKind,
)

if TYPE_CHECKING:
    from .catalog import SubPatternCatalog


def parse_subpattern_from_string(
    code: str,
    language: Languages = Languages.PYTHON,
    override: bool = True,
    catalog: SubPatternCatalog | None = None,
) -> list[BaseSubPattern]:
    """Parse all subpattern definitions from a `.myt` source string."""
    if language != Languages.PYTHON:
        raise NotImplementedError("Subpatterns are only supported for Python.")
    normalized = code.strip() + "\n"
    arena = TreeArena.parse_for_language(normalized, Languages.PYTHON)
    defs: list[BaseSubPattern] = []

    for child_id in arena.nodes[arena.root].children:
        if arena.nodes[child_id].kind == "subpattern_statements":
            subp = _extract_subpattern(arena, child_id)
            if catalog is not None:
                catalog.register(subp, override=override)
            defs.append(subp)
    return defs


def parse_subpattern_from_file(
    file: str | Path,
    language: Languages = Languages.PYTHON,
    override: bool = True,
    catalog: SubPatternCatalog | None = None,
) -> list[BaseSubPattern]:
    """Parse all subpattern definitions from a `.myt` file."""
    content = Path(file).read_text(encoding="utf-8")
    return parse_subpattern_from_string(
        content, language=language, override=override, catalog=catalog
    )


def _extract_subpattern(arena: TreeArena, stmts_id: NodeId) -> BaseSubPattern:
    stmts_node = arena.nodes[stmts_id]
    def_id = next(
        (cid for cid in stmts_node.children if arena.nodes[cid].kind == "subpattern_definition"),
        None,
    )
    if def_id is None:
        raise ValueError("Missing subpattern_definition inside subpattern_statements")

    name, kind, args, body_var = _extract_header(arena, def_id)

    transformations: dict[str, TreeArena] = {}
    for cid in stmts_node.children:
        if arena.nodes[cid].kind == "transformation":
            t_name, stmt_arena = _extract_transformation(arena, cid)
            transformations[t_name] = stmt_arena

    code = arena.text(stmts_id).strip()
    cls_map: dict[SubPatternKind, type[BaseSubPattern]] = {
        SubPatternKind.AND: AndSubPattern,
        SubPatternKind.OR: OrSubPattern,
        SubPatternKind.NOT: NotSubPattern,
    }
    cls = cls_map[kind]
    return cls(
        name=name,
        args=args,
        transformations=transformations,
        code=code,
        body_var=body_var,
        kind=kind,
    )


def _extract_header(
    arena: TreeArena, def_id: NodeId
) -> tuple[str, SubPatternKind, list[SubPatternArg], str | None]:
    inner_id = next(
        (cid for cid in arena.nodes[def_id].children if arena.nodes[cid].is_named),
        None,
    )
    if inner_id is None:
        raise ValueError("Empty subpattern_definition")

    inner = arena.nodes[inner_id]
    if inner.kind == "compound_subpattern":
        simple_id = next(
            (cid for cid in inner.children if arena.nodes[cid].kind == "simple_subpattern"),
            None,
        )
        if simple_id is None:
            raise ValueError("Missing simple_subpattern inside compound_subpattern")
        name, kind, args = _extract_simple_header(arena, simple_id)

        body_id = next(
            (cid for cid in inner.children if arena.nodes[cid].kind == "block"),
            None,
        )
        if body_id is None:
            raise ValueError("Missing body wildcard after ':' in compound_subpattern")
        body_text = arena.text(body_id).strip()
        body_var = body_text[1:].strip() if body_text.startswith("?") else body_text
        return (name, kind, args, body_var)

    if inner.kind == "simple_subpattern":
        name, kind, args = _extract_simple_header(arena, inner_id)
        return (name, kind, args, None)

    raise ValueError(f"Unexpected subpattern header node '{inner.kind}'")


def _extract_simple_header(
    arena: TreeArena, simple_id: NodeId
) -> tuple[str, SubPatternKind, list[SubPatternArg]]:
    simple = arena.nodes[simple_id]
    type_id = next(
        (cid for cid in simple.children if arena.nodes[cid].kind == "subpattern_type"),
        None,
    )
    if type_id is None:
        raise ValueError("Missing subpattern_type")
    op_str = arena.text(type_id).strip()
    if op_str == "&":
        kind = SubPatternKind.AND
    elif op_str == "|":
        kind = SubPatternKind.OR
    elif op_str == "!":
        kind = SubPatternKind.NOT
    else:
        raise ValueError(f"Unknown subpattern operator: {op_str}")

    name_id = next(
        (cid for cid in simple.children if arena.nodes[cid].field_name == "name"),
        None,
    )
    if name_id is None:
        raise ValueError("Missing subpattern name")
    name = arena.text(name_id).strip()

    args: list[SubPatternArg] = []
    args_id = next(
        (cid for cid in simple.children if arena.nodes[cid].kind == "subpattern_args"),
        None,
    )
    if args_id is not None:
        for arg_id in arena.nodes[args_id].children:
            if arena.nodes[arg_id].kind == "subpattern_arg":
                args.append(_extract_arg(arena, arg_id))
    return (name, kind, args)


def _extract_arg(arena: TreeArena, arg_id: NodeId) -> SubPatternArg:
    arg = arena.nodes[arg_id]
    param_id = next(
        (cid for cid in arg.children if arena.nodes[cid].is_named),
        None,
    )
    if param_id is None:
        raise ValueError("Empty subpattern_arg")
    raw = arena.text(param_id).strip()
    name = raw[1:].strip() if raw.startswith("?") else raw
    has_default = any(
        not arena.nodes[cid].is_named and arena.text(cid).strip() == "=" for cid in arg.children
    )
    return SubPatternArg(name=name, has_default=has_default)


def _extract_transformation(arena: TreeArena, trans_id: NodeId) -> tuple[str, TreeArena]:
    trans = arena.nodes[trans_id]
    name_id = next(
        (cid for cid in trans.children if arena.nodes[cid].field_name == "name"),
        None,
    )
    if name_id is None:
        raise ValueError("Missing transformation name")
    name = arena.text(name_id).strip()

    stmt_id = next(
        (cid for cid in trans.children if cid != name_id and arena.nodes[cid].is_named),
        None,
    )
    if stmt_id is None:
        raise ValueError(f"Missing statement body in transformation '{name}'")
    return (name, arena.extract_subtree_arena(stmt_id))


__all__ = [
    "get_completions",
    "parse_diagnostics",
    "parse_subpattern_from_file",
    "parse_subpattern_from_string",
]


def parse_diagnostics(code: str) -> list[dict[str, object]]:
    """Run Tree-sitter syntax diagnostics for subpattern code."""
    from ..editor_support import run_diagnostics

    return run_diagnostics(code, entry_rule="subpattern_input", language=Languages.PYTHON)


def get_completions(code: str, line: int, character: int) -> list[dict[str, str]]:
    """Return auto-completion items for subpattern definitions."""
    from ..editor_support import get_editor_completions

    return get_editor_completions(code, line, character, mode="subpattern")
