# Pyttern Architecture & Performance Comparison: Python/ANTLR (`e2468c5`) vs. Rust+PyO3 (`1e4fb53`)

This report compares the legacy pure-Python/ANTLR implementation on `main` (`v0.4.12`, commit `e2468c5`) against the Rust-backed PyO3 implementation on `prototype/rust-pyo3` (commit `1e4fb53`) across architecture, codebase size, stage-level execution speed (parsing, PDA compilation, matching), per-category fixture sweeps, and batch scaling from 10 to 500 files.

---

## 1. Executive Summary

- **Combined full-sweep compute speedup (in-process, Python + Java)**: **20.57 s → 161.4 ms** (**127.4× faster** overall across all 412 parsed source files, 161 compiled patterns, and 444 pattern-vs-code matches).
- **By pipeline stage (in-process engine compute)**:
  - **Python Parsing** (210 files): **7,111.8 ms → 76.7 ms** (**92.7× faster**; **16.9×** even with full JSON parse-tree export at 420.2 ms)
  - **Java Parsing** (202 files): **3,516.2 ms → 5.95 ms** (**590.5× faster**; **237.4×** with JSON export at 14.8 ms)
  - **Python PDA Compilation** (110 patterns): **1,587.8 ms → 19.5 ms** (**81.5× faster**)
  - **Java PDA Compilation** (51 patterns): **1,759.6 ms → 3.18 ms** (**552.5× faster**)
  - **Python PDA Matching** (242 pairs): **2,999.6 ms → 44.4 ms** (**67.6× faster**)
  - **Java PDA Matching** (202 pairs): **3,594.6 ms → 11.7 ms** (**306.8× faster**)
- **End-to-end CLI / subprocess wall time (`hyperfine`)**: **7.7×–19.4× faster** across stage sweeps and **13.2× faster** at 500 Python files (4,714.6 ms → 356.3 ms), where the Rust+PyO3 runs are dominated by fixed Python interpreter startup (~320–400 ms).
- **Codebase & dependency footprint**: Handwritten Python dropped by **82.9%** (8,628 → 1,478 LOC; total Python 41,027 → 1,478 LOC after removing 32,399 LOC of generated ANTLR code), and Python runtime dependencies dropped from **12 packages** to **4** (`loguru`, `tqdm`, `graphviz`, `pyyaml`), backed by **8,248 LOC of Rust**.

---

## 2. Environment & Hardware

| Component | Value |
| :--- | :--- |
| CPU | `12th Gen Intel(R) Core(TM) i5-1245U` |
| Python Runtime | `Python 3.12.12` |
| Rust Toolchain | `rustc 1.85.1 (4eb161250 2025-03-15)` (release profile) |
| Benchmarking Tool | `hyperfine 1.16.1` |
| Old Baseline | `main` (`v0.4.12`, commit `e2468c5`) with `antlr4-python3-runtime==4.13.2` |
| New Implementation | `prototype/rust-pyo3` (commit `1e4fb53`) with `pyttern._rust` (PyO3 `0.24`) |

---

## 3. Architectural & Codebase Differences

### Architecture Side-by-Side

| Subsystem | Old Python (`e2468c5`) | New Rust + PyO3 (`1e4fb53`) |
| :--- | :--- | :--- |
| **Parsers / Grammars** | Pure-Python ANTLR4 (`Python3Lexer`/`Parser`, `JavaLexer`/`Parser`) generating Python heap objects | Tree-sitter native C/Rust parsers (`tree-sitter-pyttern` & `tree-sitter-jattern`) |
| **CST Representation** | Recursive Python `ParserRuleContext` / `TerminalNode` object graphs | Flat arena-allocated `TreeArena` (`Vec<NodeData>`) with index handles & O(1) sibling/parent/child navigation |
| **Tree Pruning** | Recursive Python AST/CST mutation & wrapping passes (`TreePruner`, `Java.tree_pruner`) | Single Rust pass over `TreeArena` (`python_to_pda`/`TreePruner`, `JavaTreePruner`, optional `TypeAnnotationPruner`) |
| **PDA Compilation** | Python `Python_to_PDA` / `Java_to_PDA` building Python state/transition dicts & objects | Rust `GenericToPda` shared core with `PythonToPda` and `JavaToPda` (`crates/pyttern-core/src/pytternfsm/`) |
| **PDA Simulation** | Pure-Python `Matcher` traversing ANTLR nodes with Python dict `Environment` copies | Rust `Matcher::match_pda` & `Matcher::match_pda_with_trace` over `TreeArena` indices with structural equality |
| **Subpatterns & Body Transforms** | Python `.myt` parsing + runtime body AST splicing | Rust `.myt` parser, isolated body substitution (`__var_{call_id}`), and `AND`/`OR`/`NOT` operators in `simulator/subpatterns.rs` |
| **Python Bindings** | Native Python classes throughout `pyttern/` | Direct Rust `#[pyclass]` types under `pyttern._rust` (`PatternCompiler`, `CompiledPattern`, `LeafPattern`, `CompositePattern`, `AndPattern`, `OrPattern`, `NotPattern`, `PytternMatcher`, `SubPatternCatalog`, `Match`, `MatchSet`, `MatchResult`, `RustNode`); GIL released via `py.allow_threads` and `rayon`-parallel `match_batch` |
| **Web Visualizer Backend** | Python `Flask` + `Flask-Session` + `Flask_Assets` + `flasgger` + `pymemcache` | Rust `axum` server (`crates/pyttern-web`) preserving `swagger_template.yml` and serving `dist/` |
| **Formalism Refinements** | Legacy `.pyh` syntax accepted; statement `AND` shared sibling offset quirks | `.pyh` removed; `q_prime == final_state` acceptance, `AND` sibling advancement by `max_idx + 1`, `?{0,n}` zero-item support, bounded `?:{m,n}` |
| **Python Runtime Dependencies** | 12 packages (`antlr4-python3-runtime`, `Flask`, `flasgger`, `cachelib`, `frozendict`, `pymemcache`, `Flask-Session`, `Flask_Assets`, `loguru`, `tqdm`, `graphviz`, `pyyaml`) | 4 packages (`loguru`, `tqdm`, `graphviz`, `pyyaml`) + native Rust extension `pyttern._rust` |

### Codebase Size Comparison (Measured LOC)

| Component | Old (`e2468c5`) Files / Total LOC (Non-Empty) | New (`1e4fb53`) Files / Total LOC (Non-Empty) | Change |
| :--- | :---: | :---: | :--- |
| **Python (ANTLR Generated, `pyttern/antlr/`)** | 14 files / 32,399 LOC (24,749) | 0 files / 0 LOC (0) | **−100% removed** |
| **Python (Handwritten, `pyttern/**/*.py`)** | 50 files / 8,628 LOC (7,127) | 18 files / 1,478 LOC (1,267) | **−82.9% total LOC** |
| **Python (All `.py` combined)** | 64 files / 41,027 LOC (31,876) | 18 files / 1,478 LOC (1,267) | **−96.4% total LOC** |
| **Python Type Stubs (`pyttern/_rust.pyi`)** | 0 files / 0 LOC | 1 file / 254 LOC (201) | New PEP 484 surface |
| **Rust Engine (`crates/pyttern-core/src/`)** | — | 33 files / 5,950 LOC (5,414) | Core parser, FSM, simulator, matcher |
| **Rust PyO3 Bindings (`crates/pyttern-py/src/`)** | — | 5 files / 1,710 LOC (1,567) | Direct `#[pyclass]` module |
| **Rust Web Server (`crates/pyttern-web/src/`)** | — | 4 files / 588 LOC (524) | `axum` API replacing Flask |
| **Rust Total (`crates/*/src/`)** | — | **42 files / 8,248 LOC (7,505)** | **100% native backend** |

---

## 4. Benchmark Methodology

### Fixture Corpus (`tests/tests_files/` & `tests/tests_files_jattern/`)

All files were preloaded from disk into memory before timing execution loops so filesystem I/O does not obscure parser/compiler/matcher performance:

- **Python Code (`parse_py`)**: **210 files** across 16 fixture folders (including the 28 CPython `asyncio` files under `tests/tests_files/large/`).
- **Python Patterns (`compile_py`)**: **110 `.pyt` files** (`13` legacy `.pyh` files and `diagnostic/*.pyt` negative-syntax test fixtures excluded). `.myt` subpatterns for each directory are preloaded once into a `SubPatternCatalog`.
- **Python Match Pairs (`match_py`)**: **242 `(pattern, code)` pairs** using pre-compiled patterns with `stop_at_first=True`.
- **Java Code (`parse_java`)**: **202 `.java` files** across 10 Jattern categories.
- **Java Patterns (`compile_java`)**: **51 `.jat` files**.
- **Java Match Pairs (`match_java`)**: **202 `(pattern, code)` pairs** using pre-compiled patterns with `stop_at_first=True`.
- **Library logging**: `loguru` logging under `"pyttern"` is disabled on both implementations for all runs.

### APIs Measured

1. **Parsing**:
   - Old: `PythonProcessor().generate_tree_from_code(code)` and `JavaProcessor().generate_tree_from_code(code)`.
   - New: `pyttern._rust.validate_syntax(code, lang)` (pure Tree-sitter parse in Rust without Python object/JSON allocation). In-process measurements also record `parse_tree_json(code, lang)` (Tree-sitter parse + Tree pruning + JSON string serialization) separately to quantify serialization cost.
2. **PDA Compilation**: `PatternCompiler(language).compile_code(pattern)`.
3. **Matching**: `compiled.matches(code, stop_at_first=True)`.
4. **Measurement Layers**:
   - **`hyperfine` End-to-End Subprocess** (`--warmup 2 --runs 5`): Captures real cold-start CLI/process wall time (including Python interpreter startup and JSON fixture loading).
   - **In-Process Engine Compute** (`time.perf_counter_ns()`, 1 warmup + 3 timed passes): Isolates pure Parse / Compile / Match CPU time inside a single live interpreter.

---

## 5. Stage-by-Stage Performance Results

![Stage Comparison: End-to-End hyperfine vs. In-Process Engine](images/stage_comparison.png)

### End-to-End Subprocess Wall Time (`hyperfine --warmup 2 --runs 5`)

| Stage | Corpus Size | Old Mean ± σ (ms) | Old Range (ms) | New Mean ± σ (ms) | New Range (ms) | Speedup (`hyperfine`) |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| **Python Parsing** | 210 files | 11,189.19 ± 279.85 | 10,836.46 … 11,552.98 | 577.49 ± 76.56 | 469.45 … 681.87 | **19.4×** |
| **Java Parsing** | 202 files | 5,129.28 ± 306.02 | 4,742.56 … 5,404.86 | 519.25 ± 53.97 | 432.68 … 572.24 | **9.9×** |
| **Python PDA Compile** | 110 patterns | 6,422.17 ± 1,320.01 | 4,970.30 … 7,831.33 | 710.15 ± 61.13 | 646.00 … 809.44 | **9.0×** |
| **Java PDA Compile** | 51 patterns | 4,763.91 ± 689.15 | 4,068.79 … 5,589.97 | 615.76 ± 55.55 | 520.68 … 662.14 | **7.7×** |
| **Python Matching** | 242 pairs | 8,722.64 ± 284.59 | 8,288.75 … 8,999.61 | 614.65 ± 56.20 | 517.22 … 658.10 | **14.2×** |
| **Java Matching** | 202 pairs | 10,461.86 ± 1,520.23 | 7,768.75 … 11,434.69 | 693.32 ± 69.33 | 584.00 … 765.53 | **15.1×** |

### Pure In-Process Engine Compute Time (3 Timed Passes After Warmup)

| Stage | Old Mean (ms) | New Mean (ms) | Speedup (In-Process) | Notes |
| :--- | :---: | :---: | :---: | :--- |
| **Python Parsing** | 7,111.81 | 76.70 | **92.7×** | `parse_tree_json`: **420.23 ms** (**16.9×** faster than Old tree build) |
| **Java Parsing** | 3,516.16 | 5.95 | **590.5×** | `parse_tree_json`: **14.81 ms** (**237.4×** faster than Old tree build) |
| **Python PDA Compile** | 1,587.77 | 19.48 | **81.5×** | Tree pruning + PDA construction in `crates/pyttern-core` |
| **Java PDA Compile** | 1,759.62 | 3.18 | **552.5×** | Tree-sitter Jattern CST → `GenericToPda` |
| **Python Matching** | 2,999.58 | 44.38 | **67.6×** | Index-based `TreeArena` simulation |
| **Java Matching** | 3,594.58 | 11.72 | **306.8×** | Zero Python AST traversal per step |
| **All Stages Combined** | **20,569.51** | **161.41** | **127.4×** | 0 runtime errors across all 444 pairs |

### Pipeline Phase Breakdown

![Pipeline Phase Time Distribution](images/phase_breakdown.png)

- **Python**: Parsing remains the largest single share in both implementations (60.8% Old vs. 54.6% New) due to the large CPython `asyncio` files in `tests/tests_files/large/`, while PDA compilation stays ~13.6%–13.9%. Matching shifts from 25.6% (3.00 s) to 31.6% (44.4 ms).
- **Java**: Pure Tree-sitter Java parsing drops so dramatically (**590.5×**, down to 5.95 ms total for 202 files) that parsing shrinks from 39.6% to 28.5%, making PDA matching (11.72 ms, 56.2%) the dominant share in Rust.

---

## 6. Per-Category Fixture Sweep & Semantic Agreement

Across the **444 `(pattern, code)` pairs** in the sweep, **442 / 444 (99.5%)** produced identical boolean match outcomes with zero errors:

- **`subpatterns/and/complex/double_def.pyt` vs. `double_def_ok.py`** (`Old=True`, `New=False` under default compiler settings): Expected behavioral difference because New's `PatternCompiler("python")` defaults to `prune_type_annotations=True`, whereas `IntAndStr` requires `prune_type_annotations=False` (as explicitly configured in `tests/tests_files/subpatterns/and/complex/test_complex_and_subpattern.py`).
- **`multiple_wildcard/params/multiple_params.pyt` vs. `simple_kwargs.py`** (`Old=False`, `New=True`): Reflects Tree-sitter grammar wildcard matching rules for keyword parameter forms.

![Speedup by Fixture Category](images/category_speedup.png)

Every single category exhibits at least **46×** speedup:
- **Python categories** range from **46.0×** (`integration`, `1,065.2 → 23.14 ms`) and **74.1×** (`subpatterns`, `1,546.3 → 20.86 ms`) up to **225.1×** (`simple_wildcards`) and **253.1×** (`simple_number_wildcard`). The largest Python corpus (`large`, 28 `asyncio` modules) drops from **5.51 s → 66.47 ms** (**82.9×**).
- **Java categories** range from **113.0×** (`number_wildcard`) up to **500×–630×** (`contains_wildcard`: `838.6 → 1.33 ms`, `multiple_compound_wildcard`: `1,215.9 → 2.23 ms`, `simple_compound_wildcard`: `1,194.1 → 2.30 ms`).

---

## 7. Batch Scaling Analysis (10 to 500 Files)

This benchmark compiles a Python structural pattern with multiple/body wildcards (`def ?fn(?*):\n    if ?cond:\n        ?*\n        return ?ret`) and matches it against `N` generated Python modules (`N ∈ {10, 50, 100, 250, 500}`) via `hyperfine --warmup 2 --runs 5`:

- **Old (`Python/ANTLR seq`)**: compiles pattern once + sequential `compiled.matches(code, stop_at_first=True)` over `N` files.
- **New (`Rust+PyO3 seq`)**: compiles pattern once + sequential `compiled.matches(code, stop_at_first=True)` over `N` files.
- **New (`Rust+PyO3 match_batch parallel`)**: compiles pattern once + `compiled.match_batch(codes, stop_at_first=True, parallel=True)` (uses `rayon` inside Rust with the Python GIL released).

![Batch Scaling Curve (10 to 500 Files)](images/scaling_curve.png)

| Files (`N`) | Old Sequential Mean ± σ (ms) | New Sequential Mean ± σ (ms) | New `match_batch(parallel=True)` Mean ± σ (ms) | Speedup (Parallel vs. Old) |
| :---: | :---: | :---: | :---: | :---: |
| **10** | 993.45 ± 50.90 | 366.54 ± 36.73 | 404.35 ± 15.04 | **2.5×** |
| **50** | 1,354.73 ± 38.01 | 374.09 ± 23.64 | 363.34 ± 61.17 | **3.7×** |
| **100** | 1,692.62 ± 23.39 | 320.33 ± 83.11 | 343.55 ± 38.53 | **4.9×** |
| **250** | 2,795.35 ± 169.66 | 366.19 ± 18.09 | 347.78 ± 27.95 | **8.0×** |
| **500** | 4,714.58 ± 198.56 | 394.84 ± 38.94 | 356.32 ± 61.43 | **13.2×** |

### Scaling Takeaways

1. **Linear ANTLR growth vs. flat Rust curve**: Old scales linearly at **~7.6 ms per extra file** (993 ms at 10 files → 4,715 ms at 500 files). New stays nearly flat at **~320–400 ms total subprocess wall time** across the entire 10–500 range.
2. **Where the `~350 ms` floor comes from**: Cold Python interpreter startup, importing `pyttern`, generating the synthetic file strings in Python, and `rayon` thread-pool setup dominate below 500 small-to-medium files, so `match_batch(parallel=True)` only pulls clearly ahead of sequential PyO3 around **N ≥ 250–500** (`356.3 ms` vs `394.8 ms` at `N = 500`, `1.11×`). For larger codebases or expensive wildcard backtracking, `match_batch(parallel=True)` avoids Python-loop and GIL acquisition overhead completely.
