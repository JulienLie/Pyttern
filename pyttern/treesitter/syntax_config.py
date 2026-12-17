"""Declarative Tree-sitter CST syntax configuration for language-agnostic TreeArena handling."""

from __future__ import annotations

from dataclasses import dataclass

DEFAULT_COMMENT_KINDS: frozenset[str] = frozenset({"comment", "line_comment", "block_comment"})
DEFAULT_DELIMITERS: frozenset[str] = frozenset({"(", ")", "[", "]", "{", "}", ",", ":", ";", "."})


@dataclass(frozen=True)
class TreeSyntaxConfig:
    """Immutable, strictly declarative syntax rules for flattening and inspecting CSTs.

    Attributes:
        comment_kinds: Tree-sitter node kinds stripped during CST flattening.
        delimiters: Unnamed punctuation tokens stripped during CST flattening.
        kept_delimiters: Pairs of ``(parent_kind, delimiter_text)`` retained even when
            ``delimiter_text`` is in ``delimiters`` (for example, ``("block", ";")`` in Java).
        stmt_parent_kinds: Parent node kinds whose direct children are treated as statements
            by ``TreeArena.is_stmt``.
        non_stmt_kinds: Node kinds that are never treated as statements even under a
            statement parent (for example, ``"switch_label"``).
    """

    comment_kinds: frozenset[str] = DEFAULT_COMMENT_KINDS
    delimiters: frozenset[str] = DEFAULT_DELIMITERS
    kept_delimiters: frozenset[tuple[str, str]] = frozenset()
    stmt_parent_kinds: frozenset[str] = frozenset()
    non_stmt_kinds: frozenset[str] = frozenset()

    @staticmethod
    def normalize_source(source: str) -> str:
        """Strip outer whitespace and ensure a trailing newline before parsing."""
        return source.strip() + "\n"


DEFAULT_SYNTAX_CONFIG = TreeSyntaxConfig()

__all__ = [
    "DEFAULT_COMMENT_KINDS",
    "DEFAULT_DELIMITERS",
    "DEFAULT_SYNTAX_CONFIG",
    "TreeSyntaxConfig",
]
