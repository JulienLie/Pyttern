from __future__ import annotations

from typing import Optional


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


class RustCatalog:
    def __init__(self) -> None: ...
    def load_string(self, code: str, override_existing: bool = True) -> list[str]: ...
    def load_file(self, path: str, override_existing: bool = True) -> list[str]: ...
    def names(self) -> list[str]: ...
    def clear(self) -> None: ...


class RustCompiledPattern:
    def __init__(
        self,
        pattern: str,
        name: Optional[str] = None,
        catalog: Optional[RustCatalog] = None,
        prune_type_annotations: bool = True,
    ) -> None: ...
    def match_code(self, code: str, stop_at_first: bool = False) -> RustMatchResult: ...
    def match_batch(
        self,
        codes: list[str],
        stop_at_first: bool = False,
        parallel: bool = True,
    ) -> list[RustMatchResult]: ...
    def to_pda_json(self) -> str: ...
