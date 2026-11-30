# Command Line Interface (CLI) Reference

Pyttern includes several command-line tools for searching codebases, running batch matches, and starting diagnostic utilities.

---

## 1. `pyttern`

The primary command-line tool for matching patterns against source files or directories.

### Syntax
```bash
pyttern [OPTIONS] <pattern> <code>
```

### Options

| Flag | Argument | Description |
|------|----------|-------------|
| `--lang` | `python` \| `java` | Language grammar to use for single file matching. |
| `--details` | Flag | Displays full match results, including bound variables and AST nodes. |
| `--stop-first` | Flag | Short-circuits simulation immediately upon finding the first valid match. |
| `-s`, `--sub` | Filepath | Loads subpattern definitions (`.myt`). Can be repeated multiple times. |
| `-v`, `--verbose` | Repeatable | Verbosity level: `-v` for `DEBUG`, `-vv` for `TRACE` execution logs. |
| `--web` | Flag | Launches the interactive web debugger directly. |

---

### CLI Examples

#### Single File Match
```bash
pyttern pattern.pyt target.py --lang python
```

#### Detailed Match with Variable Inspection
```bash
pyttern pattern.pyt target.py --lang python --details -v
```

#### Multi-file & Glob Matching
When glob patterns containing `*` are provided, Pyttern matches all candidate patterns across candidate files:
```bash
pyttern "rules/*.pyt" "src/**/*.py"
```

#### Loading Subpattern Catalogs
```bash
pyttern rule.pyt src/app.py --lang python -s catalog/helpers.myt -s catalog/loops.myt
```

---

## 2. `pytternweb`

Launches the local browser-based interactive debugger for inspecting automaton transitions:

```bash
pytternweb
```
*Server binds to `http://0.0.0.0:5000` by default.*

---

## 3. `pytterngraph`

Generates publication-quality PDF diagrams of Pushdown Automata or Concrete Parse Trees:

```bash
# Pushdown Automaton (TPA)
pytterngraph pattern.pyt output_pda --type tpa --font-size 16

# Parse Tree (PT)
pytterngraph source.py output_pt --type pt --wrap-at 10
```

See [Interactive & Graph Debugging](visualization.md) for full configuration and styling options.

---

## 4. `pytterncompile`

Compiles a pattern file or directory into serialized JSON format:

```bash
pytterncompile pattern.pyt --output compiled_pattern.json
```
Precompiling patterns avoids reparsing and recompilation overhead when running high-volume scans across large repositories.
