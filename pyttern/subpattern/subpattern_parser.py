"""Direct Rust subpattern parser & completion helpers."""
from __future__ import annotations

from pyttern._rust import (
    ParsedSubPatternInfo,
    parse_subpattern_from_file,
    parse_subpattern_from_string,
)
from pyttern.editor_support import get_editor_completions


def get_completions(code: str, line: int, character: int) -> list[dict[str, str]]:
    """Compute editor completion items for `.myt` subpattern files."""
    return get_editor_completions(code, line, character, mode="subpattern")


__all__ = [
    "ParsedSubPatternInfo",
    "parse_subpattern_from_file",
    "parse_subpattern_from_string",
    "get_completions",
]
