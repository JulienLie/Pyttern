# Visualization & Debugging Guide

Pyttern includes visualization tools designed to help understand, inspect, and debug structural patterns and Pushdown Automata (PDAs).

---

## 1. Interactive Web Debugger: `pytternweb`

The web visualizer provides an interactive simulation canvas where you can step through pattern execution on source code ASTs, observe stack operations, inspect variable bindings, and test subpatterns in real-time.

### Starting the Server
```bash
pytternweb
```
By default, the server runs at `http://localhost:5000`.

### Key Features
- **Simulation Stepper**: Move forward and backward through PDA transitions.
- **AST Node Inspection**: Click on states or transitions to highlight corresponding source code positions.
- **Variable Binding Table**: Watch named wildcards (`?name`) bind to AST subtrees dynamically.
- **Transformation Tracking**: See which branch (`$# branch_label`) of an OR subpattern is selected.

---

## 2. Static Graph Generation: `pytterngraph`

The `pytterngraph` CLI compiles patterns or source files into Graphviz graphs rendered as PDF or image files.

### Syntax
```bash
pytterngraph <input_file> <output_name> [options]
```

### Graph Types
- `--type tpa`: Generates a **Pushdown Automaton (PDA)** graph depicting states and transition alphabets.
- `--type pt`: Generates a **Parse Tree (PT)** graph representing the target source code AST.

### CLI Flags

| Flag | Type | Default | Description |
|------|------|---------|-------------|
| `--type` | `tpa` \| `pt` | `tpa` | Type of graph to generate. |
| `--lang` | `python` \| `java` | `python` | Target language parser to employ. |
| `--font-size` | integer | `14` | Font size for transition labels and node text. |
| `--wrap-at` | integer | `none` | Wraps long linear graphs into multiple rows after `N` nodes. |
| `--nodes` | string | `all` | Filter node IDs by ranges (e.g. `"0-5,10,15-20"`). |
| `--config` | filepath | `none` | Path to a YAML configuration file with styling rules. |

---

## 3. Advanced Graph Styling via YAML

For presentations or complex audits, pass a YAML configuration file to customize colors and highlighting:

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

### Pushdown Automaton Configuration (`tpa_config.yaml`)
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
    self: false   # Exclude self-loop transitions from highlight
  "12-14":
    color: "navy"
```

### Executing with Config
```bash
pytterngraph pattern.pyt output_pda --config tpa_config.yaml
pytterngraph code.py output_pt --config pt_config.yaml
```

---

## 4. Reading PDA Graph Diagrams

- **Blue Node**: Start state of the automaton.
- **Orange / Double Circle Nodes**: Accepting / match states.
- **Edge Labels**: Formatted as `condition / stack_action`, describing what token or AST node must be encountered and what symbol is pushed or popped from the PDA stack.
