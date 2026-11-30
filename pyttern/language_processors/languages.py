"""Supported target languages and file/code language detection utilities."""
from __future__ import annotations

import os
from enum import Enum
from pathlib import Path

from pyttern._rust import try_detect_language


class Languages(Enum):
    """Enumeration of supported programming languages."""

    PYTHON = "python"
    JAVA = "java"

    @property
    def extensions(self) -> list[str]:
        if self is Languages.PYTHON:
            return ["py", "pyt"]
        return ["java", "jav", "jat"]


_EXT_TO_LANG: dict[str, Languages] = {
    "py": Languages.PYTHON,
    "pyt": Languages.PYTHON,
    "java": Languages.JAVA,
    "jav": Languages.JAVA,
    "jat": Languages.JAVA,
}


def determine_language(file_name: str | Path | os.PathLike[str]) -> Languages | None:
    """Infer programming language from a file extension."""
    file_ext = os.path.splitext(str(file_name))[1].lstrip(".").lower()
    return _EXT_TO_LANG.get(file_ext)


def determine_language_from_code(code: str) -> Languages | None:
    """Infer programming language by attempting to parse code via Rust Tree-sitter grammars."""
    try:
        detected = try_detect_language(code)
        return Languages(detected)
    except Exception:
        return None
