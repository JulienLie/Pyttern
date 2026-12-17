"""Flat arena Concrete Syntax Tree (CST) built from Tree-sitter grammars.

Every node is stored in a contiguous list (`nodes: list[NodeData]`) indexed by `NodeId` (`int`),
mirroring Rust's `TreeArena` for O(1) parent, left-child, and right-sibling navigation in the
PDA simulator as well as lightweight cloning/mutation for pruning and subpattern substitution.
"""

from __future__ import annotations

import warnings
from typing import Any

import tree_sitter
from loguru import logger

from ..language_processors.languages import Languages
from .syntax_config import DEFAULT_SYNTAX_CONFIG, TreeSyntaxConfig

NodeId = int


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


def get_ts_parser(language: str | Languages) -> tree_sitter.Parser:
    """Return the cached tree-sitter Parser for ``language`` from the language registry.

    Args:
        language: Registered language name, alias, or ``Languages`` member.

    Returns:
        Cached ``tree_sitter.Parser`` instance for the language.
    """
    from ..language_processors.registry import get_ts_parser as _registry_get_ts_parser

    return _registry_get_ts_parser(language)


def _resolve_syntax_config(language: str, syntax: TreeSyntaxConfig | None) -> TreeSyntaxConfig:
    if syntax is not None:
        return syntax
    try:
        from ..language_processors.registry import get_language_spec

        return get_language_spec(language).syntax
    except ValueError:
        return DEFAULT_SYNTAX_CONFIG


class NodeData:
    """A single node stored inside a `TreeArena`."""

    __slots__ = (
        "id",
        "kind",
        "is_named",
        "is_terminal",
        "text",
        "start_byte",
        "end_byte",
        "start_line",
        "start_col",
        "end_line",
        "end_col",
        "parent",
        "children",
        "sibling_index",
        "field_name",
        "is_block_end",
    )

    def __init__(
        self,
        id: NodeId,
        kind: str,
        is_named: bool,
        is_terminal: bool,
        text: str,
        start_byte: int = 0,
        end_byte: int = 0,
        start_line: int = 0,
        start_col: int = 0,
        end_line: int = 0,
        end_col: int = 0,
        parent: NodeId | None = None,
        children: list[NodeId] | None = None,
        sibling_index: int = 0,
        field_name: str | None = None,
        is_block_end: bool = False,
    ) -> None:
        self.id: NodeId = id
        self.kind: str = kind
        self.is_named: bool = is_named
        self.is_terminal: bool = is_terminal
        self.text: str = text
        self.start_byte: int = start_byte
        self.end_byte: int = end_byte
        self.start_line: int = start_line
        self.start_col: int = start_col
        self.end_line: int = end_line
        self.end_col: int = end_col
        self.parent: NodeId | None = parent
        self.children: list[NodeId] = children if children is not None else []
        self.sibling_index: int = sibling_index
        self.field_name: str | None = field_name
        self.is_block_end: bool = is_block_end

    def copy(self, new_id: NodeId) -> NodeData:
        """Create a shallow copy of this node with a new ID and empty parent/children."""
        return NodeData(
            id=new_id,
            kind=self.kind,
            is_named=self.is_named,
            is_terminal=self.is_terminal,
            text=self.text,
            start_byte=self.start_byte,
            end_byte=self.end_byte,
            start_line=self.start_line,
            start_col=self.start_col,
            end_line=self.end_line,
            end_col=self.end_col,
            parent=None,
            children=[],
            sibling_index=0,
            field_name=self.field_name,
            is_block_end=self.is_block_end,
        )

    def __repr__(self) -> str:
        return f"NodeData(id={self.id}, kind={self.kind!r}, text={self.text!r})"


class ArenaNodeRef:
    """Lightweight read-only view referencing a single node inside a `TreeArena`.

    Exposed in `Match` results and visualization helpers for convenient attribute access
    (`kind`, `text`, `start_line`, `end_line`, `children`, etc.) while keeping the core
    engine strictly index-based.
    """

    __slots__ = ("arena", "node_id")

    def __init__(self, arena: TreeArena, node_id: NodeId) -> None:
        self.arena = arena
        self.node_id = node_id

    @property
    def data(self) -> NodeData:
        return self.arena.nodes[self.node_id]

    @property
    def kind(self) -> str:
        return self.arena.nodes[self.node_id].kind

    @property
    def text(self) -> str:
        return self.arena.nodes[self.node_id].text

    @property
    def start_line(self) -> int:
        return self.arena.nodes[self.node_id].start_line

    @property
    def start_col(self) -> int:
        return self.arena.nodes[self.node_id].start_col

    @property
    def end_line(self) -> int:
        return self.arena.nodes[self.node_id].end_line

    @property
    def end_col(self) -> int:
        return self.arena.nodes[self.node_id].end_col

    @property
    def line(self) -> int:
        return self.arena.nodes[self.node_id].start_line

    @property
    def children(self) -> list[ArenaNodeRef]:
        return [ArenaNodeRef(self.arena, cid) for cid in self.arena.nodes[self.node_id].children]

    def getText(self) -> str:
        return self.arena.nodes[self.node_id].text

    def __eq__(self, other: object) -> bool:
        if isinstance(other, ArenaNodeRef):
            return self.arena is other.arena and self.node_id == other.node_id
        return NotImplemented

    def __hash__(self) -> int:
        return hash((id(self.arena), self.node_id))

    def __repr__(self) -> str:
        n = self.arena.nodes[self.node_id]
        return f"ArenaNodeRef(id={self.node_id}, kind={n.kind!r}, line={n.start_line})"


class TreeArena:
    """Arena-allocated CST representation supporting O(1) PDA navigation and structural comparison."""

    __slots__ = ("source", "language", "nodes", "root", "syntax")

    def __init__(
        self,
        source: str,
        language: str | Languages,
        nodes: list[NodeData],
        root: NodeId = 0,
        syntax: TreeSyntaxConfig | None = None,
    ) -> None:
        self.source: str = source
        self.language: str = language.value if isinstance(language, Languages) else str(language)
        self.nodes: list[NodeData] = nodes
        self.root: NodeId = root
        self.syntax: TreeSyntaxConfig = _resolve_syntax_config(self.language, syntax)

    @classmethod
    def parse(cls, source: str) -> TreeArena:
        """Parse Python source code or a Pyttern pattern string (deprecated).

        Deprecated:
            Use ``TreeArena.parse_for_language()`` or ``TreeArena.parse_with()`` instead.
        """
        warnings.warn(
            "TreeArena.parse() is deprecated; use TreeArena.parse_for_language() or TreeArena.parse_with() instead.",
            DeprecationWarning,
            stacklevel=2,
        )
        return cls.parse_for_language(source, Languages.PYTHON)

    @classmethod
    def parse_for_language(cls, source: str, language: str | Languages) -> TreeArena:
        """Parse source or pattern code for any registered language.

        Args:
            source: Source or pattern text to parse.
            language: Registered language identifier, alias, or ``Languages`` member.

        Returns:
            Flattened ``TreeArena`` configured with the language's ``TreeSyntaxConfig``.
        """
        from ..language_processors.registry import get_language_spec, get_ts_parser as _get_ts_parser

        spec = get_language_spec(language)
        parser = _get_ts_parser(spec.name)
        return cls.parse_with(
            source=source,
            parser=parser,
            syntax=spec.syntax,
            language=spec.name,
            grammar_name=spec.grammar_name,
        )

    @classmethod
    def parse_with(
        cls,
        source: str,
        parser: tree_sitter.Parser,
        syntax: TreeSyntaxConfig,
        language: str | Languages,
        grammar_name: str | None = None,
    ) -> TreeArena:
        """Parse source code using an explicit Tree-sitter parser and syntax configuration.

        Args:
            source: Source or pattern text to parse.
            parser: Configured ``tree_sitter.Parser`` instance.
            syntax: Declarative ``TreeSyntaxConfig`` governing comment/delimiter filtering
                and statement classification.
            language: Language identifier stored on the resulting ``TreeArena``.
            grammar_name: Optional grammar label used in syntax error messages.

        Returns:
            Flattened ``TreeArena`` with recomputed sibling indices.

        Raises:
            SyntaxError: If the Tree-sitter parse tree contains any syntax error.
        """
        lang_name = language.value if isinstance(language, Languages) else str(language)
        label = grammar_name or lang_name
        if _is_debug_enabled():
            logger.debug(f"Parsing source into TreeArena (language={lang_name}, grammar={label})")

        source_bytes = source.encode("utf-8")
        tree = parser.parse(source_bytes)
        root_node = tree.root_node
        if root_node.has_error:
            raise SyntaxError(f"Syntax error while parsing with {label}: {root_node}")

        nodes: list[NodeData] = []
        root = cls._flatten_ts(
            root_node,
            source_bytes,
            None,
            None,
            nodes,
            syntax,
        )
        arena = cls(source=source, language=lang_name, nodes=nodes, root=root, syntax=syntax)
        arena.recompute_sibling_indices(arena.root)
        if _is_debug_enabled():
            logger.debug(f"Flattened TreeArena with {len(nodes)} nodes (language={lang_name})")
        return arena

    @classmethod
    def _flatten_ts(
        cls,
        ts_node: tree_sitter.Node,
        source_bytes: bytes,
        parent: NodeId | None,
        field_name: str | None,
        nodes: list[NodeData],
        syntax: TreeSyntaxConfig,
    ) -> NodeId:
        idx = len(nodes)
        start_row, start_col = ts_node.start_point
        end_row, end_col = ts_node.end_point
        start_byte = ts_node.start_byte
        end_byte = ts_node.end_byte
        raw_text = source_bytes[start_byte:end_byte].decode("utf-8")
        is_named = ts_node.is_named
        parent_kind = ts_node.type

        if _is_trace_enabled():
            logger.trace(f"Flatten node id={idx} kind={parent_kind!r} parent={parent}")

        node = NodeData(
            id=idx,
            kind=parent_kind,
            is_named=is_named,
            is_terminal=ts_node.child_count == 0,
            text=raw_text,
            start_byte=start_byte,
            end_byte=end_byte,
            start_line=start_row + 1,
            start_col=start_col,
            end_line=end_row + 1,
            end_col=end_col,
            parent=parent,
            children=[],
            sibling_index=0,
            field_name=field_name,
            is_block_end=False,
        )
        nodes.append(node)

        children: list[NodeId] = []
        cursor = ts_node.walk()
        if cursor.goto_first_child():
            while True:
                child = cursor.node
                if child is not None:
                    child_field = cursor.field_name
                    kind = child.type

                    skip = kind in syntax.comment_kinds
                    if not skip and not child.is_named:
                        trimmed = source_bytes[child.start_byte : child.end_byte].decode("utf-8").strip()
                        if not trimmed:
                            skip = True
                        elif (
                            trimmed in syntax.delimiters
                            and (parent_kind, trimmed) not in syntax.kept_delimiters
                        ):
                            skip = True

                    if not skip:
                        child_idx = cls._flatten_ts(
                            child,
                            source_bytes,
                            idx,
                            child_field,
                            nodes,
                            syntax,
                        )
                        children.append(child_idx)
                    elif _is_trace_enabled():
                        logger.trace(f"Skipped node kind={kind!r} under parent={parent_kind!r}")

                if not cursor.goto_next_sibling():
                    break

        if not children:
            node.is_terminal = True
        node.children = children
        return idx

    def recompute_sibling_indices(self, node_id: NodeId) -> None:
        """Recompute `parent` and `sibling_index` recursively from `node_id`."""
        nodes = self.nodes
        stack: list[NodeId] = [node_id]
        while stack:
            cur = stack.pop()
            children = nodes[cur].children
            for i, cid in enumerate(children):
                child = nodes[cid]
                child.parent = cur
                child.sibling_index = i
                if child.children:
                    stack.append(cid)

    def alloc_synthetic(self, kind: str, text: str, is_block_end: bool = False) -> NodeId:
        """Allocate a synthetic node (such as 'BlockEnd' or '<EOF>') into the arena."""
        nid = len(self.nodes)
        self.nodes.append(
            NodeData(
                id=nid,
                kind=kind,
                is_named=not is_block_end and kind != "<EOF>",
                is_terminal=True,
                text=text,
                is_block_end=is_block_end,
            )
        )
        return nid

    def clone_subtree_from(self, src_arena: TreeArena, src_id: NodeId) -> NodeId:
        """Clone a subtree from `src_arena` into `self`, returning the new root `NodeId`."""
        src_node = src_arena.nodes[src_id]
        new_id = len(self.nodes)
        copied = src_node.copy(new_id)
        self.nodes.append(copied)

        new_children: list[NodeId] = []
        for cid in src_node.children:
            new_cid = self.clone_subtree_from(src_arena, cid)
            self.nodes[new_cid].parent = new_id
            new_children.append(new_cid)
        copied.children = new_children
        self.recompute_sibling_indices(new_id)
        return new_id

    def extract_subtree_arena(self, subtree_id: NodeId) -> TreeArena:
        """Extract a detached `TreeArena` rooted at a clone of `subtree_id`."""
        new_arena = TreeArena(
            source=self.source,
            language=self.language,
            nodes=[],
            root=0,
            syntax=self.syntax,
        )
        root = new_arena.clone_subtree_from(self, subtree_id)
        new_arena.root = root
        new_arena.recompute_sibling_indices(root)
        return new_arena

    def clone(self) -> TreeArena:
        """Return a deep copy of this arena."""
        return self.extract_subtree_arena(self.root)

    def node(self, node_id: NodeId) -> NodeData:
        return self.nodes[node_id]

    def parent(self, node_id: NodeId) -> NodeId | None:
        if node_id == self.root:
            return None
        return self.nodes[node_id].parent

    def left_child(self, node_id: NodeId) -> NodeId | None:
        children = self.nodes[node_id].children
        return children[0] if children else None

    def right_sibling(self, node_id: NodeId) -> NodeId | None:
        parent_id = self.parent(node_id)
        if parent_id is None:
            return None
        idx = self.nodes[node_id].sibling_index + 1
        siblings = self.nodes[parent_id].children
        return siblings[idx] if idx < len(siblings) else None

    def skip_siblings(self, node_id: NodeId, skip: int) -> NodeId | None:
        if skip == 0:
            return node_id
        parent_id = self.parent(node_id)
        if parent_id is None:
            return None
        idx = self.nodes[node_id].sibling_index + skip
        siblings = self.nodes[parent_id].children
        return siblings[idx] if idx < len(siblings) else None

    def siblings_from(self, node_id: NodeId) -> list[NodeId]:
        parent_id = self.parent(node_id)
        if parent_id is not None:
            idx = self.nodes[node_id].sibling_index
            return list(self.nodes[parent_id].children[idx:])
        return [node_id]

    def is_stmt(self, node_id: NodeId) -> bool:
        """Return True when `node_id` is a skippable statement/declaration inside its enclosing scope."""
        n = self.nodes[node_id]
        if n.is_block_end or n.kind == "<EOF>" or n.kind in self.syntax.non_stmt_kinds:
            return False
        parent_id = n.parent
        parent_kind = self.nodes[parent_id].kind if parent_id is not None else None
        return parent_kind in self.syntax.stmt_parent_kinds

    def text(self, node_id: NodeId) -> str:
        return self.nodes[node_id].text

    def getText(self) -> str:
        return self.nodes[self.root].text

    def structurally_equal(self, a: NodeId, b: NodeId) -> bool:
        """Structural and value equivalence between two nodes in the same arena."""
        if a == b:
            return True
        nodes = self.nodes
        na = nodes[a]
        nb = nodes[b]
        if na.kind != nb.kind or len(na.children) != len(nb.children):
            return False
        if not na.children:
            return na.text.strip() == nb.text.strip()
        return all(self.structurally_equal(ca, cb) for ca, cb in zip(na.children, nb.children))

    def rename_vars(self, root_id: NodeId, var_map: dict[str, str]) -> None:
        """Rename `var_wildcard` nodes inside a subtree according to `var_map`."""
        if not var_map:
            return
        nodes = self.nodes
        stack: list[NodeId] = [root_id]
        while stack:
            cur = stack.pop()
            node = nodes[cur]
            if node.kind == "var_wildcard":
                raw = node.text.strip()
                old_name = raw[1:].strip() if raw.startswith("?") else raw
                new_name = var_map.get(old_name)
                if new_name is not None:
                    node.text = f"?{new_name}"
                    if node.children:
                        nodes[node.children[0]].text = new_name
            stack.extend(node.children)

    def isolate_internal_wildcards(
        self,
        root_id: NodeId,
        formal_params: set[str],
        body_var: str | None,
        call_id: int,
    ) -> None:
        """Isolate internal `var_wildcard` nodes not in `formal_params` or `body_var`."""
        nodes = self.nodes
        stack: list[NodeId] = [root_id]
        while stack:
            cur = stack.pop()
            node = nodes[cur]
            if node.kind == "var_wildcard":
                raw = node.text.strip()
                var_name = raw[1:].strip() if raw.startswith("?") else raw
                is_formal = var_name in formal_params
                is_body = body_var == var_name
                if not is_formal and not is_body and not var_name.startswith("__"):
                    isolated = f"__{var_name}_{call_id}"
                    node.text = f"?{isolated}"
                    if node.children:
                        nodes[node.children[0]].text = isolated
            stack.extend(node.children)

    def to_json_dict(self) -> dict[str, Any]:
        """Serialize the full tree into the OpenAPI `ParseTree` JSON dict format."""
        return self.node_to_json_dict(self.root)

    def node_to_json_dict(self, node_id: NodeId) -> dict[str, Any]:
        """Serialize `node_id` and its descendants into the OpenAPI `ParseTree` JSON dict format."""
        node = self.nodes[node_id]
        if not node.children:
            obj: dict[str, Any] = {
                "name": node.kind,
                "symbol": node.text,
                "children": [],
                "id": node.id,
            }
        else:
            obj = {
                "name": node.kind,
                "children": [self.node_to_json_dict(cid) for cid in node.children],
                "id": node.id,
            }
        if node.start_line > 0:
            obj["start"] = [node.start_line, node.start_col]
            obj["end"] = [node.end_line, node.end_col]
        return obj

    def node_ref(self, node_id: NodeId) -> ArenaNodeRef:
        return ArenaNodeRef(self, node_id)


__all__ = ["ArenaNodeRef", "NodeData", "NodeId", "TreeArena", "get_ts_parser"]
