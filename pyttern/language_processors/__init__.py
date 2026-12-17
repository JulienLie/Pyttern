from __future__ import annotations

from .base_processor_interface import BaseProcessor, BaseProcessorInterface
from .java_processor import JavaProcessor
from .language_utils import determine_language, determine_language_from_code
from .languages import Languages
from .python_processor import PythonProcessor
from .registry import (
    LanguageRegistry,
    LanguageSpec,
    find_language_by_extension,
    get_language_spec,
    get_processor,
    get_registry,
    list_languages,
    register_language,
    resolve_language,
    unregister_language,
)

__all__ = [
    "BaseProcessor",
    "BaseProcessorInterface",
    "JavaProcessor",
    "LanguageRegistry",
    "LanguageSpec",
    "Languages",
    "PythonProcessor",
    "determine_language",
    "determine_language_from_code",
    "find_language_by_extension",
    "get_language_spec",
    "get_processor",
    "get_registry",
    "list_languages",
    "register_language",
    "resolve_language",
    "unregister_language",
]
