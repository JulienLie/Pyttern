"""Graphviz-based visualizer for Pushdown Automaton (PDA) state machines (Rust JSON backed)."""
from __future__ import annotations

import json
from typing import Any

import graphviz

COLOR_MAP = {
    "red": (255, 0, 0),
    "blue": (0, 0, 255),
    "green": (0, 128, 0),
    "yellow": (255, 255, 0),
    "orange": (255, 165, 0),
    "purple": (128, 0, 128),
    "pink": (255, 192, 203),
    "cyan": (0, 255, 255),
    "teal": (0, 128, 128),
    "magenta": (255, 0, 255),
    "grey": (128, 128, 128),
    "gray": (128, 128, 128),
    "black": (0, 0, 0),
    "white": (255, 255, 255),
    "lightblue": (173, 216, 230),
    "lightgreen": (144, 238, 144),
    "gold": (255, 215, 0),
    "darkblue": (0, 0, 139),
    "darkred": (139, 0, 0),
    "darkgreen": (0, 100, 0),
}

_NAV_ABBR = {
    "PARENT": "P",
    "RIGHT_SIBLING": "RS",
    "LEFT_CHILD": "LC",
    "P": "P",
    "RS": "RS",
    "LC": "LC",
}


def _coerce_pda_dict(obj: Any) -> dict[str, Any]:
    if isinstance(obj, str):
        return dict(json.loads(obj))
    if isinstance(obj, dict):
        return obj
    raise TypeError(f"Expected PDA JSON dict or string, got {type(obj).__name__}")


def _is_single_pda(d: dict[str, Any]) -> bool:
    return "states" in d and "transitions" in d


def _final_state(pda: dict[str, Any]) -> int:
    val = pda.get("final_states", pda.get("final_state", 0))
    return int(val)


def _transitions_for(pda: dict[str, Any], state: int) -> list[dict[str, Any]]:
    tr_map = pda.get("transitions", {})
    if str(state) in tr_map:
        return list(tr_map[str(state)])
    if state in tr_map:
        return list(tr_map[state])
    return []


def get_node_style(color_name: str | None) -> dict[str, str]:
    """Calculate Graphviz fill and contrasting font color styles for a given color."""
    if not color_name:
        return {}

    color_name = color_name.lower()
    rgb: tuple[int, int, int]
    if color_name.startswith("#"):
        try:
            h = color_name.lstrip("#")
            if len(h) == 3:
                h = "".join(c * 2 for c in h)
            parsed = tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
            rgb = (parsed[0], parsed[1], parsed[2])
        except Exception:
            rgb = (200, 200, 200)
    else:
        rgb = COLOR_MAP.get(color_name, (200, 200, 200))

    luminance = 0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2]
    font_color = "white" if luminance < 140 else "black"
    fill_hex = "#%02x%02x%02x" % rgb

    return {"style": "filled", "fillcolor": fill_hex, "fontcolor": font_color}


def format_stack(s: Any) -> str:
    """Format a stack symbol or sequence of symbols into readable string notation."""
    if not s:
        return "ε"
    if isinstance(s, list):
        if not s:
            return "ε"
        return "".join(str(val) for val in s)
    return str(s)


def format_transition_label(t: dict[str, Any]) -> str:
    """Format a Swagger/Rust PDA transition dictionary into edge label text."""
    a = t.get("A") or {}
    cond_type = a.get("type", "")
    if cond_type == "NodeTransition":
        cond = str(a.get("name", "")).replace("Context", "")
        expected = a.get("expected_text")
        if expected:
            cond = f"{cond}({expected})" if cond else str(expected)
    elif cond_type == "NamedTransition":
        cond = f"<{a.get('name', '')}>"
    elif cond_type == "CallTransition":
        args = ",".join(str(x) for x in a.get("args", []))
        cond = f"{a.get('subpattern_name', '')}({args})"
    else:
        cond = ""

    alpha = format_stack(t.get("alpha", ""))
    beta = format_stack(t.get("beta", ""))
    nav = ", ".join(_NAV_ABBR.get(str(n), str(n)) for n in t.get("t", []))

    stack_op = f"{alpha} -> {beta}"
    label = f"{cond}, {stack_op}" if cond else stack_op
    return f"{label}\n{nav}"


def parse_intervals(intervals_input: Any) -> list[tuple[int, int]] | None:
    """Parse comma-separated interval strings into list of (start, end) tuples."""
    if not intervals_input:
        return None

    if isinstance(intervals_input, str):
        if intervals_input.lower() == "all":
            return None
        parts: list[Any] = intervals_input.split(",")
    else:
        parts = list(intervals_input)

    intervals: list[tuple[int, int]] = []
    for part in parts:
        part_str = str(part).strip()
        if "-" in part_str:
            try:
                start, end = map(int, part_str.split("-"))
                intervals.append((start, end))
            except ValueError:
                continue
        else:
            try:
                val = int(part_str)
                intervals.append((val, val))
            except ValueError:
                continue
    return intervals


def is_in_intervals(val: int, intervals: list[tuple[int, int]] | None) -> bool:
    """Check whether an integer value falls within any inclusive interval."""
    if intervals is None:
        return True
    for start, end in intervals:
        if start <= val <= end:
            return True
    return False


def find_next_visible(
    pda: dict[str, Any],
    start_state: int,
    intervals: list[tuple[int, int]] | None,
    visited: set[int] | None = None,
) -> set[int]:
    """Find visible states reachable from an omitted state through skipped transitions."""
    if visited is None:
        visited = set()
    if start_state in visited:
        return set()
    visited.add(start_state)

    results: set[int] = set()
    for t in _transitions_for(pda, start_state):
        qp = int(t["q_prime"])
        if is_in_intervals(qp, intervals):
            results.add(qp)
        else:
            results.update(find_next_visible(pda, qp, intervals, visited))
    return results


def visualize_pda(
    pda: dict[str, Any] | str,
    output_path: str,
    title: str = "PDA",
    wrap_at: int | None = None,
    node_intervals: list[Any] | str | None = None,
    highlights: dict[str, Any] | None = None,
    font_size: int = 14,
) -> None:
    """Render a Swagger/Rust PDA dictionary (or dict of named PDAs) to PDF using Graphviz."""
    root = _coerce_pda_dict(pda)
    raw_pdas: dict[str, Any] = {"__main__": root} if _is_single_pda(root) else root

    def flatten_pda_dict(d: Any, current_prefix: str = "") -> dict[str, dict[str, Any]]:
        flat: dict[str, dict[str, Any]] = {}
        if isinstance(d, dict) and _is_single_pda(d):
            flat[current_prefix or "__main__"] = d
        elif isinstance(d, dict):
            for k, val in d.items():
                name = current_prefix if k == "__main__" else k
                if not name:
                    name = "__main__"
                if isinstance(val, dict) and _is_single_pda(val):
                    flat[name] = val
                elif isinstance(val, dict):
                    flat.update(flatten_pda_dict(val, current_prefix=name))
        return flat

    pdas = flatten_pda_dict(raw_pdas)

    intervals = parse_intervals(node_intervals)
    if node_intervals == "all":
        intervals = None
    elif intervals is None and node_intervals is not None:
        intervals = []

    parsed_highlights: list[dict[str, Any]] = []
    if highlights:
        for range_str, cfg in highlights.items():
            parsed_highlights.append({
                "intervals": parse_intervals(range_str),
                "color": cfg.get("color", "red"),
                "highlight_self": cfg.get("self", False),
            })

    dot = graphviz.Digraph(comment=title)
    dot.attr(pad="0.5")
    dot.edge_attr.update(fontsize=str(font_size))

    spacing = str(0.4 + (font_size / 40.0))
    dot.attr(nodesep=spacing)
    dot.attr(ranksep=spacing)
    dot.attr(rankdir="TB" if wrap_at else "LR")
    dot.attr(overlap="false")
    dot.attr(splines="true")

    last_pda_initial = None
    for pda_name, current_pda in pdas.items():
        states = sorted(int(s) for s in current_pda.get("states", []))
        if pda_name == "__main__":
            main_intervals = list(intervals) if intervals is not None else None
            for h in parsed_highlights:
                if h["intervals"] and main_intervals is not None:
                    main_intervals.extend(h["intervals"])

            if main_intervals is not None:
                first = int(current_pda.get("initial_state", 0))
                last = _final_state(current_pda)
                if not is_in_intervals(first, main_intervals):
                    main_intervals.append((first, first))
                if not is_in_intervals(last, main_intervals):
                    main_intervals.append((last, last))

            visible_states = [s for s in states if is_in_intervals(s, main_intervals)]
        else:
            main_intervals = None
            visible_states = states

        pda_name_clean = pda_name.replace(":", "_")
        if pda_name == "__main__":
            _render_single_pda_to_graph(
                dot, current_pda, pda_name_clean, visible_states, main_intervals, wrap_at, parsed_highlights
            )
        else:
            with dot.subgraph(name=f"cluster_{pda_name_clean}") as sub:
                sub.attr(label=pda_name, color="grey", style="dashed")
                _render_single_pda_to_graph(
                    sub, current_pda, pda_name_clean, visible_states, main_intervals, None, parsed_highlights
                )

        if states:
            current_initial = "0" if pda_name_clean == "__main__" else f"{pda_name_clean}_0"
            if last_pda_initial is not None:
                dot.edge(last_pda_initial, current_initial, style="invis")
            last_pda_initial = current_initial

    dot.render(output_path, format="pdf", cleanup=True)


def _render_single_pda_to_graph(
    graph: Any,
    pda: dict[str, Any],
    pda_name: str,
    visible_states: list[int],
    intervals: list[tuple[int, int]] | None,
    wrap_at: int | None,
    parsed_highlights: list[dict[str, Any]],
) -> None:
    """Render states and transitions of a single PDA onto a Graphviz graph or cluster."""
    node_to_row: dict[int, int] = {}
    if wrap_at:
        first_nodes_of_rows = []
        for row_idx, i in enumerate(range(0, len(visible_states), wrap_at)):
            with graph.subgraph() as s:
                s.attr(rank="same")
                chunk = visible_states[i:i + wrap_at]
                if chunk:
                    first_nodes_of_rows.append(chunk[0])
                for state in chunk:
                    node_to_row[state] = row_idx
                    add_node_to_graph(s, state, pda, parsed_highlights, pda_name=pda_name)

        for j in range(len(first_nodes_of_rows) - 1):
            n1 = str(first_nodes_of_rows[j]) if pda_name == "__main__" else f"{pda_name}_{first_nodes_of_rows[j]}"
            n2 = str(first_nodes_of_rows[j + 1]) if pda_name == "__main__" else f"{pda_name}_{first_nodes_of_rows[j + 1]}"
            graph.edge(n1, n2, style="invis")
    else:
        for state in visible_states:
            add_node_to_graph(graph, state, pda, parsed_highlights, pda_name=pda_name)

    processed_skips: set[tuple[int, int]] = set()
    for state in visible_states:
        for t in _transitions_for(pda, state):
            tq = int(t["q"])
            tqp = int(t["q_prime"])
            if is_in_intervals(tqp, intervals):
                label = format_transition_label(t)
                attr: dict[str, str] = {}

                if wrap_at:
                    row_q = node_to_row.get(tq)
                    row_qp = node_to_row.get(tqp)
                    if row_q is not None and row_qp is not None and row_q != row_qp:
                        attr["constraint"] = "false"

                h_color = None
                is_self = tq == tqp
                for h in parsed_highlights:
                    if is_in_intervals(tq, h["intervals"]) and is_in_intervals(tqp, h["intervals"]):
                        if not is_self or h["highlight_self"]:
                            h_color = h["color"]
                            break

                if h_color:
                    attr["color"] = h_color
                    attr["penwidth"] = "2.0"
                    attr["fontcolor"] = h_color

                node_q = str(tq) if pda_name == "__main__" else f"{pda_name}_{tq}"
                node_qp = str(tqp) if pda_name == "__main__" else f"{pda_name}_{tqp}"
                graph.edge(node_q, node_qp, label=label, **attr)
            else:
                for v in find_next_visible(pda, tqp, intervals):
                    if (state, v) not in processed_skips:
                        skip_attr: dict[str, str] = {"style": "dashed", "color": "grey", "label": "..."}
                        if wrap_at:
                            row_q = node_to_row.get(state)
                            row_v = node_to_row.get(v)
                            if row_q is not None and row_v is not None and row_q != row_v:
                                skip_attr["constraint"] = "false"

                        node_state = str(state) if pda_name == "__main__" else f"{pda_name}_{state}"
                        node_v = str(v) if pda_name == "__main__" else f"{pda_name}_{v}"
                        graph.edge(node_state, node_v, **skip_attr)
                        processed_skips.add((state, v))


def add_node_to_graph(
    graph: Any,
    state: int,
    pda: dict[str, Any],
    highlights_config: list[dict[str, Any]] | None = None,
    node_font_size: int = 12,
    pda_name: str = "__main__",
) -> None:
    """Format and add a single PDA state node to the Graphviz graph."""
    width = str(0.3 + (node_font_size / 40.0) * 1.0)
    attr = {"shape": "circle", "fixedsize": "true", "width": width, "fontsize": str(node_font_size)}

    highlight_color = None
    if highlights_config:
        for h in highlights_config:
            if is_in_intervals(state, h["intervals"]):
                highlight_color = h["color"]
                break

    if state == int(pda.get("initial_state", 0)):
        attr.update({"style": "filled", "fillcolor": "lightblue", "fontcolor": "black"})
    elif state == _final_state(pda):
        attr.update({"shape": "doublecircle", "style": "filled", "fillcolor": "orange", "fontcolor": "black"})
    elif highlight_color:
        attr.update(get_node_style(highlight_color))
    else:
        attr.update({"style": "filled", "fillcolor": "lightblue", "fontcolor": "black"})

    node_id = str(state) if pda_name == "__main__" else f"{pda_name}_{state}"
    graph.node(node_id, str(state), **attr)
