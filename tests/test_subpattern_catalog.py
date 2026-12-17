from pathlib import Path
import pytest

from pyttern.language_processors.languages import Languages
from pyttern.language_processors.python_processor import PythonProcessor
from pyttern.pattern.compiler import PatternCompiler
from pyttern.pytternfsm.python.python_to_pda import Python_to_PDA
from pyttern.simulator.Matcher import Matcher
from pyttern.simulator.pda.PDA import PDA
from pyttern.simulator.pda.transition import CallTransition, Transition
from pyttern.subpattern import SubPattern as SubPatternModule
from pyttern.subpattern.SubPattern import (
    SubPattern,
    SubPatternCallContext,
    SubPatternKind,
)
from pyttern.subpattern.catalog import SubPatternCatalog
from pyttern.subpattern.subpattern_parser import (
    parse_subpattern_from_file,
    parse_subpattern_from_string,
)


class TestSubPatternCatalogRegistrationAndRetrieval:
    """Dedicated catalog class providing explicit registration, retrieval, and error handling."""

    def test_catalog_instantiation_empty(self):
        catalog = SubPatternCatalog()
        assert len(catalog) == 0
        assert list(catalog.keys()) == []

    def test_catalog_register_and_get(self):
        catalog = SubPatternCatalog()
        subp = SubPattern(
            name="TestOr",
            code="$|TestOr()\n$# t1\n? = 1\n",
            kind=SubPatternKind.OR,
        )
        catalog.register(subp)

        assert len(catalog) == 1
        assert "TestOr" in catalog
        assert catalog.get("TestOr") is subp

    def test_catalog_register_all_subpattern_types(self):
        catalog = SubPatternCatalog()
        catalog.load_string("$|OrSP()\n$# t1\n? = 1\n", Languages.PYTHON)
        catalog.load_string("$&AndSP()\n$# t1\n? = 1\n", Languages.PYTHON)
        catalog.load_string("$!NotSP()\n$# t1\n? = 1\n", Languages.PYTHON)

        assert len(catalog) == 3
        assert set(catalog.names()) == {"OrSP", "AndSP", "NotSP"}

    def test_catalog_register_override_behavior(self):
        catalog = SubPatternCatalog()
        code1 = "$|Foo()\n$# t1\n? = 1\n"
        code2 = "$|Foo()\n$# t1\n? = 2\n"

        catalog.load_string(code1, Languages.PYTHON)
        catalog.load_string(code2, Languages.PYTHON, override=True)
        assert "Foo" in catalog

        with pytest.raises(ValueError, match="already registered"):
            catalog.load_string(code1, Languages.PYTHON, override=False)

    def test_catalog_query_unknown_returns_none_or_default(self):
        catalog = SubPatternCatalog()
        assert catalog.get("NonExistent") is None
        default_val = object()
        assert catalog.get("NonExistent", default=default_val) is default_val

    def test_catalog_remove_and_clear(self):
        catalog = SubPatternCatalog()
        catalog.load_string("$|Incr(?x)\n$# t1\n?x += 1\n", Languages.PYTHON)
        assert catalog.remove("Incr") is True
        assert catalog.remove("Incr") is False
        assert len(catalog) == 0


class TestSubPatternCatalogIsolation:
    """Multiple independent catalog instances can coexist without sharing state."""

    def test_catalog_load_file_and_string_isolated(self):
        subpattern_file = Path("tests/tests_files/subpatterns/and/simple/assign.myt")
        cat1 = SubPatternCatalog()
        cat2 = SubPatternCatalog()

        res = cat1.load_file(subpattern_file, Languages.PYTHON)
        assert [s.name for s in res] == ["Assign"]
        assert "Assign" in cat1
        assert "Assign" not in cat2

    def test_parse_helpers_return_descriptors_cleanly(self):
        code = "$&Assign(?x, ?y)\n$# t1\n?x = ?y\n"
        parsed = parse_subpattern_from_string(code, Languages.PYTHON)
        assert len(parsed) == 1
        assert parsed[0].name == "Assign"
        assert parsed[0].type == "AND"


class TestSealedSubPatternCatalogSeam:
    """Verify cache invalidation, catalog-scoped calls_not, lazy compilation, and processor injection."""

    def test_register_override_invalidates_compiled_cache(self):
        catalog = SubPatternCatalog()
        catalog.load_string("$|Val()\n$# t1\nx = 1\n", Languages.PYTHON)

        compiler = PatternCompiler(language=Languages.PYTHON, catalog=catalog)
        pat_v1 = compiler.compile_code("?$Val()")
        assert pat_v1.matches("x = 1").matched is True
        assert pat_v1.matches("x = 2").matched is False

        catalog.load_string("$|Val()\n$# t1\nx = 2\n", Languages.PYTHON, override=True)
        assert catalog.find_any_compiled("Val") is None

        pat_v2 = compiler.compile_code("?$Val()")
        assert pat_v2.matches("x = 1").matched is False
        assert pat_v2.matches("x = 2").matched is True

    def test_calls_not_is_catalog_scoped_and_does_not_mutate_pda(self):
        tau = PDA()
        s1 = tau.new_state()
        tau.add_transition(
            Transition(0, [], CallTransition(subpattern_name="Check", args=[]), [], s1, [])
        )
        assert not hasattr(tau, "_calls_not")

        cat_or = SubPatternCatalog()
        cat_or.load_string("$|Check()\n$# t1\nx = 1\n", Languages.PYTHON)

        cat_not = SubPatternCatalog()
        cat_not.load_string("$!Check()\n$# t1\nx = 1\n", Languages.PYTHON)

        assert cat_or.calls_not(tau) is False
        assert cat_not.calls_not(tau) is True

        # Overriding Check from OR to NOT invalidates calls_not cache in cat_or
        cat_or.load_string("$!Check()\n$# t1\nx = 1\n", Languages.PYTHON, override=True)
        assert cat_or.calls_not(tau) is True

    def test_resolve_compiled_uses_injected_processor_and_language_fallback(self):
        class CountingPythonProcessor(PythonProcessor):
            def __init__(self) -> None:
                super().__init__()
                self.compile_calls = 0

            def compile_subpattern(self, subpattern, context, catalog=None):
                self.compile_calls += 1
                return super().compile_subpattern(subpattern, context, catalog=catalog)

        catalog = SubPatternCatalog()
        catalog.load_string("$|Inc(?x)\n$# t1\n?x += 1\n", Languages.PYTHON)

        counting_proc = CountingPythonProcessor()
        pattern_tree = counting_proc.generate_tree_from_code("?$Inc(?a)")
        pda_map = counting_proc.create_pda(pattern_tree, catalog=catalog)
        assert counting_proc.compile_calls == 1

        # Clear compiled cache to exercise on-the-fly compilation through Matcher
        catalog.clear_cache()
        code_tree = counting_proc.generate_tree_from_code("i += 1\n")

        match_set = Matcher.match(
            pda_map, code_tree, catalog=catalog, processor=counting_proc
        )
        assert match_set.count() > 0
        assert counting_proc.compile_calls == 2

        # Standalone Matcher without explicit processor falls back to tree.language
        catalog.clear_cache()
        match_set_fallback = Matcher.match(pda_map, code_tree, catalog=catalog)
        assert match_set_fallback.count() > 0

    def test_resolve_compiled_propagates_errors_instead_of_swallowing(self):
        catalog = SubPatternCatalog()
        catalog.load_string("$|NeedsBody():\n    ?body\n$# t1\nif ?:\n    ?body\n", Languages.PYTHON)

        ctx = SubPatternCallContext(ast_ctx_kind="stmt", body_stmts=None)
        with pytest.raises(ValueError, match="requires a body wildcard"):
            catalog.resolve_compiled("NeedsBody", ctx, language=Languages.PYTHON.value)

    def test_python_to_pda_requires_injected_processor_for_subpattern_calls(self):
        catalog = SubPatternCatalog()
        catalog.load_string("$|Inc(?x)\n$# t1\n?x += 1\n", Languages.PYTHON)

        proc = PythonProcessor()
        pattern_tree = proc.generate_tree_from_code("?$Inc(?a)")
        with pytest.raises(RuntimeError, match="requires an injected processor"):
            Python_to_PDA(catalog=catalog).compile(pattern_tree)

    def test_subpattern_module_is_language_and_pda_agnostic(self):
        for removed in (
            "AndSubPattern",
            "OrSubPattern",
            "NotSubPattern",
            "BaseSubPattern",
            "prepare_transformation_tree",
            "is_body_var_stmt",
            "substitute_body",
        ):
            assert not hasattr(SubPatternModule, removed)
        assert not hasattr(SubPattern, "generate_pda_call")
        assert not hasattr(SubPattern, "get_operator")
