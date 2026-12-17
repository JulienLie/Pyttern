from enum import Enum


class Languages(str, Enum):
    """Built-in language identifiers (``str`` subclass for registry compatibility)."""

    PYTHON = "python"
    JAVA = "java"
