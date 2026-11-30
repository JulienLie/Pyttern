# Quickstart Guide

This guide walks you through writing your first Pyttern pattern and matching it against source code in under five minutes.

---

## 1. Create a Target Code File

Create a Python file named `calculator.py`:

```python
# calculator.py
def process_data(data):
    total = 0
    for item in data:
        if item > 0:
            total += item
    return total
```

---

## 2. Write a Pyttern Pattern

Create a pattern file named `find_loop_assign.pyt`:

```python
# find_loop_assign.pyt
for ? in ?:
    ?:*
        ?acc += ?val
```

### What this pattern expresses:
- `for ? in ?:`: Matches any `for` loop iterating over any target.
- `?:*`: Deep body wildcard; looks recursively inside nested blocks (including the `if` statement).
- `?acc += ?val`: Matches any in-place addition, binding the accumulator variable to `?acc` and the operand to `?val`.

---

## 3. Run the Match

### Using the CLI
Execute `pyttern` from your terminal:

```bash
pyttern find_loop_assign.pyt calculator.py --lang python --details
```

Output:
```text
Match found!
Bindings:
  ?acc: total
  ?val: item
```

### Using the Python API
Execute the same query inside Python:

```python
from pyttern import PytternMatcher

matcher = PytternMatcher(match_details=True)
matched, result = matcher.match("find_loop_assign.pyt", "calculator.py", lang="python")

if matched:
    print("Match successful!")
    for binding in result.bindings:
        print("Recorded bindings:", binding)
```

---

## 4. Next Steps

- Explore the [Wildcards Reference](../syntax/wildcards.md) for sequence wildcards (`?*`), ranges (`?{n,m}`), and containment (`?<...>`).
- Learn about [Subpatterns](../syntax/subpatterns.md) to define modular macros and handle alternative syntaxes.
- Check out [Visual Debugging](../tools/visualization.md) to inspect automaton state machines.
