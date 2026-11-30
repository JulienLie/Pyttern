# PatternCompiler & CompiledPattern API

The `PatternCompiler` translates high-level structural pattern descriptions (files, code strings, directory trees, or JSON descriptors) into immutable `CompiledPattern` instances.

---

## Overview

```python
from pyttern.pattern import PatternCompiler, CompiledPattern
from pyttern.language_processors import Languages

compiler = PatternCompiler(language=Languages.PYTHON)
compiled_pattern = compiler.compile_file("pattern.pyt")
```

---

## Reference: PatternCompiler

::: pyttern.pattern.compiler.PatternCompiler
    options:
      members:
        - __init__
        - compile_code
        - compile_file
        - compile_directory

---

## Reference: CompiledPattern

::: pyttern.pattern.compiled.CompiledPattern
    options:
      members:
        - name
        - is_composite
