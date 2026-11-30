# Pyttern Rust Architecture Guide (`crates/pyttern-core` & `crates/pyttern-py`)

This document explains the Rust compiled-PDA engine added to Pyttern, how its module layout mirrors the existing Python package (`pyttern/`), where it strictly preserves the formal Pushdown Automaton (PDA) model, and where it differs from the legacy Python + ANTLR4 pipeline.

---

## 1. High-Level Architecture

Pyttern keeps its CLI, Flask web application, Graphviz visualizers, Java processor (`JavaProcessor`), and `pytest` suite in Python (`pyttern/`), while delegating Python-language parsing, pruning, PDA compilation, and PDA simulation to a Rust workspace under `crates/`:

```text
Pyttern/
├── Cargo.toml                  # Rust workspace root (pyttern-core, pyttern-py)
├── crates/
│   ├── pyttern-core/           # Pure Rust PDA engine (zero Python/PyO3 dependencies)
│   └── pyttern-py/             # Thin PyO3 wrapper exposing `pyttern._rust`
└── pyttern/
    ├── _rust.pyi               # PEP 484 type stubs for `pyttern._rust` (used by mypy)
    ├── pattern/                # PatternCompiler / LeafPattern / CompositePattern (`backend="auto"|"rust"|"antlr"`)
    ├── subpattern/             # SubPatternCatalog mirroring `.myt` definitions to `RustCatalog`
    └── ...                     # CLI, web app, visualizers, legacy ANTLR Python & Java processors
```

- **`pyttern-core`** has **no Python or PyO3 dependency**: it can be built, tested (`cargo test`), linted (`cargo clippy`), and formatted (`cargo fmt`) purely with Cargo, and is structured so a future `crates/pyttern-wasm` crate can reuse it directly.
- **`pyttern-py`** compiles to `pyttern/_rust.so`, releasing the Python GIL (`py.allow_threads`) during parsing, matching, and `rayon`-parallel batch execution.

---

## 2. Module-by-Module Mapping (`pyttern/` vs. `crates/pyttern-core/`)

The Rust crate intentionally mirrors the Python package layout:

| Python (`pyttern/`) | Rust (`crates/pyttern-core/src/`) | Role |
| :--- | :--- | :--- |
| *(ANTLR `ParserRuleContext` / `TerminalNode`)* | `tree.rs` (`TreeArena`, `NodeData`) | Flat arena CST with O(1) `parent`, `left_child`, `right_sibling`, and `skip_siblings` navigation |
| `simulator/pda/PDA_alphabets.py` | `simulator/pda/alphabets.rs` | `NavigationAlphabet` (`P`, `RS`, `LC`) and `StackAlphabet` (`""`, `B`, `I`) |
| `simulator/pda/transition.py` | `simulator/pda/transition.rs` | `Transition`, `TransitionCondition` (`Node`, `Named`, `Call`), `DepthBound` |
| `simulator/pda/PDA.py` | `simulator/pda/pda.rs` | `Pda` 5-tuple `(Q, T, Γ, δ, q0, qf)` + JSON export (`to_json`) |
| `simulator/configuration.py` | `simulator/configuration.rs` | `Environment` (`merge` with structural tree equivalence) and `Configuration` |
| `simulator/Matcher.py` | `simulator/matcher.rs` | `Matcher::match_pda`, `start`, `step`, `match_node`, `get_next_node` |
| `simulator/subpatterns.py` | `simulator/subpatterns.rs` | `get_siblings`, `search`, `eval_base`, `and_operator`, `or_operator`, `not_operator`, `call_subpattern` |
| `language_processors/type_annotation_pruner.py` | `language_processors/type_annotation_pruner.rs` | `TypeAnnotationPruner` (return `-> T`, param `: T`, `x: T = 1`, bare `x: T`) |
| `language_processors/python_processor.py` | `language_processors/python_processor.rs` | `PythonProcessor` (`generate_tree_from_code`, `prune_tree`, `create_pda`, `compile_subpattern`) |
| `pytternfsm/python/tree_pruner.py` | `pytternfsm/tree_pruner.rs` | `TreePruner` (unwrap wildcard wrappers, strip empty `class Foo():` `()`, append `BlockEnd` & `<EOF>`) |
| `pytternfsm/generic_to_pda.py` | `pytternfsm/generic_to_pda.rs` | `GenericToPda` (`visit_terminal`, `add_up_transition`, `add_body_transition`, `?{m,n}`) |
| `pytternfsm/python/python_to_pda.py` | `pytternfsm/python_to_pda.rs` | `PythonToPda` (`define_boundaries`, wildcards `?`, `?*`, `?{m,n}`, `?x`, `?<...>`, `?:`, `?:{m,n}`, `?:*`, `?$Call`) |
| `subpattern/SubPattern.py` | `subpattern/subpattern.rs` | `SubPatternDef`, `SubPatternKind`, `prepare_transformation_tree`, `substitute_body` |
| `subpattern/subpattern_parser.py` & `_visitor.py` | `subpattern/parser.rs` | Parses `.myt` subpattern definitions via `tree-sitter-pyttern` |
| `subpattern/catalog.py` | `subpattern/catalog.rs` | `SubPatternCatalog` and call-site compiled PDA cache |
| `pattern/{compiler,compiled,result}.py` | `pattern/{compiler,compiled,result}.rs` | `PatternCompiler`, `CompiledPattern` (with `rayon` `match_batch`), `MatchResult`, `NodeSpan` |

---

## 3. Commonalities (Formal PDA Model Preserved)

The Rust engine implements the **exact same formal Pushdown Automaton** `(Q, T, Γ, δ, q0, qf)`:

1. **Navigation & Stack Alphabets**:
   - `NavigationAlphabet`: `Parent` (`P`), `RightSibling` (`RS`), `LeftChild` (`LC`).
   - `StackAlphabet`: `Epsilon` (`""`), `Body` (`"B"`), `Indent` (`"I"`).
2. **Transitions**:
   - Every transition is a 6-tuple `(q, alpha, A, t, q_prime, beta)` where `A` is `NodeTransition(name, down, up)`, `NamedTransition(name)`, or `CallTransition(subpattern_name, args, context_type, call_id)`.
3. **Acceptance by Final State**:
   - Matching Python's `Matcher.step()`, a configuration accepts as soon as a valid transition reaches `q_prime == pda.final_state`, without requiring the stack to be empty on the terminal branch.
4. **Subpattern Operators (`AND`, `OR`, `NOT`)**:
   - `AND`: matches branches across independent sibling offsets while enforcing disjoint variable bindings for distinct variables at the same sibling index (`indices[a] == indices[b]`) and compatible `Environment::merge` across branches.
   - `OR`: evaluates positive branches across sibling offsets via `eval_base`, while anchoring branches that invoke a `NOT` subpattern at `siblings[0]`.
   - `NOT`: zero-width negative lookahead returning block sizes `0..k_limit` strictly prior to the earliest forbidden match.
5. **Body Substitution & Wildcard Isolation**:
   - Compound subpattern calls (`?$Loop(?x): ...`) isolate internal subpattern wildcards as `__var_{call_id}`, map formal parameters to caller argument variables, and substitute `?body` placeholders before compiling the transformation PDA.

---

## 4. Key Differences from Python / ANTLR

1. **Tree-sitter CST (`tree-sitter-pyttern`) instead of ANTLR4**:
   - Target code, `.pyt` patterns, and `.myt` subpatterns are all parsed with `tree-sitter-pyttern` into a flat `TreeArena` (`Vec<NodeData>`) instead of Python ANTLR `ParserRuleContext` objects.
   - Because Tree-sitter has no `StmtContext` or `ExprContext` wrapper around every statement/expression, `NodeTransition.name` uses Tree-sitter node kinds (`module`, `block`, `function_definition`, `assignment`, etc.) and `NodeTransition.expected_text` explicitly checks terminal text for named leaf nodes (`identifier`, `integer`, etc.).
   - Tree-sitter places `elif`/`else`/`except`/`finally`/`case` bodies inside clause nodes (`else_clause`, etc.); `?:` / `?:{m,n}` uses `'B'` stack framing so ascending out of clauses pops the exact indentation depth cleanly.
   - `TreePruner` strips empty `()` (`argument_list` with 0 children) on `class_definition` so `class Foo():` matches `class ?Name:` just as in ANTLR.
2. **Lightweight `RustNode` Bindings (`pyttern._rust.RustNode`)**:
   - On the Rust backend (`backend="auto"` / `"rust"`), `MatchResult.bindings` maps variable names to `RustNode` objects exposing `.kind`, `.text`, `.start_line`, `.start_col`, `.end_line`, `.end_col`, and a `.getText()` compatibility method, rather than ANTLR `ParserRuleContext` instances.
   - Per-step Python `Pyttern_listener` callbacks and Graphviz CST/PDA visualization continue to use the Python ANTLR backend (`backend="antlr"` or `PythonProcessor`).
3. **Formalism Fixes Adopted in Rust**:
   - **`AND_operator` sibling advancement**: When matching statements (`is_stmt`), `and_operator` advances past the last matched statement (`start_k = max_idx + 1`, matching `eval_base`) instead of starting at `max_idx`.
   - **`?{low, high}` zero-lower-bound support**: `?{0}` and `?{0, n}` allow 0 items instead of unconditionally consuming at least 1 sibling.
   - **Bounded compound wildcards `?:{m, n}`**: `PythonToPda` compiles bounded compound depths `m..=n` (using `'B'` stack framing) instead of ignoring `wildcard_number` as `python_to_pda.py` did.
4. **Dropped Legacy `.pyh` Syntax**:
   - Legacy bracketed AST-type wildcards (`?[Assign]{3}`, `?[While, For]:*`) are not supported in `pyttern-core`; use `backend="antlr"` if needed.
5. **GIL-Free Batch Parallelism**:
   - `RustCompiledPattern.match_batch(..., parallel=True)` releases the GIL and evaluates target files in parallel using `rayon`.

---

## 5. Developer Workflow

### Building the Rust Python extension (`pyttern._rust.so`)
```bash
PYO3_PYTHON="$(poetry env info --executable)" cargo build --release -p pyttern-py
cp target/release/lib_rust.so pyttern/_rust.so
```

### Rust Quality Checks & Tests
```bash
cargo fmt --all -- --check
PYO3_PYTHON="$(poetry env info --executable)" cargo clippy --workspace --all-targets -- -D warnings
cargo test --workspace
```

### Python Verification
```bash
poetry run mypy pyttern/
poetry run pytest
```

### Selecting a Backend in Python
```python
from pyttern.pattern.compiler import PatternCompiler

rust_compiler = PatternCompiler("python")                    # default ("auto" -> Rust)
antlr_compiler = PatternCompiler("python", backend="antlr")  # legacy ANTLR + listeners
```
