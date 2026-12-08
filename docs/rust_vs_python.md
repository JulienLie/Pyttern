# Pyttern Architecture & 3-Way Performance Comparison: Python/ANTLR vs. Python/Tree-sitter vs. Rust/Tree-sitter

This report compares all three implementations of the Pyttern structural pattern matcher across architecture, codebase size, stage-level execution speed (parsing, PDA compilation, matching), per-category fixture sweeps, semantic agreement, and batch scaling from 10 to 500 files:

1. **Python/ANTLR** (`main` branch, `v0.4.16`, commit `e6b44db`): legacy pure-Python ANTLR4 lexers/parsers and AST visitors.
2. **Python/Tree-sitter** (`tree-sitter` branch, branched from `main`): native `tree-sitter-pyttern` + `tree-sitter-jattern` parsing flattened into a pure-Python flat index-based `TreeArena`, keeping the Python PDA compiler (`Generic_to_PDA` / `Python_to_PDA` / `Java_to_PDA`) and Python `Matcher` simulator while removing all ANTLR runtime/generated files.
3. **Rust/Tree-sitter** (`prototype/rust-pyo3` branch, commit `c6565c5`): native Rust engine (`crates/pyttern-core`) with `TreeArena`, shared `GenericToPda` compiler, stack-based `Matcher` simulator, and direct PyO3 (`pyttern._rust`) bindings.

---

## 1. Executive Summary

- **Combined full-sweep in-process compute speedup** (all 411 parsed source files, 161 compiled patterns, and 444 pattern-vs-code matches):
  - **Python/ANTLR → Python/Tree-sitter**: **23,621.2 ms → 960.8 ms** (**24.6× faster** overall just by replacing ANTLR4 with Tree-sitter + flat `TreeArena` in pure Python).
  - **Python/Tree-sitter → Rust/Tree-sitter**: **960.8 ms → 130.0 ms** (**7.39× faster** from native Rust compilation & PDA simulation).
  - **Python/ANTLR → Rust/Tree-sitter (end-to-end vs. legacy)**: **23,621.2 ms → 130.0 ms** (**181.7× faster**).
- **By pipeline stage (in-process engine compute)**:
  - **Python Parsing** (209 files): **7,111.2 ms** (`ANTLR`) → **488.4 ms** (`Python/Tree-sitter` full `TreeArena` build + pruning, **14.6×**; raw C parse `65.45 ms`, **108.7×**) → **49.43 ms** (`Rust` `validate_syntax`, **143.9×** vs. ANTLR, **9.88×** vs. `Python/Tree-sitter` arena).
  - **Java Parsing** (202 files): **5,060.9 ms** (`ANTLR`) → **27.40 ms** (`Python/Tree-sitter` full `TreeArena`, **184.7×**; raw C parse `3.66 ms`) → **3.93 ms** (`Rust`, **1,288.2×** vs. ANTLR, **6.98×** vs. `Python/Tree-sitter`).
  - **Python PDA Compilation** (110 patterns): **2,166.6 ms** (`ANTLR`) → **47.93 ms** (`Python/Tree-sitter`, **45.2×**) → **14.29 ms** (`Rust`, **151.6×** vs. ANTLR, **3.35×** vs. `Python/Tree-sitter`).
  - **Java PDA Compilation** (51 patterns): **2,439.8 ms** (`ANTLR`) → **15.37 ms** (`Python/Tree-sitter`, **158.8×**) → **1.78 ms** (`Rust`, **1,372.9×** vs. ANTLR, **8.65×** vs. `Python/Tree-sitter`).
  - **Python PDA Matching** (242 pairs): **4,055.4 ms** (`ANTLR`) → **327.57 ms** (`Python/Tree-sitter`, **12.4×**) → **48.27 ms** (`Rust`, **84.0×** vs. ANTLR, **6.79×** vs. `Python/Tree-sitter`).
  - **Java PDA Matching** (202 pairs): **2,787.4 ms** (`ANTLR`) → **54.13 ms** (`Python/Tree-sitter`, **51.5×**) → **12.29 ms** (`Rust`, **226.8×** vs. ANTLR, **4.40×** vs. `Python/Tree-sitter`).
- **End-to-end CLI / subprocess wall time (`hyperfine --warmup 2 --runs 5`)**:
  - **Python/ANTLR → Python/Tree-sitter**: **8.5×–17.6× faster** across stage sweeps and **7.4× faster** at 500 Python files (**4,042.7 ms → 544.1 ms**).
  - **Python/ANTLR → Rust/Tree-sitter**: **12.8×–31.3× faster** across stage sweeps and **11.8× faster** at 500 Python files (**4,042.7 ms → 342.5 ms**).
- **Semantic equivalence**: Python/Tree-sitter and Rust/Tree-sitter agree on **444 / 444 (100.0%)** pattern-vs-code pairs (`242/242` Python + `202/202` Java), and both agree with Python/ANTLR on **442 / 444 (99.5%)**.
- **Codebase footprint**: Removing ANTLR on the `tree-sitter` branch eliminates all **32,399 LOC** of generated parsers and reduces handwritten Python by **14.6%** (**8,628 → 7,368 LOC**; **−82.0%** total `.py` LOC vs. `main`).

---

## 2. Environment & Implementations

| Component | Value |
| :--- | :--- |
| CPU | `12th Gen Intel(R) Core(TM) i5-1245U` |
| Python Runtime | `Python 3.12.12` |
| Rust Toolchain | `rustc` release profile (`crates/pyttern-py`) |
| Benchmarking Tool | `hyperfine 1.16.1` |
| **Python/ANTLR Baseline** | Branch `main` (`v0.4.16`, `e6b44db`), `antlr4-python3-runtime==4.13.2` |
| **Python/Tree-sitter** | Branch `tree-sitter` (from `e6b44db`), `tree-sitter==0.26.0`, `tree-sitter-pyttern==0.1.1`, `tree-sitter-jattern==0.1.0` |
| **Rust/Tree-sitter** | Branch `prototype/rust-pyo3` (`c6565c5`), `pyttern._rust` (PyO3 + `rayon`) |

---

## 3. Architectural & Codebase Differences

### Architecture Side-by-Side

| Subsystem | Python/ANTLR (`main`) | Python/Tree-sitter (`tree-sitter`) | Rust/Tree-sitter (`prototype/rust-pyo3`) |
| :--- | :--- | :--- | :--- |
| **Parsers / Grammars** | Pure-Python ANTLR4 (`Python3Lexer`/`Parser`, `JavaLexer`/`Parser`) | C native Tree-sitter grammars (`tree-sitter-pyttern` & `tree-sitter-jattern`) | Rust/C native Tree-sitter grammars compiled directly into `pyttern._rust` |
| **CST Representation** | Recursive Python `ParserRuleContext` / `TerminalNode` object graphs | Flat Python list-backed `TreeArena` (`NodeData` with `__slots__`, integer `NodeId` indices, O(1) parent/child/sibling helpers) | Flat Rust `TreeArena` (`Vec<NodeData>`) with `usize` `NodeId` handles |
| **Tree Pruning** | Recursive ANTLR visitor AST mutation + `BlockEndContext` wrapping | Single in-place pass over Python `TreeArena` (`TreePruner`, `JavaTreePruner`, optional `TypeAnnotationPruner`) | Single Rust pass over `TreeArena` (`python/tree_pruner`, `java/tree_pruner`, optional `TypeAnnotationPruner`) |
| **PDA Compilation** | Python ANTLR visitors (`Python_to_PDA`, `Java_to_PDA`) | Pure-Python `Generic_to_PDA` shared base (`GrammarSpec` / `CompoundWildcardSpec`) with `Python_to_PDA` & `Java_to_PDA` over `TreeArena` | Rust `GenericToPda` shared core with `PythonToPda` & `JavaToPda` |
| **PDA Simulation** | Python `Matcher` traversing ANTLR objects | Python `Matcher` traversing `TreeArena` `NodeId`s + `ArenaNodeRef` lazy binding wrappers | Native Rust `Matcher` over `TreeArena` indices + `RustNode` wrappers; GIL released & `rayon`-parallel `match_batch` |
| **Subpatterns & Body** | ANTLR `.myt` visitor + AST node cloning/splicing | Tree-sitter `.myt` parser + `TreeArena.clone_subtree_from` + `isolate_internal_wildcards` | Rust `.myt` parser + `TreeArena` transforms in `simulator/subpatterns.rs` |
| **Web Visualizer / CLI** | Python `Flask` + `PtToJson` / `JsonListener` + Graphviz | Python `Flask` + `TreeArena.to_json_dict()` / `Matcher.match_with_trace()` + Graphviz (`ArenaNodeRef`) | Rust `axum` server (`crates/pyttern-web`) + Python thin CLI/visualizer |
| **Parser Dependencies** | `antlr4-python3-runtime==4.13.2` + 14 generated parser files | `tree-sitter>=0.25.0`, `tree-sitter-pyttern`, `tree-sitter-jattern` | Zero Python parser runtime deps; native `pyttern._rust` extension |

### Codebase Size Comparison (Measured LOC)

| Component | Python/ANTLR (`main`) | Python/Tree-sitter (`tree-sitter`) | Rust/Tree-sitter (`prototype/rust-pyo3`) |
| :--- | :---: | :---: | :---: |
| **Python ANTLR Generated (`pyttern/antlr/`)** | 14 files / 32,399 LOC (24,749) | **0 files / 0 LOC (−100%)** | **0 files / 0 LOC (−100%)** |
| **Python Handwritten (`pyttern/**/*.py`)** | 50 files / 8,628 LOC (7,127) | **49 files / 7,368 LOC (6,268)** *(−14.6%)* | **18 files / 1,478 LOC (1,267)** *(−82.9%)* |
| **Python All `.py` Combined** | 64 files / 41,027 LOC (31,876) | **49 files / 7,368 LOC (6,268)** *(−82.0%)* | **18 files / 1,478 LOC (1,267)** *(−96.4%)* |
| **Python Type Stubs (`pyttern/*.pyi`)** | 0 files / 0 LOC | 0 files / 0 LOC | 1 file / 254 LOC (201) |
| **Rust Workspace (`crates/*/src/*.rs`)** | — | — | **47 files / 8,790 LOC (7,970)** |

---

## 4. Benchmark Methodology

All three implementations were benchmarked fresh in isolated worktrees on the same machine and corpus preloaded from `tests/tests_files/` and `tests/tests_files_jattern/` before timing (with `loguru` logging under `"pyttern"` disabled):

- **Python Code (`parse_py`)**: **209 `.py` files** across 16 fixture folders (including the CPython `asyncio` files in `tests/tests_files/large/`).
- **Python Patterns (`compile_py`)**: **110 `.pyt` files** (`diagnostic/*.pyt` negative syntax fixtures excluded). Directory `.myt` files are preloaded into a `SubPatternCatalog`.
- **Python Match Pairs (`match_py`)**: **242 `(pattern, code)` pairs** evaluated with pre-compiled patterns and `stop_at_first=True`.
- **Java Code (`parse_java`)**: **202 `.java` files** across 10 Jattern fixture categories.
- **Java Patterns (`compile_java`)**: **51 `.jat` files**.
- **Java Match Pairs (`match_java`)**: **202 `(pattern, code)` pairs** evaluated with pre-compiled patterns and `stop_at_first=True`.
- **APIs Measured**:
  - **Parsing**: `PythonProcessor().generate_tree_from_code` / `JavaProcessor().generate_tree_from_code` for Python/ANTLR and Python/Tree-sitter (building pruned CST / `TreeArena`), plus raw C `tree_sitter.Parser.parse` timing reported alongside for Python/Tree-sitter; `pyttern._rust.validate_syntax` (plus `parse_tree_json` reported separately) for Rust/Tree-sitter.
  - **Compilation**: `PatternCompiler(lang, catalog=...).compile_code(pattern)`.
  - **Matching**: `compiled.matches(code, stop_at_first=True)`.
  - **Measurement Layers**:
    1. **`hyperfine --warmup 2 --runs 5`**: End-to-end subprocess wall time (includes Python interpreter startup, imports, and JSON fixture loading).
    2. **In-Process Engine Compute** (`time.perf_counter_ns()`, 1 warmup + 3 timed passes): Pure CPU compute inside a single live interpreter.

---

## 5. Stage-by-Stage Performance Results

![3-Way Stage Comparison: End-to-End hyperfine vs. In-Process Engine](images/stage_comparison.png)

### End-to-End Subprocess Wall Time (`hyperfine --warmup 2 --runs 5`)

| Stage | Corpus | Python/ANTLR Mean ± σ (ms) | Python/Tree-sitter Mean ± σ (ms) | Rust/Tree-sitter Mean ± σ (ms) | Speedup (Py+TS vs. ANTLR) | Speedup (Rust vs. Py+TS) | Speedup (Rust vs. ANTLR) |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **Python Parsing** | 209 files | 12,525.4 ± 1,538.4 | 951.9 ± 79.2 | 399.7 ± 63.9 | **13.2×** | **2.38×** | **31.3×** |
| **Java Parsing** | 202 files | 7,563.3 ± 1,394.8 | 583.2 ± 101.8 | 384.4 ± 24.8 | **13.0×** | **1.52×** | **19.7×** |
| **Python PDA Compile** | 110 patterns | 5,964.6 ± 800.9 | 571.9 ± 46.5 | 377.8 ± 25.5 | **10.4×** | **1.51×** | **15.8×** |
| **Java PDA Compile** | 51 patterns | 4,403.9 ± 315.8 | 437.9 ± 56.6 | 344.0 ± 51.7 | **10.1×** | **1.27×** | **12.8×** |
| **Python Matching** | 242 pairs | 12,769.7 ± 1,113.1 | 1,496.9 ± 66.3 | 494.8 ± 44.6 | **8.5×** | **3.03×** | **25.8×** |
| **Java Matching** | 202 pairs | 9,177.2 ± 524.0 | 521.9 ± 33.0 | 367.5 ± 26.5 | **17.6×** | **1.42×** | **25.0×** |

*(In cold-start subprocess runs, Rust/Tree-sitter approaches the fixed `~300–400 ms` Python startup & corpus-load floor across every stage, whereas Python/Tree-sitter pays additional Python object allocation during `TreeArena` construction and Python PDA simulation loops.)*

### Pure In-Process Engine Compute Time (Mean of 3 Passes After Warmup)

| Stage | Python/ANTLR (ms) | Python/Tree-sitter (ms) | Rust/Tree-sitter (ms) | Py+TS vs. ANTLR | Rust vs. Py+TS | Rust vs. ANTLR | Notes |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **Python Parsing** | 7,111.23 | 488.42 | 49.43 | **14.6×** | **9.88×** | **143.9×** | Py+TS raw C parse: **65.45 ms** (**108.7×**); Rust `parse_tree_json`: **333.34 ms** |
| **Java Parsing** | 5,060.92 | 27.40 | 3.93 | **184.7×** | **6.98×** | **1,288.2×** | Py+TS raw C parse: **3.66 ms**; Rust `parse_tree_json`: **15.14 ms** |
| **Python PDA Compile** | 2,166.56 | 47.93 | 14.29 | **45.2×** | **3.35×** | **151.6×** | Both share identical `TreeArena` + `GenericToPda` design |
| **Java PDA Compile** | 2,439.79 | 15.37 | 1.78 | **158.8×** | **8.65×** | **1,372.9×** | `JavaTreePruner` + `Java_to_PDA` vs. Rust `JavaToPda` |
| **Python Matching** | 4,055.35 | 327.57 | 48.27 | **12.4×** | **6.79×** | **84.0×** | Both include parsing each target snippet per pair inside `.matches(code)` |
| **Java Matching** | 2,787.38 | 54.13 | 12.29 | **51.5×** | **4.40×** | **226.8×** | Python stack-loop PDA simulation vs. native Rust simulation |
| **All Stages Combined** | **23,621.24** | **960.82** | **129.99** | **24.6×** | **7.39×** | **181.7×** | 0 runtime errors; 444/444 match agreement between Py+TS and Rust |

### Pipeline Phase Breakdown

![Pipeline Phase Time Distribution](images/phase_breakdown.png)

| Corpus | Implementation | Total (ms) | Parsing | PDA Compilation | PDA Matching |
| :--- | :--- | :---: | :---: | :---: | :---: |
| **Python** | **Python/ANTLR** | 13,333.15 | 7,111.23 ms (**53.3%**) | 2,166.56 ms (**16.2%**) | 4,055.35 ms (**30.4%**) |
| **Python** | **Python/Tree-sitter** | 863.91 | 488.42 ms (**56.5%**) | 47.93 ms (**5.5%**) | 327.57 ms (**37.9%**) |
| **Python** | **Rust/Tree-sitter** | 112.00 | 49.43 ms (**44.1%**) | 14.29 ms (**12.8%**) | 48.27 ms (**43.1%**) |
| **Java** | **Python/ANTLR** | 10,288.09 | 5,060.92 ms (**49.2%**) | 2,439.79 ms (**23.7%**) | 2,787.38 ms (**27.1%**) |
| **Java** | **Python/Tree-sitter** | 96.90 | 27.40 ms (**28.3%**) | 15.37 ms (**15.9%**) | 54.13 ms (**55.9%**) |
| **Java** | **Rust/Tree-sitter** | 18.00 | 3.93 ms (**21.8%**) | 1.78 ms (**9.9%**) | 12.29 ms (**68.3%**) |

Key takeaway: On **Python/Tree-sitter**, switching from ANTLR4 to C Tree-sitter shifts Python PDA compilation down from 16.2% to **5.5%** (**45.2×** faster), while flattening the C parse tree into Python `NodeData` objects + running pruning in Python accounts for the gap between raw C parsing (**65.45 ms**) and full `TreeArena` construction (**488.42 ms**). Moving the arena, compiler, and stack simulator into Rust removes that Python interpreter/allocation overhead completely (**7.39×** additional speedup overall).

---

## 6. Per-Category Fixture Sweep & Semantic Agreement

Across all **444 `(pattern, code)` pairs** (`242` Python + `202` Java):
- **Python/Tree-sitter vs. Rust/Tree-sitter**: **444 / 444 (100.0%) identical boolean outcomes**.
- **Tree-sitter (`Python` & `Rust`) vs. Python/ANTLR**: **442 / 444 (99.5%) identical boolean outcomes** with zero errors across every fixture:
  - `subpatterns/and/complex/double_def.pyt` vs. `double_def_ok.py` (`ANTLR=True`, `Py+TS=False`, `Rust=False` under default `prune_type_annotations=True`; matches `True` on both Tree-sitter engines when `prune_type_annotations=False` is passed as done in `test_complex_and_subpattern.py`).
  - `multiple_wildcard/params/multiple_params.pyt` vs. `simple_kwargs.py` (`ANTLR=False`, `Py+TS=True`, `Rust=True`): reflects Tree-sitter grammar wildcard matching rules for keyword parameter forms.

![Speedup by Fixture Category](images/category_speedup.png)

Every category in both languages sees substantial gains in **Python/Tree-sitter** and another large jump in **Rust/Tree-sitter**:
- **Python categories (`parse + compile + match`)**:
  - `Python/Tree-sitter` vs. `ANTLR` spans **5.3×** (`integration`: `1,214.9 → 231.3 ms`) and **11.2×** (`large` `asyncio` modules: `5,318.8 → 476.8 ms`) up to **54.5×** (`count`: `30.54 → 0.56 ms`).
  - `Rust/Tree-sitter` vs. `Python/Tree-sitter` adds another **3.2×–13.1×** (`subpatterns`: `93.45 → 28.25 ms`, `3.3×`; `large`: `476.8 → 44.7 ms`, `10.7×`; `integration`: `231.3 → 21.0 ms`, `11.0×`; `simple_wildcards`: `32.37 → 2.47 ms`, `13.1×`), reaching **51.8×–485.7×** total over ANTLR.
- **Java categories (`parse + compile + match`)**:
  - `Python/Tree-sitter` vs. `ANTLR` spans **26.4×** (`number_wildcard`: `101.3 → 3.84 ms`) up to **160.2×** (`trivial_case`: `962.1 → 6.01 ms`).
  - `Rust/Tree-sitter` vs. `Python/Tree-sitter` adds another **3.4×–10.0×**, reaching **182.7×–768.0×** total over ANTLR (`simple_compound_wildcard`: `1,427.6 → 12.26 → 1.86 ms`).

---

## 7. Batch Scaling Analysis (10 to 500 Files)

This benchmark compiles a Python structural pattern with multiple/body wildcards (`def ?fn(?*):\n    if ?cond:\n        ?*\n        return ?ret`) and matches it against `N` generated Python modules (`N ∈ {10, 50, 100, 250, 500}`) via `hyperfine --warmup 2 --runs 5`:

- **`Python/ANTLR (seq)`**: compiles pattern once + sequential `compiled.matches(code, stop_at_first=True)`.
- **`Python/Tree-sitter (seq)`**: compiles pattern once + sequential `compiled.matches(code, stop_at_first=True)` over Python `TreeArena`.
- **`Rust/Tree-sitter (seq)`**: compiles pattern once + sequential `compiled.matches(code, stop_at_first=True)` over `pyttern._rust`.
- **`Rust/Tree-sitter (match_batch parallel=True)`**: compiles pattern once + `compiled.match_batch(codes, stop_at_first=True, parallel=True)` using `rayon` with the GIL released.

![Batch Scaling Curve (10 to 500 Files)](images/scaling_curve.png)

| Files (`N`) | Python/ANTLR Mean ± σ (ms) | Python/Tree-sitter Mean ± σ (ms) | Rust Seq Mean ± σ (ms) | Rust Parallel Mean ± σ (ms) | Py+TS vs. ANTLR | Rust Parallel vs. Py+TS | Rust Parallel vs. ANTLR |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **10** | 836.8 ± 62.0 | 411.4 ± 61.2 | 351.1 ± 52.8 | 375.1 ± 68.5 | **2.0×** | **1.10×** | **2.2×** |
| **50** | 1,308.4 ± 413.4 | 508.8 ± 46.8 | 468.1 ± 45.1 | 441.6 ± 78.2 | **2.6×** | **1.15×** | **3.0×** |
| **100** | 1,965.8 ± 78.2 | 602.3 ± 44.2 | 492.7 ± 29.7 | 430.6 ± 48.0 | **3.3×** | **1.40×** | **4.6×** |
| **250** | 3,245.6 ± 148.4 | 675.8 ± 71.8 | 475.4 ± 53.0 | 449.2 ± 55.1 | **4.8×** | **1.50×** | **7.2×** |
| **500** | 4,042.7 ± 261.3 | 544.1 ± 47.5 | 354.6 ± 30.0 | 342.5 ± 39.4 | **7.4×** | **1.59×** | **11.8×** |

### Scaling Takeaways

1. **ANTLR's linear parsing wall vs. Tree-sitter in Python**: Python/ANTLR grows linearly from **837 ms** (10 files) to **4,043 ms** (500 files). Simply replacing ANTLR4 with Tree-sitter + `TreeArena` inside Python drops 500-file wall time to **544 ms** (**7.4× faster**).
2. **Where Rust separates further**: In pure-Python cold-start runs, Python interpreter startup (~300 ms) dominates small batches, so `Python/Tree-sitter` sits within `1.1×–1.6×` of Rust up to `N = 500`. Under sustained in-process workloads (or large multi-file batches without process restart overhead), Rust's **7.4×** compute advantage compounds continuously.
