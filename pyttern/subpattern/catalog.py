"""Thin SubPatternCatalog facade backed 100% by Rust (`pyttern._rust.RustCatalog`)."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from pyttern._rust import RustCatalog
from pyttern.language_processors.languages import Languages
from pyttern.subpattern.subpattern_parser import (
    ParsedSubPatternInfo,
    parse_subpattern_from_file,
    parse_subpattern_from_string,
)


class SubPatternCatalog:
    """Explicit registry of parsed `.myt` subpatterns backed by Rust `RustCatalog`."""

    def __init__(self) -> None:
        self._rust_catalog = RustCatalog()

    def register(self, subpattern: Any, override: bool = True) -> list[str]:
        """Register a parsed subpattern descriptor via its `.myt` source code."""
        code = getattr(subpattern, "code", None)
        if not code:
            raise ValueError("Subpattern object must expose '.code'")
        return self._rust_catalog.load_string(str(code), override_existing=override)

    @staticmethod
    def _ensure_supported_language(language: Languages | str) -> None:
        is_java = (isinstance(language, Languages) and language is Languages.JAVA) or (
            isinstance(language, str) and language.strip().lower() in ("java", "jav", "jat")
        )
        if is_java:
            raise NotImplementedError("Subpatterns are not yet supported for Java.")

    def load_file(
        self,
        file_path: str | Path,
        language: Languages | str = Languages.PYTHON,
        override: bool = True,
    ) -> list[ParsedSubPatternInfo]:
        """Parse and register subpatterns from a `.myt` file."""
        self._ensure_supported_language(language)
        self._rust_catalog.load_file(str(file_path), override_existing=override)
        return parse_subpattern_from_file(file_path, language=language)

    def load_string(
        self,
        code: str,
        language: Languages | str = Languages.PYTHON,
        override: bool = True,
    ) -> list[ParsedSubPatternInfo]:
        """Parse and register subpatterns from a `.myt` string."""
        self._ensure_supported_language(language)
        self._rust_catalog.load_string(code, override_existing=override)
        return parse_subpattern_from_string(code, language=language)

    def remove(self, name: str) -> bool:
        return self._rust_catalog.remove(name)

    def clear(self) -> None:
        self._rust_catalog.clear()

    def clear_cache(self) -> None:
        pass

    def names(self) -> list[str]:
        return self._rust_catalog.names()

    def get(self, name: str, default: Any = None) -> str | Any:
        return name if name in self._rust_catalog.names() else default

    def __contains__(self, name: object) -> bool:
        return isinstance(name, str) and name in self._rust_catalog.names()

    def __len__(self) -> int:
        return len(self._rust_catalog.names())

    def keys(self) -> list[str]:
        return self._rust_catalog.names()
