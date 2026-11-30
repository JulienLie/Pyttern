from __future__ import annotations

from typing import Any, Optional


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


class RustMatch:
    n_step: int
    bindings: dict[str, Optional[RustNode]]

    def __repr__(self) -> str: ...


class RustMatchResult:
    matched: bool
    name: str
    matches: list[RustMatch]
    children: list[RustMatchResult]
    is_composite: bool

    def __bool__(self) -> bool: ...
    def count(self) -> int: ...
    @property
    def leaf_results(self) -> list[RustMatchResult]: ...
    @property
    def bindings(self) -> list[dict[str, Optional[RustNode]]]: ...
    @property
    def binding(self) -> Optional[dict[str, Optional[RustNode]]]: ...


class RustCatalog:
    def __init__(self) -> None: ...
    def load_string(self, code: str, override_existing: bool = True) -> list[str]: ...
    def load_file(self, path: str, override_existing: bool = True) -> list[str]: ...
    def names(self) -> list[str]: ...
    def remove(self, name: str) -> bool: ...
    def clear(self) -> None: ...


class RustCompiledPattern:
    def __init__(
        self,
        pattern: str,
        name: Optional[str] = None,
        catalog: Optional[RustCatalog] = None,
        prune_type_annotations: bool = True,
        language: str = "python",
    ) -> None: ...
    @property
    def name(self) -> str: ...
    def match_code(self, code: str, stop_at_first: bool = False) -> RustMatchResult: ...
    def match_batch(
        self,
        codes: list[str],
        stop_at_first: bool = False,
        parallel: bool = True,
    ) -> list[RustMatchResult]: ...
    def to_pda_json(self) -> str: ...
    def to_swagger_pda_json(self) -> str: ...


class RustPattern:
    @staticmethod
    def compile(
        source: str,
        language: str = "python",
        name: Optional[str] = None,
        catalog: Optional[RustCatalog] = None,
        prune_type_annotations: bool = True,
    ) -> RustPattern: ...
    @staticmethod
    def compile_dir(
        path: str,
        language: str = "python",
        op: str = "and",
        name: Optional[str] = None,
        catalog: Optional[RustCatalog] = None,
        prune_type_annotations: bool = True,
    ) -> RustPattern: ...
    @staticmethod
    def compile_json(
        json_str: str,
        language: str = "python",
        catalog: Optional[RustCatalog] = None,
        prune_type_annotations: bool = True,
    ) -> RustPattern: ...
    @property
    def name(self) -> str: ...
    @property
    def is_composite(self) -> bool: ...
    def matches(self, target: str, stop_at_first: Optional[bool] = None) -> RustMatchResult: ...
    def match_batch(
        self,
        codes: list[str],
        stop_at_first: Optional[bool] = None,
        parallel: bool = True,
    ) -> list[RustMatchResult]: ...


class RustPytternMatcher:
    def __init__(
        self,
        match_details: bool = False,
        stop_at_first: Optional[bool] = None,
        catalog: Optional[RustCatalog] = None,
        prune_type_annotations: bool = True,
    ) -> None: ...
    @property
    def match_details(self) -> bool: ...
    @property
    def stop_at_first(self) -> bool: ...
    def match_target(self, pattern: str, code: str, lang: str) -> RustMatchResult: ...
    def match_file_matrix(
        self,
        pattern_paths: list[str],
        code_paths: list[str],
    ) -> dict[str, dict[str, RustMatchResult]]: ...


def parse_tree_json(
    code: str, lang: str = "python", prune_type_annotations: bool = True
) -> str: ...


def compile_pda_json(
    pattern: str,
    lang: str = "python",
    catalog: Optional[RustCatalog] = None,
    prune_type_annotations: bool = True,
) -> str: ...


def match_with_trace_json(
    pattern: str,
    code: str,
    lang: str = "python",
    catalog: Optional[RustCatalog] = None,
    prune_type_annotations: bool = True,
) -> str: ...


def validate_syntax(code: str, lang: str = "python") -> Optional[dict[str, Any]]: ...


def try_detect_language(code: str) -> str: ...


def inspect_subpatterns_json(source: str, is_file: bool) -> str: ...
