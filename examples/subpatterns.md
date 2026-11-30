# Sub-patterns Guide

Sub-patterns allow you to define reusable, modular, and logically complex pattern blocks. They are particularly useful for expressing design patterns, alternative implementations of equivalent operations, negative constraints (guards), or sharing variables across multiple query fragments.

---

## Syntax Overview

Sub-patterns are defined in `.myt` files using the `$` prefix and logical operators:

- `$<op>Name(?args)`: Simple subpattern header definition.
- `$<op>Name(?args): ?body`: Compound subpattern header definition accepting an injected caller statement body.
- `$# branch_label`: Demarcates an alternative transformation branch.
- `?body`: Placeholder inside a transformation branch where caller statements expand.
- `?$Name(?args)`: Call site invoking the subpattern as a statement or inside an expression.
- `?$Name(?args): <body>`: Call site supplying an indented block or inline statement body.

### Logical Operators

| Operator | Name | Semantics |
| :--- | :--- | :--- |
| **`$|`** | **Disjunction (OR)** | Matches if **at least one** transformation branch matches. |
| **`$&`** | **Conjunction (AND)** | Matches if **all** transformation branches match within target scope (unordered). |
| **`$!`** | **Negation (NOT)** | Zero-width lookahead. Matches if the transformation is **absent** from scope. |

---

## Anatomy of a Sub-pattern File

A sub-pattern definition lives in a `.myt` file and consists of a **Header Declaration** followed by one or more **Transformation Blocks**.

### 1. Header Declaration

Specifies the entry point, logical combination rule, formal parameters, and optional body placeholder:

```python
# Simple subpattern (does not accept a body)
$|SubPatternName(?arg1, ?arg2)

# Compound subpattern (accepts an injected caller body)
$|SubPatternName(?arg1, ?arg2): ?body
```

- **`$`**: Indicates the subpattern construct.
- **`|`**, **`&`**, or **`!`**: The logical combination operator (`|` for OR, `&` for AND, `!` for NOT).
- **`SubPatternName`**: Unique name identifying the subpattern in catalogs.
- **`(?arg1, ?arg2)`**: Positional parameters (named wildcards) bound upon invocation.
- **`: ?body`**: Declares that this subpattern accepts an injected block body.

### 2. Transformation Blocks

Each transformation block represents a candidate branch:

```python
$# branch_label
statement_pattern_1
statement_pattern_2
```

- **`$#`**: Delimits individual transformation branches.
- **`branch_label`**: An alphanumeric identifier useful for debugging, logging, and inspection in `MatchResult` and `pytternweb`.
- **Statements**: Standard Pyttern code syntax referencing parameter placeholders, local wildcards, or `?body`.

---

## Core Walkthrough Examples

All examples below are drawn directly from the verified Pyttern test suite (`tests/tests_files/subpatterns/`).

### 1. Alternative Implementations (OR Operator `$|`)

A common requirement is matching multiple syntactic expressions that represent the same operation, such as incrementing a counter.

**Subpattern Definition (`incr.myt`):**
```python
$|Incr(?x)

$# augAssign
?x += 1

$# add_right
?x = ?x + 1

$# add_left
?x = 1 + ?x
```

**Caller Pattern (`increment.pyt`):**
```python
def ?(?*):
    ?:*
        for ?i in range(?*):
            ?$Incr(?i)
```

**Matches target code like:**
```python
def count_items(items):
    total = 0
    for idx in range(len(items)):
        total += 1          # Matches branch 'augAssign'
        idx = idx + 1       # Matches branch 'add_right'
```

---

### 2. Multi-Criteria Conjunction (AND Operator `$&`)

The `$&` operator enforces that **all** transformation branches match against the active sibling scope in any order.

**Subpattern Definition (`assign.myt`):**
```python
$&Assign(?var1, ?var2)

$# assign_var_1
?var1 = ?

$# assign_var_2
?var2 = ?
```

**Caller Pattern (`assign.pyt`):**
```python
?a = 0
?b = 0
?$Assign(?a, ?b)
c = ?
```

**Matches target code like:**
```python
x = 0
y = 0
y = 42       # Both y and x are assigned (in either order)
x = 100
c = "done"
```

---

### 3. Structural Guard with Negation (NOT Operator `$!`)

The `$!` operator acts as a **Zero-Width Negative Lookahead**. It asserts the absence of a pattern within the current scope without advancing the match pointer.

**Subpattern Definition (`no_return.myt`):**
```python
$!Return()

$# Return
return
```

**Caller Pattern (`no_return.pyt`):**
```python
def ?(?*):
    ?$Return()
```

Matches any function definition whose body contains **no** return statements.

#### Compound Negation with Body
You can also negate structural wrappers. For instance, asserting that a critical section is **never** executed inside an unguarded `if` block:

```python
$!NoBareIf(?x): ?body

$# IfBranch
if ?x:
    ?body
```

---

### 4. Compound Subpatterns with Body (`$<op>Name(...): ?body`)

Compound subpatterns allow calling patterns to inject arbitrary statement blocks into the subpattern's expansion. This is ideal for context managers, transaction wrappers, loops, or error-handling blocks.

**Subpattern Definition (`my_with.myt`):**
```python
$|MyWith(?ctx): ?body

$# WithAs
with ?ctx as ?:
    ?body

$# WithPlain
with ?ctx:
    ?body
```

!!! warning "Common Pitfall: `?:body` vs `: ?body`"
    - **Header Declaration Required**: The header **must** declare `: ?body` after the parameter list (e.g., `$|MyWith(?ctx): ?body`). Subpatterns defined without `: ?body` will raise an error if invoked with a body: `ValueError: Subpattern '...' does not accept a body, but a body was provided.`
    - **Transformation Placeholder**: Inside the transformation branch, write `?body` as a normal statement wildcard (e.g., `with ?ctx:\n    ?body`).
    - **Invalid Syntax**: Never use `?:body`—it is invalid ANTLR syntax and will cause a parse error.

#### Calling with a Multiline Block
In your pattern file, invoke the subpattern followed by a colon and an indented block:

```python
def ?func(?lock):
    ?$MyWith(?lock):
        ?result = fetch_data()
        process(?result)
    return ?result
```

#### Calling with an Inline Statement
Alternatively, pass a single statement directly on the same line:

```python
def ?():
    ?$MyWith(?lock): log_access()
```

#### Variable Scoping & Body Export
- **Lexical Constraints**: Variables bound in outer scopes (like `?lock` and `?func`) act as strict equality constraints inside the body.
- **Variable Export**: Any new variable introduced inside `?body` (such as `?result = fetch_data()`) is exported back into the caller's environment, allowing downstream lines (e.g. `return ?result`) to reference it.
- **Negation Safety**: For `$!` (NOT) subpatterns, variables bound exclusively inside the body are discarded to ensure sound negation semantics.

---

### 5. Expression Subpatterns & Composition

Subpatterns are not restricted to statement positions—they can be evaluated inside expressions, and can invoke other subpatterns within their transformation branches.

**Subpattern Definition 1: Comparison Operators (`comp.myt`):**
```python
$|Comp(?left, ?right)

$# eq
?left == ?right

$# ne
?left != ?right

$# lt
?left < ?right

$# le
?left <= ?right

$# gt
?left > ?right

$# ge
?left >= ?right
```

**Subpattern Definition 2: Loop Abstraction (`loop.myt`):**
```python
$|Loop(?i, ?n)

$# for_loop
for ?i in range(?n):
    ?

$# while_loop
while ?$Comp(?i, ?n):
    ?
    ?$Incr(?i, 1)
```

**Caller Pattern (`loop.pyt`):**
```python
def foo():
    ?$Loop(?i, ?v)
```

Here, `Loop` uses `?$Comp(?i, ?n)` inside the `while` condition expression, and `?$Incr(?i, 1)` as an increment statement within the loop body.

---

## Managing Subpatterns with `SubPatternCatalog`

Pyttern organizes subpatterns through the `SubPatternCatalog`, which compiles and indexes definitions from files or directories.

### Python API Usage

```python
from pyttern.subpattern import SubPatternCatalog
from pyttern.pattern import PatternCompiler
from pyttern import PytternMatcher
from pyttern.language_processors.languages import Languages

# 1. Initialize catalog and load definitions
catalog = SubPatternCatalog()
catalog.load_file("patterns/subpatterns/my_with.myt", Languages.PYTHON)

# 2. Compile pattern with active catalog
compiler = PatternCompiler(Languages.PYTHON, catalog=catalog)
pattern = compiler.compile("""
def ?func(?lock):
    ?$MyWith(?lock):
        ?result = fetch_data()
    return ?result
""")

# 3. Match against target code
matcher = PytternMatcher(catalog=catalog, match_details=True)
result = matcher.match_compiled(pattern, "service.py")

if result:
    print(f"Matched function: {result.binding['func'].getText()}")
    print(f"Lock identifier:  {result.binding['lock'].getText()}")
    print(f"Exported result:  {result.binding['result'].getText()}")
```

### CLI Usage

Pass the subpattern definition file or folder directly to the `pyttern` CLI:

```bash
pyttern pattern_with.pyt service.py --subpatterns patterns/subpatterns/my_with.myt
```
