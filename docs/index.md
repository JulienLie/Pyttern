# Pyttern

**Pyttern** is a high-performance framework and domain-specific query engine for structural pattern matching over source code Abstract Syntax Trees (ASTs). Supporting both **Python** and **Java**, Pyttern turns complex architectural queries, refactoring detectors, and code search rules into expressive patterns compiled into formal Pushdown Automata (PDAs).

---

## Why Pyttern?

Traditional text-based tools (like `grep` or standard regex) fail when querying source code:
- Variable renaming and whitespace differences break regular expressions.
- Control flow nesting and statement reordering are difficult or impossible to capture.
- Structural scoping (e.g. "a call to `append` inside any loop body") requires parsing.

Pyttern parses patterns and targets using ANTLR grammars, compiling queries into Pushdown Automata that execute across the concrete syntax tree with formal environment binding.

```mermaid
graph LR
    P[Pattern File .pyt] --> C[PatternCompiler]
    C --> PDA[Pushdown Automaton]
    T[Target Code .py / .java] --> Parse[AST Parser]
    PDA --> M[PytternMatcher]
    Parse --> M
    M --> R[MatchResult / Bindings]
```

---

## Key Capabilities

=== "Rich Wildcard Algebra"
    Express flexible structural patterns using wildcards:
    - Single nodes: `?`
    - Named bindings: `?name`
    - Sequence repetition: `?*` and ranges `?{n, m}`
    - Statement blocks: `?:` and deep nesting `?:*`
    - Expression containment: `?<...>`

=== "Modular Subpatterns"
    Compose reusable subpatterns with logical branches:
    - Conjunction (AND): `$&Name(...)`
    - Disjunction (OR): `$|Name(...)`
    - Caller statement blocks: `?$Name(...): <body>`

=== "Directory Hierarchies"
    Structure multi-pattern queries across directories:
    - `and/`: Conjunction of sub-queries
    - `or/`: Disjunction of sub-queries
    - `not/`: Negative lookahead assertions

=== "Interactive Debugging"
    Inspect automaton execution step-by-step in your browser using `pytternweb`, or export publication-quality PDF diagrams via `pytterngraph`.

---

## Documentation Roadmap

- [Quickstart Guide](getting-started/quickstart.md): Run your first pattern match in under 5 minutes.
- [Installation](getting-started/installation.md): Installation options via pip, source, or Docker.
- [Wildcards Reference](syntax/wildcards.md): In-depth syntax and semantics of every wildcard operator.
- [Subpatterns & Bodies](syntax/subpatterns.md): Modular patterns, argument binding, and caller body injection.
- [CLI Reference](tools/cli.md): Command-line tools for automated scanning and batch matching.
- [Python API Reference](api/index.md): Developer API for integrating Pyttern into your analysis pipelines.
