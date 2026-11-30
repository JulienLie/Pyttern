# Wildcards & Pattern Syntax Guide

Pyttern extends programming language syntax with special wildcard characters and scoping operators. Because matching operates on the Abstract Syntax Tree (AST), wildcards match syntactic constructs (expressions, statements, bodies, or identifiers) rather than raw text.

---

## Wildcard Catalog

| Wildcard | Name | Target Scope | Semantics |
|----------|------|--------------|-----------|
| `?` | Simple | Any single AST node | Matches exactly 1 element (identifier, literal, expression, or statement). |
| `?name` | Named | Any single AST node | Matches 1 element and binds it to `name`. Repeated occurrences require AST equality. |
| `?{n, m}` | Range | Sequence context | Matches between `n` and `m` consecutive elements (arguments, statements, parameters). |
| `?*` | Sequence | Sequence context | Matches zero or more consecutive elements. |
| `?:` | Body | Block parent | Matches a block/body directly under a compound statement (e.g. `if`, `while`, `try`). |
| `?:*` | Deep Body | Recursive block | Matches a body nested at any indentation level within the node. |
| `?<...>` | Containment | Expression / Statement | Matches if the enclosed sub-pattern is present anywhere within the current node. |
| `?$Name(args)`| Subpattern Call | Statement / Expression | Invokes a reusable modular subpattern with arguments. |

---

## Detailed Examples

### 1. Simple Wildcard (`?`)
Matches exactly one node in the AST without storing its value.

**Python Pattern:**
```python
def ?():
    ? = 0
    return ?
```

**Matched Python Code:**
```python
def calculate():
    x = 0
    return "ok"
```

**Java Pattern:**
```java
public class ? {
    public int ?() {
        return ?;
    }
}
```

---

### 2. Named Wildcard (`?name`)
Binds the matched node to an environment variable. If `?name` appears multiple times, Pyttern enforces that both AST subtrees are structurally equivalent.

**Python Pattern:**
```python
def ?( ?var ):
    ?var.process()
    return ?var
```

**Matched Python Code:**
```python
def handle(record):
    record.process()
    return record
```

---

### 3. Range Wildcard (`?{n, m}`)
Matches a bounded number of elements within a sequence, such as function parameters, call arguments, or statements.

**Python Pattern:**
```python
def configure():
    flags = [?{2, 4}]
```

**Matched Python Code:**
```python
def configure():
    flags = ["debug", "verbose", "profile"] # 3 elements matches ?{2, 4}
```

---

### 4. Sequence Wildcard (`?*`)
Matches zero or more elements in a sequence. Essential for ignoring extraneous statements or parameters.

**Python Pattern:**
```python
def init(?*):
    ?*
    self.ready = True
    ?*
```

**Matched Python Code:**
```python
def init(host, port, timeout=30):
    log.info("Starting")
    self.ready = True
    self.start_worker()
```

---

### 5. Body Wildcard (`?:`)
Matches a direct child statement block of a compound statement.

**Python Pattern:**
```python
if ?cond:
    ?:
```

**Matched Python Code:**
```python
if status == 200:
    data = response.json()
    save(data)
```

---

### 6. Deep Body Wildcard (`?:*`)
Searches recursively down through nested statement blocks to match target statements regardless of nesting depth.

**Python Pattern:**
```python
def check_sanity(?):
    ?:*
        return False
```

**Matched Python Code:**
```python
def check_sanity(env):
    if not env.is_valid():
        while env.has_retry():
            if env.has_fatal_error():
                return False
    return True
```

---

### 7. Containment Wildcard (`?<...>`)
Matches if the enclosed expression or statement appears anywhere inside the enclosing node.

**Python Pattern:**
```python
def worker(?task):
    ?< ?task.abort() >
```

**Matched Python Code:**
```python
def worker(job):
    if condition:
        try:
            job.abort()
        except Exception:
            pass
```

---

## Directory-Based Pattern Composition

You can compose multiple pattern files into logical conjunctions and disjunctions by structuring them in directory hierarchies:

```text
security_audit/
├── and/
│   ├── sanitize_input.pyt
│   └── or/
│       ├── execute_query.pyt
│       └── raw_sql_call.pyt
└── not/
    └── admin_override.pyt
```

- **`and/`**: Every pattern in this folder must match against the target file.
- **`or/`**: At least one pattern in this folder must match.
- **`not/`**: None of the patterns in this folder should match.
