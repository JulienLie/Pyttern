# Wildcards Reference

Pyttern provides a rich syntax of wildcards to specify placeholders across various AST scopes.

---

## Complete Wildcard Reference

| Symbol | Name | Description | Example Pattern |
|--------|------|-------------|-----------------|
| `?` | Anonymous Single | Matches exactly 1 AST node of any type. | `? = ? + 1` |
| `?name` | Named Binding | Matches 1 AST node and binds it to `name`. Repeated occurrences enforce AST equality. | `?x = ?; ?x.start()` |
| `?{n, m}` | Range | Matches between `n` and `m` items in a sequence. | `func(?{1, 3})` |
| `?*` | Sequence | Matches zero or more items in a sequence. | `def ?(?*):` |
| `?:` | Immediate Body | Matches a statement block directly subordinate to a parent compound statement. | `while ?:`<br>&nbsp;&nbsp;&nbsp;&nbsp;`?:` |
| `?:*` | Deep Body | Searches down through any number of nested statement blocks. | `def ?():`<br>&nbsp;&nbsp;&nbsp;&nbsp;`?:*`<br>&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;`return ?` |
| `?<...>` | Containment | Matches if the enclosed pattern occurs anywhere within the node. | `?< logger.error(?) >` |
| `?$Name(...)` | Subpattern Call | Calls a named subpattern definition with arguments. | `?$FormatValue(?x)` |
| `?$Name(...):` | Subpattern with Body | Invocates subpattern passing a caller statement block. | `?$WithLock(?mu):`<br>&nbsp;&nbsp;&nbsp;&nbsp;`?db.save()` |

---

## Detailed Semantics

### Anonymous Wildcard (`?`)
Used when you care about the presence of a statement, expression, or identifier, but do not need to refer to it later:
```python
def ?():
    return ?
```

### Named Wildcard (`?name`)
Used to enforce identity or extract results:
```python
# Ensures the returned object was instantiated within this function
def create_instance():
    ?instance = ?Class()
    return ?instance
```

### Sequence Wildcard (`?*`)
Essential for ignoring non-essential statements between key structural anchors:
```python
# Finds functions where 'connect' is called and eventually followed by 'disconnect'
def ?(?*):
    ?*
    ?client.connect(?)
    ?*
    ?client.disconnect()
    ?*
```

### Deep Body Wildcard (`?:*`)
Allows matching deeply nested logic without having to predict the exact hierarchy of `if`, `while`, or `try` blocks:
```python
# Matches any function that contains an exit or sys.exit call anywhere inside it
def ?():
    ?:*
        sys.exit(?)
```

### Containment Wildcard (`?<...>`)
Tests whether an expression is present as a subtree of an enclosing node:
```python
# Matches if statements whose condition contains a call to is_authenticated()
if ?< ?user.is_authenticated() >:
    ?:
```
