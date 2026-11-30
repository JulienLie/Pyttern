# MatchResult API

`MatchResult` is an immutable data structure produced when matching a pattern against code. It provides boolean match status, access to extracted variable bindings, and hierarchical child results for composite patterns.

---

## Overview

```python
from pyttern.pattern import MatchResult
```

### Inspecting Match Results
```python
if result.matched:
    print(f"Total matches: {result.count()}")
    for binding in result.bindings:
        # Access bound variable names and values
        print("Variables:", binding)
```

---

## Reference

::: pyttern.pattern.result.MatchResult
    options:
      members:
        - matched
        - name
        - matches
        - children
        - bindings
        - binding
        - count
        - leaf_results
