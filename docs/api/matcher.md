# PytternMatcher API

`PytternMatcher` is the primary coordination engine in Pyttern. It manages the execution of Pushdown Automata simulations against target concrete syntax trees.

---

## Overview

```python
from pyttern import PytternMatcher, match_files
```

### Modes of Operation
- **Boolean Mode (`match_details=False`)**: Returns a fast boolean indicating whether the target code matched the pattern, short-circuiting on the first valid match.
- **Detailed Mode (`match_details=True`)**: Returns a tuple of `(bool, MatchResult)` containing full variable bindings, matched AST nodes, and hierarchical results for composite patterns.

---

## Reference

::: pyttern.main.PytternMatcher
    options:
      members:
        - __init__
        - match
        - match_compiled
        - match_wildcards

---

## Convenience Function: `match_files`

::: pyttern.main.match_files
