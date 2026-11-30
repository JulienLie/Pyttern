# Subpatterns & Bodies

Subpatterns are modular, reusable pattern components defined in `.myt` files. They allow query authors to encapsulate common programming idioms, handle alternative syntactic structures, express zero-width negative guards, and pass statements as bodies into structural wrappers.

---

## Quick Reference Syntax Table

| Construct | Syntax | Context | Description |
| :--- | :--- | :--- | :--- |
| **Disjunction (OR)** | `$|Name(?arg1, ?arg2)` | Subpattern Header | Matches if **at least one** transformation branch matches. |
| **Conjunction (AND)** | `$&Name(?arg1, ?arg2)` | Subpattern Header | Matches if **all** transformation branches match within the target scope (unordered). |
| **Negation (NOT)** | `$!Name(?arg1, ?arg2)` | Subpattern Header | Zero-width negative lookahead. Matches if the transformation is **absent** from scope. |
| **Compound Header (Body)** | `$<op>Name(?args): ?body` | Subpattern Header | Declares that the subpattern accepts an injected caller statement body `?body`. |
| **Transformation Branch** | `$# branch_label` | Subpattern Definition | Demarcates an alternative candidate implementation branch. |
| **Body Placeholder** | `?body` | Transformation Body | Statement wildcard where caller block statements are spliced. |
| **Statement Call Site** | `?$Name(?arg1, ?arg2)` | Pattern Statement | Invokes the subpattern as a standalone statement. |
| **Expression Call Site** | `while ?$Name(?args):` | Pattern Expression | Invokes the subpattern inside an expression (condition, loop test, etc.). |
| **Compound Call Site** | `?$Name(?args):` | Pattern Compound | Invokes the subpattern and passes an indented block or inline statement. |

---

## Defining Subpatterns (`.myt` Files)

A subpattern definition consists of a **Header Declaration** followed by one or more **Transformation Blocks** delimited by `$#`.

### 1. Header Declaration

The header specifies the subpattern name, logical operator, formal parameters, and optional body declaration:

```python
# Simple subpattern (no body accepted)
$<op>SubPatternName(?arg1, ?arg2)

# Compound subpattern (accepts caller statement body)
$<op>SubPatternName(?arg1, ?arg2): ?body
```

- **`$`**: Subpattern symbol prefix.
- **`<op>`**: Logical operator: `|` (OR), `&` (AND), or `!` (NOT).
- **`SubPatternName`**: Unique identifier for the subpattern.
- **`(?arg1, ?arg2)`**: Formal parameters bound positionally to arguments provided at call sites.
- **`: ?body`**: Optional body wildcard declaration indicating this subpattern accepts an injected block.

---

## The Three Logical Operators

Pyttern provides three foundational operators for composing subpatterns:

### 1. Disjunction (`$|` - OR)

Matches if **at least one** transformation branch succeeds against the target code. If multiple branches match, each creates an alternative match candidate.

```python
$|Incr(?x)

$# augAssign
?x += 1

$# add_right
?x = ?x + 1

$# add_left
?x = 1 + ?x
```

### 2. Conjunction (`$&` - AND)

Matches if **all** transformation branches match within the active sibling scope, regardless of execution order. Branches are combined with variable consistency checks across candidate bindings.

```python
$&AssignBoth(?var1, ?var2)

$# assign_first
?var1 = ?

$# assign_second
?var2 = ?
```

### 3. Negation (`$!` - NOT)

Evaluates as a **Zero-Width Negative Lookahead**. It asserts that the specified transformation pattern does **not** occur within the active scope prior to subsequent statements.

```python
$!NoReturn()

$# return_stmt
return
```

When evaluated, a successful `$!` subpattern consumes no tokens or sibling AST nodes and exports no bindings from within its branches.

---

## Transformation Blocks (`$#`)

Each subpattern contains one or more transformation blocks representing candidate branches:

```python
$|AssignValue(?target, ?val)

$# standard_assignment
?target = ?val

$# walrus_assignment
(?target := ?val)
```

- **`$#`**: Delimiter for an individual transformation branch.
- **`branch_label`**: An alphanumeric label (e.g. `standard_assignment`) identifying the branch during debugging, inspection in `MatchResult.details`, and visualization in `pytternweb`.
- **Transformation Body**: Standard Pyttern statement patterns referencing formal parameters (`?target`, `?val`), local wildcards (`?temp`), or the declared body wildcard (`?body`).

### Internal Wildcards Isolation

Wildcards declared inside a transformation block that do not appear in the formal parameters header are treated as **internal wildcards**. 

During compilation, Pyttern automatically isolates internal wildcards by namespacing them with unique invocation identifiers (e.g. `__temp_1`). This prevents inadvertent variable collisions with variables in the calling pattern having the same name.

---

## Subpatterns with Body (Compound Subpatterns)

Subpatterns can wrap arbitrary statement blocks supplied by the calling pattern. This enables modular structural abstractions for context managers, transaction wrappers, exception handlers, and loop constructs.

### Defining a Compound Subpattern

To define a subpattern that accepts a body:
1. Append `: ?body` (or any named wildcard like `: ?stmts`) to the header declaration.
2. Place `?body` inside one or more transformation branches where caller statements should expand.

```python
$|MyWith(?ctx): ?body

$# WithAs
with ?ctx as ?:
    ?body

$# WithPlain
with ?ctx:
    ?body
```

```python
$!NoBareIf(?x): ?body

$# IfBranch
if ?x:
    ?body
```

!!! warning "Common Pitfall: `?:body` vs `: ?body`"
    - **Header Declaration Required**: A subpattern that receives a body **must** declare the body parameter in its header after a colon (e.g., `$|MyWith(?ctx): ?body`). Omitting `: ?body` causes a compile-time error: `ValueError: Subpattern '...' does not accept a body, but a body was provided.`
    - **Transformation Placeholder**: Inside transformation branches, reference the body parameter as a standard statement wildcard `?body` (e.g. `with ?ctx:\n    ?body`).
    - **Never Use `?:body`**: The syntax `?:body` is invalid ANTLR syntax and will cause a parsing error. Always use `: ?body` in the header and `?body` in the branch.

### Compile-Time Validation

`PatternCompiler` enforces body compatibility at pattern compile time:
- Calling a subpattern declared **with** `: ?body` without providing a body raises `ValueError: Subpattern '...' requires a body wildcard '(?body)', but no body was provided at call site.`
- Calling a subpattern declared **without** a body parameter with an injected body raises `ValueError: Subpattern '...' does not accept a body, but a body was provided.`

---

## Calling Subpatterns in Patterns (`.pyt`)

Subpatterns can be invoked at statement level, within expressions, or with block bodies.

### 1. Statement-Level Invocation

Invoke a subpattern with positional arguments:

```python
def ?func(?counter):
    ?$Incr(?counter)
    return ?counter
```

### 2. Expression-Level Invocation

Subpatterns can be invoked inside expressions, such as loop guards, conditional tests, or value assignments:

```python
while ?$Comp(?i, ?n):
    ?body
    ?$Incr(?i, 1)
```

### 3. Compound Invocation with Body

#### Multiline Indented Block
Supply caller statements as an indented block following a colon:

```python
def ?func(?lock):
    ?$MyWith(?lock):
        ?result = fetch_data()
        process(?result)
    return ?result
```

#### Inline Single Statement
Supply an inline statement directly after the colon:

```python
def ?():
    ?$Loop(?i, ?v): ?.append(?v)
```

### 4. Subpattern Composition & Nesting

Subpatterns can invoke other subpatterns within their transformation branches:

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

---

## Variable Scoping & Invariants

Subpattern evaluation follows rigorous lexical scoping and isolation invariants:

### 1. Parameter-to-Argument Mapping
When invoking `?$Sub(?caller_var)`, the caller argument `?caller_var` is mapped to the formal parameter. If identical names are used, the identity is preserved directly.

### 2. Caller Equality Constraints
Variables already bound in the calling scope act as **strict equality constraints** inside the subpattern and the injected `?body`. If a variable was bound to identifier `my_mutex` before the subpattern call, occurrences of that wildcard inside the body will only match `my_mutex`.

### 3. Body-Bound Variable Export
Any new variable bound for the first time inside an injected `?body` (e.g., `?result = fetch_data()`) is exported back to the calling pattern's environment. Downstream statements in the calling pattern can reference `?result` directly.

### 4. Negation Scope Boundaries
For negated subpatterns (`$!`), caller variables condition the absence check. However, any variables bound exclusively inside a negated body or branch are **strictly discarded** to maintain generalized negation semantics.

---

## Managing Subpatterns with `SubPatternCatalog`

Subpatterns must be registered in a `SubPatternCatalog` before pattern compilation and matching.

### Python API Usage

```python
from pyttern.subpattern import SubPatternCatalog
from pyttern.pattern import PatternCompiler
from pyttern import PytternMatcher
from pyttern.language_processors.languages import Languages

# 1. Initialize catalog and load definitions
catalog = SubPatternCatalog()
catalog.load_file("patterns/subpatterns/wrappers.myt", Languages.PYTHON)
# Or load directly from string:
# catalog.load_string(myt_code_str, Languages.PYTHON)

# 2. Compile pattern with active catalog
compiler = PatternCompiler(Languages.PYTHON, catalog=catalog)
pattern = compiler.compile("""
def ?func(?db):
    ?$MyWith(?db.lock):
        ?rec = ?db.fetch()
    return ?rec
""")

# 3. Match against target code
matcher = PytternMatcher(catalog=catalog, match_details=True)
result = matcher.match_compiled(pattern, "service.py")

if result:
    print(f"Matched function: {result.binding['func'].getText()}")
    print(f"Captured record: {result.binding['rec'].getText()}")
```

### CLI Usage

Pass subpattern definitions via `--subpatterns` (or `-s`):

```bash
pyttern audit_lock.pyt service.py --subpatterns patterns/subpatterns/wrappers.myt
```
