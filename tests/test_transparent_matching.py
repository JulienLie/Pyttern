"""Tests for transparent Python pattern matching: annotations, decorators, docstrings, and single-line blocks."""
from __future__ import annotations

import pytest

from pyttern.language_processors.languages import Languages
from pyttern.pattern.compiler import PatternCompiler
from pyttern.subpattern import SubPatternCatalog, loaded_subpatterns


@pytest.fixture(autouse=True)
def clean_globals():
    loaded_subpatterns.clear()
    yield
    loaded_subpatterns.clear()


class TestTypeAnnotationTransparency:
    """Issue 1: Optional / transparent return, parameter, and assignment type annotations."""

    def test_unannotated_return_matches_annotated_and_plain(self):
        compiler = PatternCompiler("python")
        pattern = compiler.compile_code("def ?m(self, ?*):\n    ?")

        assert pattern.matches("def m(self) -> None:\n    pass").matched is True
        assert pattern.matches("def m(self) -> list[int]:\n    return []").matched is True
        assert pattern.matches("def m(self):\n    pass").matched is True

    def test_explicit_return_annotation_requires_annotation(self):
        compiler = PatternCompiler("python")
        wildcard_ret = compiler.compile_code("def ?m(self, ?*) -> ?:\n    ?")
        assert wildcard_ret.matches("def m(self) -> None:\n    pass").matched is True
        assert wildcard_ret.matches("def m(self):\n    pass").matched is False

        str_ret = compiler.compile_code("def ?m(self, ?*) -> str:\n    ?")
        assert str_ret.matches("def m(self) -> str:\n    return ''").matched is True
        assert str_ret.matches("def m(self) -> int:\n    return 1").matched is False
        assert str_ret.matches("def m(self):\n    return ''").matched is False

    def test_wildcard_param_matches_annotated_and_binds_name_only(self):
        compiler = PatternCompiler("python")
        pattern = compiler.compile_code("def ?m(self, ?x):\n    self.?a = ?x")

        result = pattern.matches("def m(self, x: Strategy) -> None:\n    self.a = x")
        assert result.matched is True
        assert result.matches.count() == 1
        match = result.matches.matches[0]
        assert match.bindings["m"].getText() == "m"
        assert match.bindings["x"].getText() == "x"
        assert match.bindings["a"].getText() == "a"

    def test_literal_param_matches_annotated_param(self):
        compiler = PatternCompiler("python")
        pattern = compiler.compile_code("def f(self, x):\n    ?")

        assert pattern.matches("def f(self, x: int):\n    pass").matched is True
        assert pattern.matches("def f(self, y: int):\n    pass").matched is False

    def test_varargs_and_kwargs_with_annotations(self):
        compiler = PatternCompiler("python")
        pattern = compiler.compile_code("def f(self, *?args, **?kwargs):\n    ?")

        result = pattern.matches("def f(self, *args: int, **kwargs: Any) -> None:\n    pass")
        assert result.matched is True
        assert result.matches.count() == 1
        match = result.matches.matches[0]
        assert match.bindings["args"].getText() == "args"
        assert match.bindings["kwargs"].getText() == "kwargs"

    def test_param_with_annotation_and_default_value(self):
        compiler = PatternCompiler("python")
        pattern = compiler.compile_code("def f(self, ?x = 0):\n    ?")

        result = pattern.matches("def f(self, x: int = 0):\n    pass")
        assert result.matched is True
        assert result.matches.count() == 1
        assert result.matches.matches[0].bindings["x"].getText() == "x"
        assert pattern.matches("def f(self, x: int = 1):\n    pass").matched is False

    def test_explicit_wildcard_param_annotation_opt_in(self):
        compiler = PatternCompiler("python")
        typed_concrete = compiler.compile_code("def ?m(self, ?x: Strategy):\n    ?")
        assert typed_concrete.matches("def set_s(self, s: Strategy):\n    pass").matched is True
        assert typed_concrete.matches("def set_s(self, s: int):\n    pass").matched is False
        assert typed_concrete.matches("def set_s(self, s):\n    pass").matched is False

        typed_var = compiler.compile_code("def ?m(self, ?x: ?T):\n    ?")
        res = typed_var.matches("def set_s(self, s: Strategy):\n    pass")
        assert res.matched is True
        assert res.matches.matches[0].bindings["x"].getText() == "s"
        assert res.matches.matches[0].bindings["T"].getText() == "Strategy"
        assert typed_var.matches("def set_s(self, s):\n    pass").matched is False

    def test_plain_assignment_matches_annotated_assignment(self):
        compiler = PatternCompiler("python")
        attr_assign = compiler.compile_code("self.?x = ?p")
        res = attr_assign.matches("self.x: Strategy = p")
        assert res.matched is True
        assert res.matches.matches[0].bindings["x"].getText() == "x"
        assert res.matches.matches[0].bindings["p"].getText() == "p"
        assert attr_assign.matches("self.x: Strategy").matched is False

        local_assign = compiler.compile_code("?v = 1")
        assert local_assign.matches("count: int = 1").matched is True
        assert local_assign.matches("count: int").matched is False

        explicit_ann = compiler.compile_code("self.?x: ?T = ?p")
        res_ann = explicit_ann.matches("self.x: Strategy = p")
        assert res_ann.matched is True
        assert res_ann.matches.matches[0].bindings["T"].getText() == "Strategy"
        assert explicit_ann.matches("self.x = p").matched is False


class TestDecoratorTransparency:
    """Issue 2: Decorator-transparent def / class / async def matching."""

    def test_undecorated_method_matches_decorated_methods(self):
        compiler = PatternCompiler("python")
        pattern = compiler.compile_code("class ?Base(?ABC):\n    def ?m(self, ?*):\n        ?")

        code_single = """
class Base(ABC):
    @abstractmethod
    def execute(self):
        pass
"""
        code_stacked = """
class Base(ABC):
    @custom_decorator
    @abstractmethod
    def execute(self):
        pass
"""
        assert pattern.matches(code_single).matched is True
        assert pattern.matches(code_stacked).matched is True

        static_pattern = compiler.compile_code("class ?Base(?ABC):\n    def ?m(?*):\n        ?")
        code_static = """
class Base(ABC):
    @staticmethod
    @abstractmethod
    def execute():
        pass
"""
        assert static_pattern.matches(code_static).matched is True

    def test_undecorated_class_matches_decorated_class(self):
        compiler = PatternCompiler("python")
        pattern = compiler.compile_code("class ?C:\n    ?")

        code = """
@dataclass
class Point:
    x: int = 0
"""
        res = pattern.matches(code)
        assert res.matched is True
        assert res.matches.matches[0].bindings["C"].getText() == "Point"

    def test_async_def_transparency_and_distinction_from_sync_def(self):
        compiler = PatternCompiler("python")
        async_pat = compiler.compile_code("async def ?f(self, ?*):\n    ?")
        sync_pat = compiler.compile_code("def ?f(self, ?*):\n    ?")

        decorated_async = """
@trace
async def fetch(self):
    return 1
"""
        undecorated_async = """
async def fetch(self):
    return 1
"""
        assert async_pat.matches(decorated_async).matched is True
        assert async_pat.matches(undecorated_async).matched is True
        assert sync_pat.matches(decorated_async).matched is False
        assert sync_pat.matches(undecorated_async).matched is False

    def test_explicit_decorator_matches_in_order_subset(self):
        compiler = PatternCompiler("python")
        pattern = compiler.compile_code("@abstractmethod\ndef ?m(self, ?*):\n    ?")

        assert pattern.matches("@abstractmethod\ndef m(self):\n    pass").matched is True
        assert pattern.matches("@staticmethod\n@abstractmethod\ndef m(self):\n    pass").matched is True
        assert pattern.matches("@abstractmethod\n@other\ndef m(self):\n    pass").matched is True
        assert pattern.matches("def m(self):\n    pass").matched is False
        assert pattern.matches("@property\ndef m(self):\n    pass").matched is False

    def test_explicit_stacked_decorators_preserve_order(self):
        compiler = PatternCompiler("python")
        pattern = compiler.compile_code("@deco1\n@deco2\ndef f():\n    pass")

        assert (
            pattern.matches("@a\n@deco1\n@b\n@deco2\n@c\ndef f():\n    pass").matched is True
        )
        assert pattern.matches("@deco2\n@deco1\ndef f():\n    pass").matched is False

    def test_negated_decorator_subpattern_and_not_pattern(self):
        catalog = SubPatternCatalog()
        catalog.load_string(
            """
$!NotProperty(?m)
$# t1
@property
def ?m(self, ?*):
    ?
""",
            Languages.PYTHON,
        )
        compiler = PatternCompiler("python", catalog=catalog)
        pattern = compiler.compile_code("class ?C:\n    ?$NotProperty(?name)")

        assert (
            pattern.matches(
                "class C:\n    @abstractmethod\n    def foo(self):\n        pass"
            ).matched
            is True
        )
        assert (
            pattern.matches(
                "class C:\n    @property\n    def foo(self):\n        return 1"
            ).matched
            is False
        )


class TestDocstringAndSingleLineBlockTransparency:
    """Issue 3: Leading docstring transparency and single-line pattern bodies."""

    def test_single_line_pattern_matches_multiline_and_documented_bodies(self):
        compiler = PatternCompiler("python")
        pattern = compiler.compile_code("def __init__(self, ?*): self.?x = ?p")

        documented_multi = '''
def __init__(self, a):
    """Initialize object."""
    self.x = a
'''
        undocumented_multi = """
def __init__(self, a):
    self.x = a
"""
        single_line = "def __init__(self, a): self.x = a"

        assert pattern.matches(documented_multi).matched is True
        assert pattern.matches(undocumented_multi).matched is True
        assert pattern.matches(single_line).matched is True

    def test_multiline_pattern_matches_documented_and_undocumented_bodies(self):
        compiler = PatternCompiler("python")
        pattern = compiler.compile_code("def __init__(self, ?*):\n    self.?x = ?p")

        documented = '''
def __init__(self, a):
    """Docstring."""
    self.x = a
'''
        undocumented = """
def __init__(self, a):
    self.x = a
"""
        assert pattern.matches(documented).matched is True
        assert pattern.matches(undocumented).matched is True

    def test_docstring_only_abstract_method_still_matches_wildcard_body(self):
        compiler = PatternCompiler("python")
        pattern = compiler.compile_code("def ?m(self, ?*):\n    ?")

        code = '''
@abstractmethod
def m(self):
    """Do work."""
'''
        assert pattern.matches(code).matched is True

    def test_subpattern_call_as_first_stmt_skips_leading_docstring(self):
        catalog = SubPatternCatalog()
        catalog.load_string(
            """
$|AssignField(?attr, ?val)
$# t1
self.?attr = ?val
""",
            Languages.PYTHON,
        )
        compiler = PatternCompiler("python", catalog=catalog)
        pattern = compiler.compile_code("def __init__(self, ?*):\n    ?$AssignField(?x, ?p)")

        code = '''
def __init__(self, strategy: Strategy) -> None:
    """Store strategy."""
    self.strategy: Strategy = strategy
'''
        assert pattern.matches(code).matched is True

    def test_explicit_docstring_in_pattern_is_enforced(self):
        compiler = PatternCompiler("python")
        pattern = compiler.compile_code('def f():\n    """doc"""\n    pass')

        assert pattern.matches('def f():\n    """doc"""\n    pass').matched is True
        assert pattern.matches("def f():\n    pass").matched is False
        assert pattern.matches('def f():\n    """other"""\n    pass').matched is False

    def test_module_and_class_docstrings_are_transparent(self):
        compiler = PatternCompiler("python")
        pattern = compiler.compile_code("class ?C:\n    def ?m(self):\n        ?")

        code = '''
"""Module docstring."""

class MyClass:
    """Class docstring."""

    def work(self):
        """Method docstring."""
        return 42
'''
        res = pattern.matches(code)
        assert res.matched is True
        assert res.matches.matches[0].bindings["C"].getText() == "MyClass"
        assert res.matches.matches[0].bindings["m"].getText() == "work"


class TestCombinedRealWorldPatterns:
    """End-to-end pattern combining annotations, decorators, docstrings, and single-line blocks."""

    def test_strategy_pattern_with_all_real_world_constructs(self):
        compiler = PatternCompiler("python")
        pattern = compiler.compile_code(
            """
class ?Strategy(?ABC):
    def ?execute(self, ?*):
        ?

class ?Context:
    def __init__(self, ?s): self.?strategy = ?s
"""
        )

        code = '''
"""Strategy pattern implementation."""
from abc import ABC, abstractmethod


class SortStrategy(ABC):
    """Abstract strategy."""

    @abstractmethod
    def sort(self, data: list[int]) -> list[int]:
        """Sort the given items."""


@dataclass
class Sorter:
    """Context holding a strategy."""

    def __init__(self, strat: SortStrategy) -> None:
        """Initialize context with strategy."""
        self.strategy: SortStrategy = strat
'''
        res = pattern.matches(code)
        assert res.matched is True
        match = res.matches.matches[0]
        assert match.bindings["Strategy"].getText() == "SortStrategy"
        assert match.bindings["execute"].getText() == "sort"
        assert match.bindings["Context"].getText() == "Sorter"
        assert match.bindings["s"].getText() == "strat"
        assert match.bindings["strategy"].getText() == "strategy"
