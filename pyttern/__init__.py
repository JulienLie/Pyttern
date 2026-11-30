from loguru import logger

from ._rust import (
    AndPattern,
    CompiledPattern,
    CompositePattern,
    LeafPattern,
    Match,
    MatchResult,
    MatchSet,
    NotPattern,
    OrPattern,
    PatternCompiler,
    PytternMatcher,
    RustNode,
    SubPatternCatalog,
)
from .language_processors import Languages
from .main import match_files

# Disable library logging by default to avoid stderr spam and formatting overhead
logger.disable("pyttern")

__all__ = [
    "PytternMatcher",
    "match_files",
    "SubPatternCatalog",
    "Languages",
    "PatternCompiler",
    "CompiledPattern",
    "LeafPattern",
    "CompositePattern",
    "AndPattern",
    "OrPattern",
    "NotPattern",
    "MatchResult",
    "MatchSet",
    "Match",
    "RustNode",
]
