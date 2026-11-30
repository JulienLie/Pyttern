# Python API Reference

Pyttern provides a modular Python API for compiling patterns, managing subpattern catalogs, running simulations against ASTs, and inspecting match results and variable environments.

---

## Core Components

```mermaid
graph TD
    Catalog[SubPatternCatalog] --> Compiler[PatternCompiler]
    PatternSource[Pattern File / Code / Dir] --> Compiler
    Compiler --> Compiled[CompiledPattern]
    TargetCode[Target Code File] --> Matcher[PytternMatcher]
    Compiled --> Matcher
    Catalog --> Matcher
    Matcher --> Result[MatchResult]
    Result --> Bindings[Variable Bindings & MatchSet]
```

---

## Key Classes & Modules

| Class / Module | Purpose |
|----------------|---------|
| [`PytternMatcher`](matcher.md) | Coordinates simulation execution, matching compiled patterns against target code. |
| [`match_files`](matcher.md#pyttern.main.match_files) | Convenience function for simple one-off pattern matching between files. |
| [`PatternCompiler`](compiler.md) | Compiles pattern files, code strings, or directory trees into `CompiledPattern` instances. |
| [`CompiledPattern`](compiler.md#pyttern.pattern.compiled.CompiledPattern) | Immutable hierarchy of compiled leaf automata and composite boolean trees. |
| [`SubPatternCatalog`](catalog.md) | Registry and index for loading, parsing, and resolving reusable subpatterns. |
| [`MatchResult`](result.md) | Immutable result data structure containing match status, node bindings, and child results. |

---

## Quick Example

```python
from pyttern import PytternMatcher
from pyttern.pattern import PatternCompiler
from pyttern.subpattern import SubPatternCatalog

# 1. Load catalog definitions
catalog = SubPatternCatalog.from_file("patterns/subpatterns.myt")

# 2. Compile pattern
compiler = PatternCompiler(language="python", catalog=catalog)
compiled = compiler.compile_code("for ? in ?: ?name = ?; ?name.append(?)")

# 3. Match against target source
matcher = PytternMatcher(catalog=catalog, match_details=True)
result = matcher.match_compiled(compiled, "src/worker.py")

if result:
    print(f"Matched! Found {result.count()} occurrences.")
    for binding in result.bindings:
        print("Variable bindings:", binding)
```
