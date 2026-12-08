from pathlib import Path
import pytest

from pyttern.language_processors.languages import Languages
from pyttern.subpattern.SubPattern import BaseSubPattern, OrSubPattern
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
        subp = OrSubPattern(name="TestOr", code="$|TestOr()\n$# t1\n? = 1\n")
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
