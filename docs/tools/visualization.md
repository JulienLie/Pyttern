# Interactive & Graph Debugging

Pyttern provides two specialized debugging interfaces to inspect and understand how patterns match against Concrete Syntax Trees.

---

## 1. Web Visualizer (`pytternweb`)

The web visualizer lets you step through automaton transitions, observe the pushdown stack, inspect environment variables, and see the exact matched AST nodes in real-time.

### Starting the Server
```bash
pytternweb
```
Navigate to `http://localhost:5000` in your browser.

```
+--------------------------------------------------------------------+
|  Pyttern Web Debugger                                              |
|  [ Pattern Editor ]                  [ Target Code Editor ]        |
|  def ?():                            def calculate():              |
|      ?total = 0                          total = 0                 |
|      ?:*                                 for i in range(10):       |
|          ?total += ?                         total += i            |
|                                          return total              |
|                                                                    |
|  [ Step Back ] [ Play / Pause ] [ Step Forward ]                   |
|  State: q3  |  Stack: [BODY, EXPR]  |  Bindings: ?total -> 'total' |
+--------------------------------------------------------------------+
```

### Key Capabilities
- **Step-by-step Execution**: Step forward and backward through simulation states to diagnose why a pattern matched or failed to match.
- **Node Highlighting**: Clicking any automaton state or transition highlights the corresponding AST line in the source code.
- **Environment Bindings**: Named wildcards and their bound AST nodes are displayed live.
- **Subpattern Branch Selection**: When OR subpatterns (`$|`) match, the active branch label is shown.

---

## 2. Graph Generator (`pytterngraph`)

The `pytterngraph` CLI compiles patterns and source code into Graphviz graphs rendered as PDF or vector images.

### Syntax
```bash
pytterngraph <input_file> <output_name> [options]
```

### Options

| Flag | Argument | Default | Purpose |
|------|----------|---------|---------|
| `--type` | `tpa` \| `pt` | `tpa` | `tpa` renders a Pushdown Automaton; `pt` renders a Concrete Parse Tree. |
| `--lang` | `python` \| `java` | `python` | Target language parser. |
| `--font-size` | integer | `14` | Font size for transition labels and node text. |
| `--wrap-at` | integer | none | Wraps long linear graphs into multiple rows after `N` nodes. |
| `--nodes` | string | all | Filters node IDs by range (e.g. `"0-10,15,20-25"`). |
| `--config` | filepath | none | Path to YAML styling configuration. |

---

## 3. Styling Configuration via YAML

Save reusable visualization styles in YAML files for research papers or presentations:

### Parse Tree Configuration (`pt_config.yaml`)
```yaml
type: pt
lang: python
font_size: 14
wrap_at: 10
nodes:
  - "1-20"
  - "50-60"
highlight:
  "3-8":
    color: "teal"
  "55":
    color: "orange"
```

### PDA Configuration (`tpa_config.yaml`)
```yaml
type: tpa
lang: python
font_size: 18
wrap_at: 8
nodes:
  - "0-15"
highlight:
  "5-10":
    color: "crimson"
    self: false
  "12-14":
    color: "navy"
```

### Generating Graphs with Config
```bash
pytterngraph code.py output_pt --config pt_config.yaml
pytterngraph pattern.pyt output_pda --config tpa_config.yaml
```

---

## 4. Visual Conventions

### Pushdown Automata (PDA / TPA)
- **Blue Circle**: Start state of the automaton.
- **Orange / Double Circle**: Accepting / final match state.
- **Transition Edges**: Labeled with `trigger / stack_op`.
  - `trigger`: AST node type or wildcard condition required to traverse the edge.
  - `stack_op`: Symbols pushed to or popped from the PDA stack.

### Parse Tree (PT)
- **Rectangles / Ellipses**: Concrete Syntax Tree grammar contexts.
- **Leaf Nodes**: Terminal tokens (identifiers, literals, operators).
