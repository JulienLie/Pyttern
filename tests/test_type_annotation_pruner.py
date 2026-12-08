"""Tests for type annotation pruning in the Rust-backed PatternCompiler."""

from pyttern.language_processors.languages import Languages
from pyttern.pattern.compiler import PatternCompiler


def test_type_annotations_ignored_when_enabled():
    compiler = PatternCompiler(Languages.PYTHON, prune_type_annotations=True)
    pat = compiler.compile_code("def f(a, b='x'):\n    x = 1\n    y\n    return True\n")
    code = "def f(a: int, b: str = 'x') -> bool:\n    x: int = 1\n    y: float\n    return True\n"
    assert pat.matches(code).matched


def test_type_annotations_preserved_when_disabled():
    compiler = PatternCompiler(Languages.PYTHON, prune_type_annotations=False)
    pat = compiler.compile_code("def f(a):\n    return a\n")
    typed_code = "def f(a: int) -> int:\n    return a\n"
    plain_code = "def f(a):\n    return a\n"
    assert pat.matches(plain_code).matched
    assert not pat.matches(typed_code).matched
