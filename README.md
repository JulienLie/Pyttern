# Pyttern

[![Documentation](https://img.shields.io/badge/docs-GitHub%20Pages-blue.svg)](https://julienlie.github.io/pyttern/)
[![Python Versions](https://img.shields.io/badge/python-3.11%20%7C%203.12%20%7C%203.13-blue.svg)](https://github.com/JulienLie/pyttern)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

Pyttern is a high-performance Python library and toolset designed for advanced structural pattern matching in source code. It extends standard programming syntax into an expressive query language that matches Abstract Syntax Trees (ASTs) rather than naive text tokens, with support for both **Python** and **Java**.

> 📖 **Full Documentation**: Explore tutorials, comprehensive syntax specifications, and API docs on the [Pyttern Documentation Hub](https://julienlie.github.io/pyttern/).

---

## Key Features

- **Structural AST Matching**: Query code based on its parsed AST, unaffected by variable names, formatting, or comments.
- **Expressive Wildcard Syntax**: Rich matching constructs including anonymous (`?`), named binding (`?x`), ranges (`?{n, m}`), sequences (`?*`), body (`?:`), deep body (`?:*`), and containment (`?<...>`).
- **Modular Subpatterns & Bodies**: Define reusable subpattern libraries with logical composition (`$&` for AND, `$|` for OR) and supply statement bodies (`?$Name(...): <body>`).
- **Multi-File & Directory Logic**: Compose file hierarchies with `and/`, `or/`, and `not/` directory structures for complex architectural checks.
- **Multi-Language Architecture**: Native processors for both **Python** and **Java**.
- **Interactive & Static Visualization**: Step through matching live with `pytternweb` or export publication-ready Pushdown Automata and Parse Tree graphs with `pytterngraph`.

---

## Installation

Install Pyttern directly from GitHub:

```bash
pip install git+https://github.com/JulienLie/pyttern.git
```

Or clone for local development:

```bash
git clone https://github.com/JulienLie/pyttern.git
cd pyttern
pip install -e .
```

---

## Syntax Quick Reference

Pyttern extends standard source code syntax with wildcards (`?`) and subpattern operators (`$`):

| Wildcard / Operator | Name | Description |
|---------------------|------|-------------|
| `?` | Simple Wildcard | Matches exactly one AST node (statement, expression, variable, etc.). |
| `?name` | Named Wildcard | Matches one element and binds it to `name`; enforces identity across recurrences. |
| `?{n, m}` | Range Wildcard | Matches between `n` and `m` sequence elements (e.g., arguments, statements). |
| `?*` | Sequence Wildcard | Matches zero or more elements in a sequence. |
| `?:` | Body Wildcard | Matches a node that defines a statement block (e.g. `if`, `for`, `def`). |
| `?:*` | Deep Body Wildcard | Matches a body nested at any indentation depth. |
| `?<...>` | Containment Wildcard | Matches if the enclosed sub-expression occurs anywhere inside the node. |
| `?$Name(args)` | Subpattern Call | Invokes a named subpattern definition with arguments. |
| `?$Name(args): <body>` | Subpattern with Body | Invocates a subpattern providing caller statement block evaluated within expansion. |
| `$|` / `$&` | Subpattern OR / AND | Defines branch alternatives (OR) or unordered multi-criteria conjunction (AND). |

---

## Usage

### Python API

```python
from pyttern import PytternMatcher, match_files
from pyttern.pattern import PatternCompiler
from pyttern.subpattern import SubPatternCatalog

# 1. Quick boolean matching
is_match = match_files("pattern.pyt", "target.py", lang="python")

# 2. Detailed matching with variable bindings
matcher = PytternMatcher(match_details=True)
res, details = matcher.match("pattern.pyt", "target.py", lang="python")
if res:
    print("Matched variables:", details.bindings)

# 3. Modular compilation with SubPatternCatalog
catalog = SubPatternCatalog.from_file("library.myt")
compiler = PatternCompiler(language="python", catalog=catalog)
compiled_pattern = compiler.compile_file("pattern.pyt")
result = matcher.match_compiled(compiled_pattern, "target.py")
```

### Command Line Interface

```bash
# Basic match
pyttern pattern.pyt target.py --lang python

# Match with detailed variable bindings and verbose output
pyttern pattern.pyt target.py --lang python --details -v

# Batch matching with wildcards / glob patterns
pyttern "patterns/*.pyt" "src/**/*.py"
```

### Visual Debugging & Web Interface

Step through pushdown automaton transitions and inspect parse tree bindings in your browser:

```bash
pytternweb
```
*Open [http://localhost:5000](http://localhost:5000) to inspect patterns interactively.*

To generate static PDF diagrams of Pushdown Automata (PDA) or Parse Trees (PT):

```bash
# Pushdown Automaton
pytterngraph pattern.pyt output_pda --type tpa --font-size 16

# Parse Tree
pytterngraph target.py output_pt --type pt --wrap-at 10
```

---

## Pattern Examples

### 1. Matching Variable Append in a Loop
```python
for ? in ?:
    ?item = ?
    ?item.append(?)
```

### 2. Deep Body Containment
Matches any function definition containing a return statement at any nesting level:
```python
def ?():
    ?:*
        return ?
```

### 3. Subpattern with Body
Matches custom resource acquisition or retry blocks by supplying caller statements into the subpattern's expansion:
```python
# Definition in library.myt:
$|WithLock(?lock)
$# lock_context
with ?lock:
    ?:body

# Calling pattern:
?$WithLock(?mu):
    critical_data.update(?val)
```

---

## Documentation & Learning More

- [Wildcards Guide](examples/wildcards.md): In-depth breakdown and multi-language examples.
- [Subpatterns Guide](examples/subpatterns.md): Modular composition, boolean operators, and body scoping.
- [Visualization Guide](examples/visualization.md): Detailed CLI options and configuration examples for graph output.
- [GitHub Pages Portal](https://julienlie.github.io/pyttern/): Comprehensive user guide, tutorials, and full Python API reference.

## License

Pyttern is distributed under the [MIT License](LICENSE).
