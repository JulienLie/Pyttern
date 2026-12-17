"""Tests for TreeSyntaxConfig, language-agnostic TreeArena, and LanguageRegistry plugin discovery."""

from __future__ import annotations

import warnings
from importlib import metadata

import pytest
import tree_sitter
import tree_sitter_pyttern

from pyttern.language_processors import (
    BaseProcessor,
    Languages,
    LanguageRegistry,
    LanguageSpec,
    determine_language,
    find_language_by_extension,
    get_processor,
    list_languages,
    register_language,
    unregister_language,
)
from pyttern.pattern import PatternCompiler
from pyttern.pytternfsm.PDA import PDA
from pyttern.pytternfsm.python.python_to_pda import Python_to_PDA
from pyttern.pytternfsm.python.tree_pruner import TreePruner
from pyttern.treesitter import TreeArena, TreeSyntaxConfig


class _DummyCustomProcessor(BaseProcessor):
    """Minimal processor for testing custom language registration."""

    language = "mini_py"

    def prune_tree(self, arena: TreeArena) -> TreeArena:
        TreePruner.prune(arena)
        return arena

    def create_pda(self, pattern_tree: TreeArena, catalog=None) -> dict[str, PDA]:
        return Python_to_PDA(catalog=catalog).compile(pattern_tree)


def _make_mini_spec(
    name: str = "mini_py",
    *,
    extensions: tuple[str, ...] = ("mpy",),
    aliases: tuple[str, ...] = ("minipython",),
    syntax: TreeSyntaxConfig | None = None,
) -> LanguageSpec:
    return LanguageSpec(
        name=name,
        extensions=extensions,
        aliases=aliases,
        grammar_name="tree-sitter-mini-py",
        grammar_loader=lambda: tree_sitter.Language(tree_sitter_pyttern.language()),
        syntax=syntax
        or TreeSyntaxConfig(
            stmt_parent_kinds=frozenset({"module", "block"}),
        ),
        processor_factory=lambda **opts: _DummyCustomProcessor(),
        entry_rule="file_input",
        supports_subpatterns=False,
    )


def test_languages_str_enum_compatibility() -> None:
    assert Languages.PYTHON == "python"
    assert Languages.JAVA == "java"
    assert isinstance(Languages.PYTHON, str)
    assert isinstance(Languages.JAVA, str)


def test_syntax_config_declarative_flattening_and_is_stmt() -> None:
    syntax = TreeSyntaxConfig(
        comment_kinds=frozenset({"comment"}),
        delimiters=frozenset({"(", ")", ":", ";"}),
        kept_delimiters=frozenset({("block", ";")}),
        stmt_parent_kinds=frozenset({"module"}),
        non_stmt_kinds=frozenset({"function_definition"}),
    )
    parser = tree_sitter.Parser(tree_sitter.Language(tree_sitter_pyttern.language()))
    source = syntax.normalize_source("# a comment\nx = 1\ndef f():\n    pass\n")
    arena = TreeArena.parse_with(source, parser, syntax, language="custom_py")

    kinds = [n.kind for n in arena.nodes]
    assert "comment" not in kinds
    assert "(" not in [n.text for n in arena.nodes if not n.is_named]

    assign_id = next(n.id for n in arena.nodes if n.kind == "expression_statement")
    func_id = next(n.id for n in arena.nodes if n.kind == "function_definition")
    pass_id = next(n.id for n in arena.nodes if n.kind == "pass_statement")

    assert arena.is_stmt(assign_id) is True
    assert arena.is_stmt(func_id) is False
    assert arena.is_stmt(pass_id) is False

    subtree = arena.extract_subtree_arena(func_id)
    assert subtree.syntax == syntax
    assert subtree.language == "custom_py"


def test_kept_delimiters_in_java_block() -> None:
    arena = TreeArena.parse_for_language("class A { void m() { ; } }", Languages.JAVA)
    block_node = next(n for n in arena.nodes if n.kind == "block")
    child_texts = [arena.nodes[cid].text for cid in block_node.children]
    assert ";" in child_texts


def test_register_custom_language_end_to_end() -> None:
    spec = _make_mini_spec()
    register_language(spec)
    try:
        assert "mini_py" in list_languages()
        assert find_language_by_extension(".mpy") == spec
        assert determine_language("sample.mpy") == "mini_py"

        proc = get_processor("minipython")
        assert isinstance(proc, _DummyCustomProcessor)
        assert proc.get_language_extensions() == ["mpy"]

        arena = TreeArena.parse_for_language("x = 42", "mini_py")
        assert arena.language == "mini_py"
        assert arena.syntax == spec.syntax

        compiler = PatternCompiler("mini_py")
        compiled = compiler.compile_code("x = ?")
        assert compiled.language == "mini_py"
        assert compiled.matches("x = 42").matched is True
        assert compiled.matches("y = 42").matched is False
    finally:
        unregister_language("mini_py")

    assert "mini_py" not in list_languages()


def test_duplicate_registration_and_overwrite() -> None:
    registry = LanguageRegistry(load_builtins=False, load_entry_points=False)
    spec1 = _make_mini_spec("toy", extensions=("toy1",), aliases=("toy_alias",))
    spec2 = _make_mini_spec("toy", extensions=("toy2",), aliases=("toy_alias2",))

    registry.register(spec1)
    with pytest.raises(ValueError, match="already registered"):
        registry.register(spec2)

    registry.register(spec2, overwrite=True)
    assert registry.get_spec("toy") == spec2
    assert registry.get_spec("toy_alias2") == spec2
    with pytest.raises(ValueError, match="Unsupported language"):
        registry.resolve_name("toy_alias")


def test_entry_point_discovery_and_error_isolation(monkeypatch: pytest.MonkeyPatch) -> None:
    spec_direct = _make_mini_spec("ep_direct", extensions=("epd",), aliases=())
    spec_factory = _make_mini_spec("ep_factory", extensions=("epf",), aliases=())

    class _FakeEP:
        def __init__(self, name: str, loader) -> None:
            self.name = name
            self._loader = loader

        def load(self):
            return self._loader()

    fake_eps = [
        _FakeEP("direct", lambda: spec_direct),
        _FakeEP("factory", lambda: (lambda: spec_factory)),
        _FakeEP("broken", lambda: (_ for _ in ()).throw(RuntimeError("boom"))),
        _FakeEP("invalid_type", lambda: "not_a_spec"),
    ]

    monkeypatch.setattr(
        metadata,
        "entry_points",
        lambda *, group=None: fake_eps if group == "pyttern.languages" else [],
    )

    registry = LanguageRegistry(load_builtins=True, load_entry_points=True)
    langs = registry.list_languages()
    assert "python" in langs
    assert "java" in langs
    assert "ep_direct" in langs
    assert "ep_factory" in langs
    assert registry.get_spec("ep_direct") == spec_direct
    assert registry.get_spec("ep_factory") == spec_factory


def test_lazy_grammar_loading_cached_on_first_parse() -> None:
    calls = 0

    def loader() -> tree_sitter.Language:
        nonlocal calls
        calls += 1
        return tree_sitter.Language(tree_sitter_pyttern.language())

    registry = LanguageRegistry(load_builtins=False, load_entry_points=False)
    registry.register(
        LanguageSpec(
            name="lazy_lang",
            extensions=("lzy",),
            grammar_name="tree-sitter-lazy",
            grammar_loader=loader,
            syntax=TreeSyntaxConfig(),
            processor_factory=lambda **opts: _DummyCustomProcessor(),
        )
    )
    assert calls == 0

    parser1 = registry.get_ts_parser("lazy_lang")
    parser2 = registry.get_ts_parser("lazy_lang")
    assert calls == 1
    assert parser1 is parser2


def test_deprecation_warnings() -> None:
    with pytest.warns(DeprecationWarning, match="TreeArena.parse"):
        TreeArena.parse("x = 1\n")

    with pytest.warns(DeprecationWarning, match="prune_type_annotations"):
        PatternCompiler("python", prune_type_annotations=True)

    with warnings.catch_warnings(record=True) as recorded:
        warnings.simplefilter("always", DeprecationWarning)
        TreeArena.parse_for_language("x = 1\n", Languages.PYTHON)
        PatternCompiler("python")
        PatternCompiler("python", processor_options={"prune_type_annotations": True})
    assert [w for w in recorded if issubclass(w.category, DeprecationWarning)] == []
