"""Utility functions for language identification and resolution."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from .languages import Languages
from .registry import find_language_by_extension, get_processor, list_languages


def determine_language(filename: str | Path) -> Optional[str]:
    """Determine the canonical language name based on the file extension.

    Args:
        filename: Path or filename whose extension is inspected.

    Returns:
        Canonical registered language name (e.g., ``"python"`` or ``"java"``),
        or ``None`` if no registered language matches the extension.
    """
    filename_str = str(filename)
    if "." not in Path(filename_str).name:
        return None
    extension = filename_str.rsplit(".", 1)[-1].lower()
    spec = find_language_by_extension(extension)
    return spec.name if spec is not None else None


def determine_language_from_code(code: str) -> Optional[str]:
    """Determine the language based on code parsing validity across registered languages.

    Returns:
        ``Languages`` enum value (for built-in languages) or canonical language name string,
        or ``None`` if unrecognized.
    """
    for language in list_languages():
        try:
            processor = get_processor(language)
            processor.generate_tree_from_code(code)
            if language in Languages._value2member_map_:
                return Languages(language)
            return language
        except Exception:
            continue
    return None


__all__ = ["determine_language", "determine_language_from_code"]
