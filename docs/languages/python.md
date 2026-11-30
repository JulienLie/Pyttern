# Python Language Support

Pyttern natively supports Python source code matching using an ANTLR4-based Python 3 grammar.

---

## Grammar Coverage

Pyttern supports modern Python syntax constructs:
- Function and class definitions (`def`, `class`, async functions).
- Control flow structures (`if`, `elif`, `else`, `while`, `for`, `match-case`).
- Exception handling (`try`, `except`, `finally`, `raise`).
- Context managers (`with`, `async with`).
- Modern expressions: list/dict/set comprehensions, walrus operator (`:=`), generator expressions, lambda expressions.
- Type annotations in function signatures and variable assignments.

---

## Python Matching Examples

### 1. Decorator Matching
Find functions decorated with a specific decorator:

```python
@?decorator
def ?func(?*):
    ?*
```

### 2. Context Manager with Variable Binding
Find open calls bound to a file descriptor:

```python
with open(?path, ?) as ?fd:
    ?:*
        ?fd.write(?content)
```

### 3. Exception Handling
Find functions with bare `except` or `except Exception:` blocks:

```python
try:
    ?:
except Exception:
    ?:
```
