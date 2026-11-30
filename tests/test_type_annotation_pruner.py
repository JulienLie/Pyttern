"""Tests for modular type annotation pruning and pruner pipeline."""
from __future__ import annotations

from antlr4 import CommonTokenStream, InputStream

from pyttern.antlr.python.Python3Lexer import Python3Lexer
from pyttern.antlr.python.Python3Parser import Python3Parser
from pyttern.language_processors.languages import Languages
from pyttern.language_processors.python_processor import PythonProcessor
from pyttern.language_processors.tree_pruner import (
    GenericTreePruner,
    TreePruner,
    TreePrunerPipeline,
    TypeAnnotationPruner,
)
from pyttern.pattern.compiler import PatternCompiler
from pyttern.simulator.Matcher import Matcher


def _parse_raw(code: str) -> Python3Parser.File_inputContext:
    """Parse raw code without running any tree pruners."""
    stream = InputStream(code.strip() + "\n")
    lexer = Python3Lexer(stream)
    parser = Python3Parser(CommonTokenStream(lexer))
    return parser.file_input()


class TestTypeAnnotationPrunerUnit:
    """Unit tests verifying AST transformations performed by TypeAnnotationPruner."""

    def test_prune_function_return_annotation(self) -> None:
        """Return type annotation '-> int' is stripped from funcdef."""
        tree = _parse_raw("def foo() -> int:\n    pass")
        TypeAnnotationPruner().visit(tree)
        pruned = TreePruner().visit(tree)

        expected = TreePruner().visit(_parse_raw("def foo():\n    pass"))
        assert Matcher._match_tree(expected, pruned)

    def test_prune_function_complex_return_annotation(self) -> None:
        """Complex generic return type '-> dict[str, list[int]]' is stripped."""
        tree = _parse_raw("def fetch() -> dict[str, list[int]]:\n    pass")
        TypeAnnotationPruner().visit(tree)
        pruned = TreePruner().visit(tree)

        expected = TreePruner().visit(_parse_raw("def fetch():\n    pass"))
        assert Matcher._match_tree(expected, pruned)

    def test_prune_async_function_return_annotation(self) -> None:
        """Async function return type annotation is stripped."""
        tree = _parse_raw("async def run() -> None:\n    pass")
        TypeAnnotationPruner().visit(tree)
        pruned = TreePruner().visit(tree)

        expected = TreePruner().visit(_parse_raw("async def run():\n    pass"))
        assert Matcher._match_tree(expected, pruned)

    def test_prune_parameter_type_annotation(self) -> None:
        """Parameter type ': int' is stripped from tfpdef."""
        tree = _parse_raw("def foo(x: int):\n    pass")
        TypeAnnotationPruner().visit(tree)
        pruned = TreePruner().visit(tree)

        expected = TreePruner().visit(_parse_raw("def foo(x):\n    pass"))
        assert Matcher._match_tree(expected, pruned)

    def test_prune_multiple_parameters_and_defaults(self) -> None:
        """Multiple typed parameters and default values are preserved while types are removed."""
        tree = _parse_raw("def calc(a: int, b: str = 'def', c: float = 1.0) -> float:\n    pass")
        TypeAnnotationPruner().visit(tree)
        pruned = TreePruner().visit(tree)

        expected = TreePruner().visit(_parse_raw("def calc(a, b = 'def', c = 1.0):\n    pass"))
        assert Matcher._match_tree(expected, pruned)

    def test_prune_varargs_and_kwargs_annotations(self) -> None:
        """*args and **kwargs type annotations are stripped."""
        tree = _parse_raw("def dispatch(*args: int, **kwargs: str):\n    pass")
        TypeAnnotationPruner().visit(tree)
        pruned = TreePruner().visit(tree)

        expected = TreePruner().visit(_parse_raw("def dispatch(*args, **kwargs):\n    pass"))
        assert Matcher._match_tree(expected, pruned)

    def test_prune_initialized_variable_annotation(self) -> None:
        """Initialized variable annotation 'x: int = 42' transforms to 'x = 42'."""
        tree = _parse_raw("x: int = 42")
        TypeAnnotationPruner().visit(tree)
        pruned = TreePruner().visit(tree)

        expected = TreePruner().visit(_parse_raw("x = 42"))
        assert Matcher._match_tree(expected, pruned)

    def test_prune_initialized_complex_type_assignment(self) -> None:
        """Complex type assignment 'data: dict[str, list[int]] = {}' transforms to 'data = {}'."""
        tree = _parse_raw("data: dict[str, list[int]] = {}")
        TypeAnnotationPruner().visit(tree)
        pruned = TreePruner().visit(tree)

        expected = TreePruner().visit(_parse_raw("data = {}"))
        assert Matcher._match_tree(expected, pruned)

    def test_prune_bare_variable_annotation(self) -> None:
        """Bare uninitialized annotation 'x: int' transforms to expression statement 'x'."""
        tree = _parse_raw("x: int")
        TypeAnnotationPruner().visit(tree)
        pruned = TreePruner().visit(tree)

        expected = TreePruner().visit(_parse_raw("x"))
        assert Matcher._match_tree(expected, pruned)

    def test_prune_class_attributes_and_methods(self) -> None:
        """Class attribute and method annotations are pruned within class bodies."""
        code = (
            "class Service:\n"
            "    timeout: int = 30\n"
            "    client: Client\n"
            "    def handle(self: Service, req: str) -> bool:\n"
            "        return True\n"
        )
        tree = _parse_raw(code)
        TypeAnnotationPruner().visit(tree)
        pruned = TreePruner().visit(tree)

        expected_code = (
            "class Service:\n"
            "    timeout = 30\n"
            "    client\n"
            "    def handle(self, req):\n"
            "        return True\n"
        )
        expected = TreePruner().visit(_parse_raw(expected_code))
        assert Matcher._match_tree(expected, pruned)

    def test_pruner_idempotency(self) -> None:
        """Running TypeAnnotationPruner multiple times produces the identical result."""
        tree = _parse_raw("def f(x: int = 1) -> int:\n    y: int = x\n    return y")
        pruner = TypeAnnotationPruner()
        pruner.visit(tree)
        first_pass = TreePruner().visit(tree)

        tree2 = _parse_raw("def f(x: int = 1) -> int:\n    y: int = x\n    return y")
        pruner.visit(tree2)
        pruner.visit(tree2)  # Second pass on same tree
        second_pass = TreePruner().visit(tree2)

        assert Matcher._match_tree(first_pass, second_pass)

    def test_unannotated_code_is_unchanged(self) -> None:
        """Code without annotations is not altered by TypeAnnotationPruner."""
        tree = _parse_raw("def f(x, y=10):\n    z = x + y\n    return z")
        TypeAnnotationPruner().visit(tree)
        pruned = TreePruner().visit(tree)

        expected = TreePruner().visit(_parse_raw("def f(x, y=10):\n    z = x + y\n    return z"))
        assert Matcher._match_tree(expected, pruned)


class TestTreePrunerPipeline:
    """Tests for TreePrunerPipeline composition and manipulation."""

    def test_pipeline_sequential_execution(self) -> None:
        """Pipeline executes pruners sequentially."""
        pipeline = TreePrunerPipeline([TypeAnnotationPruner(), TreePruner()])
        tree = _parse_raw("x: int = 10")
        pruned = pipeline.visit(tree)

        expected = TreePruner().visit(_parse_raw("x = 10"))
        assert Matcher._match_tree(expected, pruned)

    def test_pipeline_add_and_remove_pruner(self) -> None:
        """Pruners can be dynamically added and removed from the pipeline."""
        pipeline = TreePrunerPipeline()
        pruner = TypeAnnotationPruner()
        pipeline.add_pruner(pruner)
        assert len(pipeline.pruners) == 1

        pipeline.remove_pruner(TypeAnnotationPruner)
        assert len(pipeline.pruners) == 0

        pipeline.add_pruner(pruner)
        pipeline.remove_pruner(pruner)
        assert len(pipeline.pruners) == 0

    def test_empty_pipeline_returns_tree(self) -> None:
        """An empty pipeline returns the parse tree untouched."""
        pipeline = TreePrunerPipeline()
        tree = _parse_raw("x: int = 10")
        result = pipeline.visit(tree)
        assert result is tree


class TestPythonProcessorPipelineConfiguration:
    """Tests for PythonProcessor pipeline configuration and toggles."""

    def test_default_processor_has_type_annotation_pruner(self) -> None:
        """Default PythonProcessor includes TypeAnnotationPruner in its pipeline."""
        proc = PythonProcessor()
        assert proc.prune_type_annotations is True
        assert any(isinstance(p, TypeAnnotationPruner) for p in proc.pruners)

    def test_toggle_prune_type_annotations_flag(self) -> None:
        """Toggling prune_type_annotations updates the pipeline dynamically."""
        proc = PythonProcessor()
        proc.prune_type_annotations = False
        assert proc.prune_type_annotations is False
        assert not any(isinstance(p, TypeAnnotationPruner) for p in proc.pruners)

        proc.prune_type_annotations = True
        assert proc.prune_type_annotations is True
        assert any(isinstance(p, TypeAnnotationPruner) for p in proc.pruners)

    def test_custom_pruners_injection(self) -> None:
        """Custom pruner pipeline can be injected via constructor or setter."""
        custom_pipeline = [TreePruner()]
        proc = PythonProcessor(pruners=custom_pipeline)
        assert proc.pruners == custom_pipeline

        new_pruners = [TypeAnnotationPruner(), TreePruner()]
        proc.pruners = new_pruners
        assert proc.pruners == new_pruners

    def test_custom_processor_with_disabled_type_pruning(self) -> None:
        """Passing prune_type_annotations=False generates trees retaining annotations."""
        proc = PythonProcessor(prune_type_annotations=False)
        tree = proc.generate_tree_from_code("def foo(x: int) -> int:\n    pass")

        # Tree still contains type annotations
        code_text = tree.getText()
        assert "int" in code_text


class TestEndToEndPatternMatching:
    """End-to-end integration tests verifying patterns match typed code seamlessly."""

    def test_function_pattern_matches_typed_code(self) -> None:
        """Pattern 'def ?func(?x): pass' matches typed function 'def foo(x: int) -> str: pass'."""
        compiler = PatternCompiler(Languages.PYTHON)
        pattern = compiler.compile_code("def ?func(?x):\n    pass")

        result = pattern.matches("def foo(x: int) -> str:\n    pass\n")
        assert result.matches is not None
        assert result.matches.count() == 1

    def test_assignment_pattern_matches_annotated_assignment(self) -> None:
        """Pattern '?var = ?val' matches 'x: int = 42'."""
        compiler = PatternCompiler(Languages.PYTHON)
        pattern = compiler.compile_code("?var = ?val")

        result = pattern.matches("x: int = 42\n")
        assert result.matches is not None
        assert result.matches.count() == 1

    def test_bare_annotation_matches_expression_pattern(self) -> None:
        """Pattern '?var' matches bare type declaration 'x: int'."""
        compiler = PatternCompiler(Languages.PYTHON)
        pattern = compiler.compile_code("?var")

        result = pattern.matches("x: int\n")
        assert result.matches is not None
        assert result.matches.count() == 1

    def test_multi_argument_function_matching(self) -> None:
        """Pattern matching multi-argument functions works regardless of type annotations."""
        compiler = PatternCompiler(Languages.PYTHON)
        pattern = compiler.compile_code("def ?func(?a, ?b = ?d):\n    return ?a")

        target_code = "def process(a: list[int], b: str = 'default') -> list[int]:\n    return a\n"
        result = pattern.matches(target_code)
        assert result.matches is not None
        assert result.matches.count() == 1

    def test_disabled_type_pruning_prevents_unannotated_pattern_match(self) -> None:
        """When prune_type_annotations=False, unannotated pattern does not match typed code."""
        proc = PythonProcessor(prune_type_annotations=False)
        compiler = PatternCompiler(proc)
        pattern = compiler.compile_code("def ?func(?x):\n    pass")

        result = pattern.matches("def foo(x: int) -> str:\n    pass\n")
        count = result.matches.count() if result.matches else 0
        assert count == 0
