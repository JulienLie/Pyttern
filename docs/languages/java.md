# Java Language Support

In addition to Python, Pyttern provides native support for matching structural patterns against **Java** source code using an ANTLR4 Java grammar.

---

## Capabilities & Grammar Coverage

Pyttern can parse and query Java structures including:
- Class, interface, and enum declarations.
- Method declarations, parameter lists, return types, and modifiers (`public`, `static`, etc.).
- Control flow structures (`if-else`, `for`, `while`, `do-while`, `switch-case`, `try-catch-finally`).
- Field assignments and method invocations.
- Variable bindings across Java expressions and statements.

---

## Pattern Syntax for Java

When writing patterns for Java, use standard Java syntax enriched with Pyttern wildcards (`?`, `?name`, `?*`, etc.):

### 1. Matching Methods by Return Type and Visibility
Match any `public` method returning an integer:

```java
public class ? {
    public int ?() {
        return ?;
    }
}
```

### 2. Matching Factory Method Calls
Enforce that an object created with a factory method has an initialization call:

```java
public class ? {
    public void ?method(?*) {
        ?obj = ?factory.createInstance();
        ?obj.init();
    }
}
```

### 3. Deep Body Containment in Java
Find any method containing a `throw` statement within any nested block:

```java
public void ?(?*) {
    ?:*
        throw new ?(?*);
}
```

---

## Using Java in Pyttern

### CLI
Specify the target language with the `--lang java` flag:

```bash
pyttern pattern.pyt src/Main.java --lang java --details
```

### Python API
Set `lang="java"` when calling `match_files` or initializing `PatternCompiler`:

```python
from pyttern import PytternMatcher, match_files
from pyttern.pattern import PatternCompiler
from pyttern.language_processors import Languages

# 1. Direct file matching
is_match = match_files("pattern.pyt", "Main.java", lang="java")

# 2. Compiler configuration
compiler = PatternCompiler(language=Languages.JAVA)
compiled_pattern = compiler.compile_file("pattern.pyt")

matcher = PytternMatcher()
result = matcher.match_compiled(compiled_pattern, "Main.java")
```
