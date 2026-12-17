# Adding a New Language

Pyttern uses a central language registry (`LanguageRegistry`) and declarative CST syntax rules (`TreeSyntaxConfig`) so you can add support for a new language—either directly in your own codebase or as an installable plugin—without modifying Pyttern's core files.

Adding a language involves five components:

1. **A Tree-sitter grammar** (with Pyttern wildcard rules if you want pattern wildcards in that language)
2. **A `TreeSyntaxConfig`** describing comments, delimiters, and statement scopes
3. **A tree pruner and PDA compiler** (`GenericTreePruner` and `Generic_to_PDA` subclasses)
4. **A `BaseProcessor` subclass**
5. **A `LanguageSpec`** registered via `register_language(...)` or a `pyttern.languages` entry point

---

## Step 1: Tree-sitter Grammar

Provide a `tree_sitter.Language` for your target language. To support Pyttern wildcards in patterns, extend the target language's Tree-sitter grammar with wildcard nodes such as:

- `simple_wildcard` (`?`)
- `var_wildcard` (`?name`)
- `multiple_wildcard` (`?*`)
- `number_wildcard` (`?{n, m}`)
- `contains_wildcard` (`?<...>`)

See the existing `tree-sitter-pyttern` and `tree-sitter-jattern` grammars for reference.

---

## Step 2: Declarative `TreeSyntaxConfig`

`TreeSyntaxConfig` tells `TreeArena` how to flatten Tree-sitter CSTs and how `TreeArena.is_stmt()` classifies skippable statements:

```python
from pyttern.treesitter import TreeSyntaxConfig

MYLANG_SYNTAX = TreeSyntaxConfig(
    comment_kinds=frozenset({"comment", "line_comment", "block_comment"}),
    delimiters=frozenset({"(", ")", "[", "]", "{", "}", ",", ":", ";", "."}),
    # Keep specific (parent_kind, delimiter_text) pairs when semantically meaningful:
    kept_delimiters=frozenset({("block", ";")}),
    # Direct children of these parent node kinds are treated as statements:
    stmt_parent_kinds=frozenset({"program", "block"}),
    # Node kinds never treated as statements even under a statement parent:
    non_stmt_kinds=frozenset({"package_declaration"}),
)
```

Before parsing, `TreeSyntaxConfig.normalize_source(code)` automatically strips outer whitespace and ensures a trailing newline.

---

## Step 3: Tree Pruner and PDA Compiler

Subclass `GenericTreePruner` to unwrap single-wildcard CST wrappers and attach `<EOF>` (and `BlockEnd` if your language uses indented blocks), and subclass `Generic_to_PDA` to compile the pruned `TreeArena` into a `dict[str, PDA]`:

```python
from pyttern.pytternfsm.generic_to_pda import Generic_to_PDA
from pyttern.pytternfsm.generic_tree_pruner import GenericTreePruner
from pyttern.simulator.pda.PDA import PDA
from pyttern.treesitter import NodeId, TreeArena


class MyLangTreePruner(GenericTreePruner):
    @classmethod
    def prune(cls, arena: TreeArena) -> TreeArena:
        cls._prune_node(arena, arena.root)
        arena.recompute_sibling_indices(arena.root)
        return arena

    @classmethod
    def _prune_node(cls, arena: TreeArena, node_id: NodeId) -> None:
        nodes = arena.nodes
        for cid in list(nodes[node_id].children):
            cls._prune_node(arena, cid)

        node = nodes[node_id]
        if node.kind == "program":
            if not node.children or nodes[node.children[-1]].kind != "<EOF>":
                eof = arena.alloc_synthetic("<EOF>", "<EOF>", is_block_end=False)
                nodes[eof].parent = node_id
                node.children.append(eof)
        elif node.kind in ("identifier", "expression_statement") and len(node.children) == 1:
            child_id = node.children[0]
            if nodes[child_id].kind in {"simple_wildcard", "var_wildcard", "multiple_wildcard"}:
                cls.replace_in_parent(arena, node_id, child_id)


class MyLang_to_PDA(Generic_to_PDA):
    def compile(self, arena: TreeArena) -> dict[str, PDA]:
        # Visit arena nodes using Generic_to_PDA helpers (visit_node_sequence,
        # visit_simple_wildcard, visit_var_wildcard, visit_multiple_wildcard, etc.)
        ...
        return self.finalize()
```

For full real-world examples, check:
- [pyttern/pytternfsm/java/tree_pruner.py](../pyttern/pytternfsm/java/tree_pruner.py) and [pyttern/pytternfsm/java/java_to_pda.py](../pyttern/pytternfsm/java/java_to_pda.py)
- [pyttern/pytternfsm/python/tree_pruner.py](../pyttern/pytternfsm/python/tree_pruner.py) and [pyttern/pytternfsm/python/python_to_pda.py](../pyttern/pytternfsm/python/python_to_pda.py)

---

## Step 4: `BaseProcessor` Subclass

Set `language` on your `BaseProcessor` subclass to match the `LanguageSpec.name`. `BaseProcessor` automatically inherits `generate_tree_from_code`, `generate_tree_from_file`, `get_language_extensions`, and `parse_diagnostics` from the registered `LanguageSpec`:

```python
from pyttern.language_processors import BaseProcessor
from pyttern.pytternfsm.PDA import PDA
from pyttern.subpattern.catalog import SubPatternCatalog
from pyttern.treesitter import TreeArena


class MyLangProcessor(BaseProcessor):
    language: str = "mylang"

    def prune_tree(self, arena: TreeArena) -> TreeArena:
        return MyLangTreePruner.prune(arena)

    def create_pda(
        self,
        pattern_tree: TreeArena,
        catalog: SubPatternCatalog | None = None,
    ) -> dict[str, PDA]:
        return MyLang_to_PDA().compile(pattern_tree)
```

---

## Step 5: Register the `LanguageSpec`

Build an immutable `LanguageSpec` with a lazy `grammar_loader` (invoked and cached on first parse):

```python
import tree_sitter
import tree_sitter_mylang

from pyttern.language_processors import LanguageSpec, register_language


def get_mylang_spec() -> LanguageSpec:
    return LanguageSpec(
        name="mylang",
        aliases=("ml",),
        extensions=("ml", "mlt"),
        grammar_name="tree-sitter-mylang",
        grammar_loader=lambda: tree_sitter.Language(tree_sitter_mylang.language()),
        syntax=MYLANG_SYNTAX,
        processor_factory=lambda **options: MyLangProcessor(**options),
        entry_rule="program",
        supports_subpatterns=False,
    )
```

### Option A: Programmatic Registration

Call `register_language(...)` before compiling or matching:

```python
register_language(get_mylang_spec())
```

### Option B: Automatic Plugin Discovery (`pyttern.languages` Entry Point)

If you distribute your language support as a separate Python package, advertise `get_mylang_spec` (or a `LanguageSpec` instance directly) under the `pyttern.languages` entry-point group. Pyttern discovers and loads it automatically on first registry access.

**Poetry (`pyproject.toml`):**
```toml
[tool.poetry.plugins."pyttern.languages"]
mylang = "my_pyttern_plugin:get_mylang_spec"
```

**PEP 621 (`pyproject.toml`):**
```toml
[project.entry-points."pyttern.languages"]
mylang = "my_pyttern_plugin:get_mylang_spec"
```

---

## Step 6: Use Your New Language

Once registered, the new language works across all Pyttern APIs, extension detection, the web visualizer, and the CLI:

```python
from pyttern import PytternMatcher, match_files
from pyttern.language_processors import determine_language, list_languages
from pyttern.pattern import PatternCompiler
from pyttern.treesitter import TreeArena

assert "mylang" in list_languages()
assert determine_language("example.ml") == "mylang"

arena = TreeArena.parse_for_language("...", "mylang")
pattern = PatternCompiler("mylang").compile_code("...")
result = pattern.matches("...")

# Or via PytternMatcher / match_files
matched = match_files("pattern.mlt", "source.ml", lang="mylang")
```

```bash
pyttern pattern.mlt source.ml --lang mylang
```

For the built-in Python and Java specifications, see [pyttern/language_processors/registry.py](../pyttern/language_processors/registry.py).
