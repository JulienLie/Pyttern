from __future__ import annotations

from pathlib import Path
from typing import Any, Optional, Sequence, Union


class RustNode:
    kind: str
    text: str
    start_line: int
    start_col: int
    end_line: int
    end_col: int

    def getText(self) -> str: ...
    def __str__(self) -> str: ...
    def __repr__(self) -> str: ...
    def __eq__(self, other: object) -> bool: ...
    def __hash__(self) -> int: ...


class Match:
    n_step: int
    bindings: dict[str, Optional[RustNode]]

    def __init__(
        self,
        n_step: int = 0,
        bindings: Optional[dict[str, Optional[RustNode]]] = None,
    ) -> None: ...
    @property
    def binding(self) -> dict[str, Optional[RustNode]]: ...
    def __repr__(self) -> str: ...


class MatchSet:
    matches: list[Match]

    def __init__(self, matches: Optional[list[Match]] = None) -> None: ...
    def count(self) -> int: ...
    def __len__(self) -> int: ...
    def __bool__(self) -> bool: ...
    def __repr__(self) -> str: ...


class MatchResult:
    matched: bool
    name: str
    matches: Optional[MatchSet]
    children: tuple[MatchResult, ...]

    def __init__(
        self,
        matched: bool,
        name: str,
        matches: Optional[MatchSet] = None,
        children: Optional[Sequence[MatchResult]] = None,
    ) -> None: ...
    def __bool__(self) -> bool: ...
    def count(self) -> int: ...
    @property
    def leaf_results(self) -> list[MatchResult]: ...
    @property
    def bindings(self) -> list[dict[str, Optional[RustNode]]]: ...
    @property
    def binding(self) -> Optional[dict[str, Optional[RustNode]]]: ...
    def __getitem__(self, key: str) -> Any: ...
    def to_dict(self) -> dict[str, Any]: ...
    def __repr__(self) -> str: ...


class ParsedSubPatternInfo:
    name: str
    type: str
    args_order: list[str]
    body_var: Optional[str]
    code: str
    transformations: dict[str, str]

    def __init__(
        self,
        name: str,
        type: str = "AND",
        args_order: Optional[list[str]] = None,
        body_var: Optional[str] = None,
        code: str = "",
        transformations: Optional[dict[str, str]] = None,
    ) -> None: ...


class SubPatternCatalog:
    def __init__(self) -> None: ...
    def register(self, subpattern: Any, override: bool = True) -> list[str]: ...
    def load_file(
        self, file_path: Union[str, Path], language: Any = None, override: bool = True
    ) -> list[ParsedSubPatternInfo]: ...
    def load_string(
        self, code: str, language: Any = None, override: bool = True
    ) -> list[ParsedSubPatternInfo]: ...
    def remove(self, name: str) -> bool: ...
    def clear(self) -> None: ...
    def clear_cache(self) -> None: ...
    def names(self) -> list[str]: ...
    def keys(self) -> list[str]: ...
    def get(self, name: str, default: Any = None) -> Any: ...
    def __contains__(self, name: object) -> bool: ...
    def __len__(self) -> int: ...


class CompiledPattern:
    name: str
    language: Any

    def __init__(self, name: str = "unnamed", language: Any = None) -> None: ...
    def matches(self, target: Any, stop_at_first: Optional[bool] = None) -> MatchResult: ...


class LeafPattern(CompiledPattern):
    catalog: Optional[SubPatternCatalog]

    @property
    def pda(self) -> dict[str, Any]: ...
    def to_pda_json(self) -> str: ...
    def to_swagger_pda_json(self) -> str: ...
    def match_batch(
        self, codes: list[str], stop_at_first: Optional[bool] = None, parallel: bool = True
    ) -> list[MatchResult]: ...
    def __repr__(self) -> str: ...


class CompositePattern(CompiledPattern):
    children: tuple[CompiledPattern, ...]

    def __repr__(self) -> str: ...


class AndPattern(CompositePattern):
    def __init__(
        self,
        children: Sequence[CompiledPattern] = (),
        name: str = "and",
        language: Any = None,
    ) -> None: ...


class OrPattern(CompositePattern):
    def __init__(
        self,
        children: Sequence[CompiledPattern] = (),
        name: str = "or",
        language: Any = None,
    ) -> None: ...


class NotPattern(CompositePattern):
    def __init__(
        self,
        child_or_children: Union[CompiledPattern, Sequence[CompiledPattern], None] = None,
        name: str = "not",
        language: Any = None,
        *,
        child: Optional[CompiledPattern] = None,
        children: Optional[Sequence[CompiledPattern]] = None,
    ) -> None: ...
    @property
    def child(self) -> Optional[CompiledPattern]: ...


class PatternCompiler:
    language: Any
    catalog: SubPatternCatalog
    prune_type_annotations: bool

    def __init__(
        self,
        language: Any = None,
        catalog: Optional[SubPatternCatalog] = None,
        prune_type_annotations: bool = True,
    ) -> None: ...
    def compile_code(self, code: str, name: Optional[str] = None) -> LeafPattern: ...
    def compile_file(self, file_path: Union[str, Path], name: Optional[str] = None) -> LeafPattern: ...
    def compile_dir(
        self, path: Union[str, Path], op: str = "and", name: Optional[str] = None
    ) -> CompositePattern: ...
    def compile_json(
        self, pattern_json: Union[dict[str, Any], str], lang: Any = None
    ) -> CompiledPattern: ...
    def compile(
        self, source: Union[str, Path, dict[str, Any]], name: Optional[str] = None
    ) -> CompiledPattern: ...


class PytternMatcher:
    match_details: bool
    stop_at_first: bool
    catalog: SubPatternCatalog
    prune_type_annotations: bool

    def __init__(
        self,
        match_details: bool = False,
        stop_at_first: Optional[bool] = None,
        catalog: Optional[SubPatternCatalog] = None,
        prune_type_annotations: bool = True,
    ) -> None: ...
    def match(
        self,
        pattern_path: Union[str, Path],
        code_path: Union[str, Path],
        lang: Any,
    ) -> Any: ...
    def match_wildcards(
        self,
        pattern_path: Union[str, Path],
        code_path: Union[str, Path],
    ) -> dict[str, dict[str, Any]]: ...


def parse_tree_json(
    code: str, lang: str = "python", prune_type_annotations: bool = True
) -> str: ...


def compile_pda_json(
    pattern: str,
    lang: str = "python",
    catalog: Optional[SubPatternCatalog] = None,
    prune_type_annotations: bool = True,
) -> str: ...


def match_with_trace_json(
    pattern: str,
    code: str,
    lang: str = "python",
    catalog: Optional[SubPatternCatalog] = None,
    prune_type_annotations: bool = True,
) -> str: ...


def validate_syntax(code: str, lang: str = "python") -> Optional[dict[str, Any]]: ...


def try_detect_language(code: str) -> str: ...


def parse_subpattern_from_file(
    source: Union[str, Path], language: Any = None
) -> list[ParsedSubPatternInfo]: ...


def parse_subpattern_from_string(
    code: str, language: Any = None
) -> list[ParsedSubPatternInfo]: ...
