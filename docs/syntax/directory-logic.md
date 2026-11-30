# Directory-Based Logic

For large-scale architectural queries or multi-criteria refactorings, Pyttern allows you to combine multiple pattern files into composite boolean trees using filesystem directory conventions.

---

## Directory Hierarchy Semantics

When compiling a directory with `PatternCompiler` or pointing `pyttern` to a directory path, Pyttern interprets folder names as logical boolean gates:

| Directory Name | Logical Gate | Matching Rule |
|----------------|--------------|---------------|
| `and/` | Conjunction | Every pattern (or subfolder) in this directory must match. |
| `or/` | Disjunction | At least one pattern (or subfolder) in this directory must match. |
| `not/` | Negation | No pattern in this directory may match (negative lookahead assertion). |

---

## Architecture Example

Suppose we want to detect **insecure database query execution**:
1. It must open a connection or acquire a cursor.
2. It must execute a raw SQL query or format an unescaped string.
3. It must NOT invoke an explicit input sanitizer.

```text
insecure_query_rule/
├── and/
│   ├── acquire_connection.pyt
│   └── or/
│       ├── raw_format_query.pyt
│       └── direct_exec.pyt
└── not/
    └── sanitize_call.pyt
```

---

## Executing Directory Patterns

### Via CLI
Simply pass the root directory path as the pattern argument:

```bash
pyttern insecure_query_rule/ src/ --lang python
```

### Via Python API
```python
from pyttern.pattern import PatternCompiler
from pyttern import PytternMatcher

compiler = PatternCompiler(language="python")
composite_pattern = compiler.compile_directory("insecure_query_rule/")

matcher = PytternMatcher()
result = matcher.match_compiled(composite_pattern, "src/database.py")
if result:
    print("Insecure query detected!")
```
