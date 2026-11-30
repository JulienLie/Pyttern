from loguru import logger

from .language_processors import Languages
from .main import PytternMatcher, match_files
from .pattern import CompiledPattern, LeafPattern, MatchResult, PatternCompiler
from .subpattern import SubPatternCatalog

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
    "MatchResult",
]
