# AST Pattern Matching Concepts

Pyttern is built on the concept of **structural pattern matching on Concrete and Abstract Syntax Trees**. Understanding how Pyttern views source code helps in writing clean, reliable patterns.

---

## AST vs Text-Based Matching

Traditional approaches like regular expressions treat source code as flat streams of characters. Consequently, they suffer from:
1. **Formatting fragility**: Differences in line wraps, whitespace, indentation, or comments cause misses or false positives.
2. **Identifier variance**: Variable names differ across functions even if the algorithmic structure is identical.
3. **Scoping ignorance**: Regex cannot verify that an identifier used in statement A is the same identifier used in statement B.
4. **Hierarchical blindness**: Nesting (e.g. statement blocks inside `try`, `with`, or nested loops) cannot be parsed cleanly.

### How Pyttern Operates
1. **ANTLR Parsing**: Pyttern parses both pattern files (`.pyt`) and target code (`.py`, `.java`) into Concrete Syntax Trees using formal language grammars.
2. **Automaton Compilation**: The pattern tree is compiled into a Pushdown Automaton (PDA). Wildcards and structural operators become specialized states and stack transitions.
3. **Tree Simulation**: The Pyttern simulation engine walks the target syntax tree. When a transition matches an AST node, variable bindings are stored in the simulation environment.

---

## Pattern File Extensions

- `.pyt`: Standard Pyttern pattern file containing a Python-syntax query.
- `.myt`: Subpattern definitions file defining reusable blocks with `$|` or `$&`.
- `.java` / `.py`: Target code files to be inspected.

---

## Variable Bindings & Equality Constraints

When an element is matched using a named wildcard (`?name`), Pyttern binds the matched AST subtree into the current execution environment:

```python
?obj = ?factory.create()
?obj.initialize()
```

- In line 1, `?obj` matches a variable node (e.g. `client`).
- In line 2, `?obj` appears again. Pyttern tests that the node in line 2 matches the subtree bound to `?obj` from line 1.
- If a different variable appears in line 2 (e.g. `server.initialize()`), the transition fails and the simulator backtracks.
