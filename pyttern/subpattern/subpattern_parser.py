"""Thin Rust-backed subpattern parsing helpers & editor completions."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pyttern._rust import inspect_subpatterns_json
from pyttern.editor_support import get_editor_completions
from pyttern.language_processors.languages import Languages


@dataclass
class ParsedSubPatternInfo:
    """Lightweight subpattern descriptor produced from Rust `.myt` parsing."""

    name: str
    type: str
    args_order: list[str] = field(default_factory=list)
    body_var: str | None = None
    code: str = ""
    transformations: dict[str, str] = field(default_factory=dict)


def _decode_info(raw_json: str) -> list[ParsedSubPatternInfo]:
    items = json.loads(raw_json)
    return [
        ParsedSubPatternInfo(
            name=str(item["name"]),
            type=str(item["type"]),
            args_order=list(item.get("args_order", [])),
            body_var=item.get("body_var"),
            code=str(item.get("code", "")),
            transformations={t: t for t in item.get("transformations", [])},
        )
        for item in items
    ]


def parse_subpattern_from_file(
    file_path: str | Path,
    language: Languages | str = Languages.PYTHON,
) -> list[ParsedSubPatternInfo]:
    """Parse `.myt` subpatterns from a file via Rust."""
    del language
    return _decode_info(inspect_subpatterns_json(str(file_path), True))


def parse_subpattern_from_string(
    code: str,
    language: Languages | str = Languages.PYTHON,
) -> list[ParsedSubPatternInfo]:
    """Parse `.myt` subpatterns from a string via Rust."""
    del language
    return _decode_info(inspect_subpatterns_json(code, False))


def get_completions(code: str, line: int, character: int) -> list[dict[str, str]]:
    """Compute editor completion items for `.myt` subpattern files."""
    return get_editor_completions(code, line, character, mode="subpattern")
