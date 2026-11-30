# Pyttern Rust Architecture Guide (`crates/pyttern-core`, `crates/pyttern-py`, `crates/pyttern-web`)

This document describes Pyttern's Rust-first architecture. All Python and Java CST parsing, tree pruning, Pushdown Automaton (PDA) compilation, PDA simulation, composite pattern evaluation, and the HTTP API now run in Rust; Python serves solely as a thin PyO3 library wrapper, CLI entrypoint, and Graphviz PDF frontend.

---

## 1. High-Level Architecture

```text
Pyttern/
├── Cargo.toml                  # Rust workspace root (pyttern-core, pyttern-py, pyttern-web)
├── pyproject.toml              # maturin PEP 517 build backend for `pyttern._rust`
├── crates/
│   ├── pyttern-core/           # Pure Rust engine (zero Python/HTTP deps; WASM-ready)
│   ├── pyttern-py/             # Direct PyO3 `#[pyclass]` bindings exposing `pyttern._rust`
│   └── pyttern-web/            # Axum HTTP server preserving `swagger_template.yml`
└── pyttern/
    ├── __init__.py             # Direct re-exports from `pyttern._rust` + `match_files`
    ├── _rust.pyi               # PEP 484 type stubs for `pyttern._rust`
    ├── editor_support.py       # Code completions + Rust syntax diagnostics (`validate_syntax`)
    ├── main.py                 # `pyttern` & `pytternweb` CLI entrypoints
    ├── language_processors/    # Minimal `Languages` enum & file/code language detection
    ├── pattern/                # Direct re-exports of Rust pattern, compiler, & result `#[pyclass]` types
    ├── subpattern/             # Direct re-exports of Rust `SubPatternCatalog` & `ParsedSubPatternInfo`
    └── visualizer/             # Graphviz PDF visualizers (`pda_visualizer`, `pt_visualizer`, `pytterngraph_cli`)
        └── web/
            ├── swagger_template.yml  # Canonical OpenAPI 3.0.2 contract
            └── dist/                 # Frontend static bundle served by `pyttern-web`
```

- **`crates/pyttern-core`** has no Python or HTTP dependencies. It links against both local grammar crates (`tree-sitter-pyttern` and `tree-sitter-jattern`) and is structured so a future `crates/pyttern-wasm` crate can compile both Python and Java matching to WebAssembly.
- **`crates/pyttern-py`** directly exposes `Match`, `MatchSet`, `MatchResult`, `CompiledPattern`, `LeafPattern`, `CompositePattern`, `AndPattern`, `OrPattern`, `NotPattern`, `PatternCompiler`, `PytternMatcher`, `SubPatternCatalog`, `ParsedSubPatternInfo`, and `RustNode` as native `#[pyclass]` types under `pyttern._rust` (zero Python wrapper/conversion classes) and releases the Python GIL (`py.allow_threads`) during matching and `rayon`-parallel batch execution.
- **`crates/pyttern-web`** replaces the legacy Flask application with an `axum` server implementing all 10 `/api/*` endpoints, Swagger UI (`/apidocs/`, `/openapi.yaml`, `/apispec_1.json`), and `pyttern/visualizer/web/dist/` static serving while preserving `swagger_template.yml`.

---

## 2. Module Mapping (`crates/pyttern-core/src/`)

| Module | Role |
| :--- | :--- |
| `tree.rs` | `TreeArena`, `NodeData`, O(1) PDA navigation, OpenAPI `ParseTree` JSON export (`to_json_value`), Java empty `;` handling in blocks |
| `simulator/pda/` | Formal PDA `(Q, T, Γ, δ, q0, qf)` (`NavigationAlphabet`, `StackAlphabet`, `TransitionCondition`), plus Swagger PDA JSON export (`to_swagger_json_value`) |
| `simulator/configuration.rs` | `Environment` (`merge` with structural tree equivalence) and `Configuration` |
| `simulator/matcher.rs` | `Matcher::match_pda` and `Matcher::match_pda_with_trace` (`TraceStep` recorder replacing `Pyttern_listener`) |
| `simulator/subpatterns.rs` | `AND`, `OR`, `NOT`, `call_subpattern`, and body substitution evaluation |
| `language_processors/` | `Languages` (`Python`, `Java`), `LanguageProcessor` trait, `Processor`, `PythonProcessor`, `JavaProcessor`, `TypeAnnotationPruner` |
| `pytternfsm/generic_to_pda.rs` | Shared CST-to-PDA compiler (`visit_terminal`, `add_up_transition`, `add_body_transition`, `?{m,n}` / `#(m,n)`, zero-or-more containers) |
| `pytternfsm/{tree_pruner,python_to_pda}.rs` | Python `TreePruner` & `PythonToPda` (`?`, `?*`, `?{m,n}`, `?x`, `?<...>`, `?:`, `?:{m,n}`, `?:*`, `?$Call`) |
| `pytternfsm/java/` | `JavaTreePruner` & `JavaToPda` (`#`, `#*`, `#(m,n)`, `#x`, `#<...>`, `# { ... }`, `#(m,n) { ... }`, `#* { ... }`) |
| `subpattern/` | `.myt` parser, `SubPatternDef`, body transformation preparation, `SubPatternCatalog` |
| `pattern/` | `PatternCompiler`, `CompiledPattern`, `CompositePattern` (`AND`/`OR`/`NOT`), `PytternMatcher`, `MatchResult` |
| `editor_support.rs` | `validate_syntax` (Tree-sitter `ERROR`/`MISSING` spans), `try_detect_language`, `determine_language_from_path` |

---

## 3. Commonalities & Key Differences vs. the Legacy Python/ANTLR Pipeline

### Preserved Formalism
1. **Formal PDA Model**: Identical `(Q, T, Γ, δ, q0, qf)` states, stack alphabet (`""`, `"B"`, `"I"`), navigation moves (`P`, `RS`, `LC`), and acceptance on `q_prime == final_state`.
2. **Subpattern Operators**: Identical `AND` (independent sibling offsets + disjoint variable bindings), `OR` (`NOT`-branch anchoring vs. `eval_base`), `NOT` (negative lookahead `0..k_limit`), and isolated body substitution (`__var_{call_id}`).
3. **Java/Jattern Wildcards**: `#`, `#name`, `#*`, `#(m)`, `#(m,n)`, `#<...>`, `# { ... }`, and `#* { ... }` match the legacy Java ANTLR engine across nested blocks, constructors, `try`/`catch`/`finally`, `switch` statement groups, arrays, and variable declarators (`# = 0` matching `arr[] = 0`).

### Differences & Simplifications
1. **0% ANTLR, 0% Flask, & Direct PyO3 Classes**: `pyttern/antlr/`, `pyttern/simulator/`, `pyttern/pytternfsm/`, `Pyttern_listener.py`, `pyttern_error_listener.py`, and `visualizer/web/application.py` have been removed. `PatternCompiler`, `CompiledPattern`, `LeafPattern`, `CompositePattern`, `AndPattern`, `OrPattern`, `NotPattern`, `PytternMatcher`, `SubPatternCatalog`, `ParsedSubPatternInfo`, `Match`, `MatchSet`, and `MatchResult` are all native Rust `#[pyclass]` types re-exported directly from `pyttern._rust` with no Python wrapper classes or dict-conversion bridges.
2. **JSON-Backed Visualizers**: `pda_visualizer.py` and `pt_visualizer.py` render directly from Rust Swagger PDA dicts (`compile_pda_json`) and `ParseTree` dicts (`parse_tree_json`).
3. **Lightweight Bindings (`RustNode`)**: Variable bindings expose `RustNode` (`.kind`, `.text`, `.start_line`, `.start_col`, `.end_line`, `.end_col`, `.getText()`).
4. **Formalism Refinements**: Statement `AND` advances by `max_idx + 1`, `?{0,n}` allows 0 items, `?:{m,n}` enforces bounded compound depth, and legacy `.pyh` syntax is removed.
5. **Valid JSON Unbounded Upper Bounds**: `NodeTransition.up` serializes unbounded upper bounds as `"∞"` (rather than Python's non-standard `Infinity` literal) for clean RFC 8259 compliance in `pyttern-web`.

---

## 4. Developer Workflow

### Build the Python Extension (`pyttern._rust`)
```bash
PYO3_PYTHON="$(poetry env info --executable)" cargo build --release -p pyttern-py
cp target/release/lib_rust.so pyttern/_rust.so
# Or with maturin:
maturin develop --release
```

### Run the Rust Web Server (`pyttern-web`)
```bash
cargo run --release -p pyttern-web -- --host 0.0.0.0 --port 5000
# OpenAPI spec: /openapi.yaml, /apispec_1.json, Swagger UI: /apidocs/
```

### Rust & Python Quality Checks
```bash
cargo fmt --all -- --check
PYO3_PYTHON="$(poetry env info --executable)" cargo clippy --workspace --all-targets -- -D warnings
cargo test --workspace
poetry run mypy pyttern/
poetry run pytest -q
```
