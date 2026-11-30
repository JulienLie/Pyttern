# SubPatternCatalog API

`SubPatternCatalog` serves as the registry, storage, and context-caching engine for reusable subpatterns.

---

## Overview

```python
from pyttern.subpattern import SubPatternCatalog

catalog = SubPatternCatalog()
catalog.load_file("subpatterns.myt")
```

---

## Reference

::: pyttern.subpattern.catalog.SubPatternCatalog
    options:
      members:
        - __init__
        - load_file
        - load_directory
        - get
        - from_file
        - from_dir
