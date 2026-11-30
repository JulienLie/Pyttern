"""Graphviz-based visualizer for Rust/Tree-sitter Parse Trees (JSON backed)."""
from __future__ import annotations

import json
from typing import Any

import graphviz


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


def flatten_tree_dict(d: Any, current_prefix: str = "") -> dict[str, Any]:
    """Flatten nested dictionary of parse trees into a single-level mapping."""
    flat: dict[str, Any] = {}
    if not isinstance(d, dict) or ("name" in d and "children" in d):
        flat[current_prefix or "__main__"] = d
    else:
        for k, val in d.items():
            name = current_prefix if k == "__main__" else k
            if not name:
                name = "__main__"
            if not isinstance(val, dict) or ("name" in val and "children" in val):
                flat[name] = val
            else:
                flat.update(flatten_tree_dict(val, current_prefix=name))
    return flat


def _coerce_tree(tree: dict[str, Any] | str) -> dict[str, Any]:
    if isinstance(tree, str):
        return dict(json.loads(tree))
    if isinstance(tree, dict):
        return tree
    raise TypeError(f"Expected ParseTree JSON dict or string, got {type(tree).__name__}")


def visualize_parse_tree(
    tree: dict[str, Any] | str,
    output_path: str,
    title: str = "Parse Tree",
    font_size: int = 14,
    node_intervals: list[Any] | str | None = None,
    highlights: dict[str, Any] | None = None,
    wrap_at: int | None = None,
    catalog: Any = None,
) -> None:
    """Render a ParseTree JSON dictionary (or dict of named trees) to PDF using Graphviz."""
    del wrap_at, catalog
    root = _coerce_tree(tree)
    trees = flatten_tree_dict({"__main__": root} if ("name" in root and "children" in root) else root)

    intervals = parse_intervals(node_intervals)
    if node_intervals == "all":
        intervals = None
    elif intervals is None and node_intervals is not None:
        intervals = []

    parsed_highlights: list[dict[str, Any]] = []
    if highlights:
        for range_str, cfg in highlights.items():
            color = cfg.get("color", "red") if isinstance(cfg, dict) else cfg
            parsed_highlights.append({
                "intervals": parse_intervals(range_str),
                "color": color,
            })

    dot = graphviz.Digraph(comment=title)
    dot.attr(fontsize=str(font_size))
    spacing = str(0.4 + (font_size / 40.0))
    dot.attr(nodesep=spacing, ranksep=spacing, pad="0.5")

    sorted_tree_names = ["__main__"] if "__main__" in trees else []
    sorted_tree_names.extend(name for name in trees if name != "__main__")

    last_tree_root = None
    for tree_name in sorted_tree_names:
        current_tree = trees[tree_name]
        tree_name_clean = tree_name.replace(":", "_")

        if tree_name == "__main__":
            main_intervals = list(intervals) if intervals is not None else None
            for h in parsed_highlights:
                if h["intervals"] and main_intervals is not None:
                    main_intervals.extend(h["intervals"])
            root_id = _render_single_tree_to_graph(
                dot, current_tree, tree_name_clean, main_intervals, parsed_highlights, font_size
            )
        else:
            with dot.subgraph(name=f"cluster_{tree_name_clean}") as sub:
                sub.attr(label=tree_name, color="grey", style="dashed")
                root_id = _render_single_tree_to_graph(
                    sub, current_tree, tree_name_clean, None, parsed_highlights, font_size
                )

        if root_id is not None:
            if last_tree_root is not None:
                dot.edge(last_tree_root, root_id, style="invis")
            last_tree_root = root_id

    dot.render(output_path, format="pdf", cleanup=True)


def _render_single_tree_to_graph(
    graph: Any,
    tree: dict[str, Any],
    tree_name: str,
    intervals: list[tuple[int, int]] | None,
    parsed_highlights: list[dict[str, Any]],
    font_size: int,
) -> str | None:
    """Render a single ParseTree JSON dict onto a Graphviz graph using two-pass DFS traversal."""
    dfs_by_key: dict[int, int] = {}
    dfs_order: list[dict[str, Any]] = []

    def first_pass(node: dict[str, Any]) -> None:
        dfs_id = len(dfs_order)
        dfs_order.append(node)
        dfs_by_key[id(node)] = dfs_id
        for child in node.get("children", []):
            first_pass(child)

    first_pass(tree)
    if not dfs_order:
        return None

    current_intervals = list(intervals) if intervals is not None else None
    if current_intervals is not None:
        if not is_in_intervals(0, current_intervals):
            current_intervals.append((0, 0))
        last_id = len(dfs_order) - 1
        if not is_in_intervals(last_id, current_intervals):
            current_intervals.append((last_id, last_id))

    def get_visible_descendants(node: dict[str, Any]) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        for child in node.get("children", []):
            child_id = dfs_by_key[id(child)]
            if is_in_intervals(child_id, current_intervals):
                results.append(child)
            else:
                results.extend(get_visible_descendants(child))
        return results

    def second_pass(node: dict[str, Any]) -> str | None:
        node_dfs_id = dfs_by_key[id(node)]
        if not is_in_intervals(node_dfs_id, current_intervals):
            return None

        raw_id = node.get("id", node_dfs_id)
        unique_id = str(raw_id) if tree_name == "__main__" else f"{tree_name}_{raw_id}"

        h_color = None
        for h in parsed_highlights:
            if is_in_intervals(node_dfs_id, h["intervals"]):
                h_color = h["color"]
                break

        attr = {
            "fontsize": str(font_size),
            "style": "filled",
            "fillcolor": "lightblue",
            "fontcolor": "black",
            "penwidth": "0",
            "shape": "box",
        }

        children = node.get("children", [])
        name = str(node.get("name", ""))
        if not children and "symbol" in node:
            sym = str(node["symbol"])
            content = sym if name in (sym, "<EOF>", "BlockEnd") else f"{name}: {sym}"
            attr["shape"] = "ellipse"
        elif name == "ERROR":
            content = f"Error: {node.get('symbol', '')}"
            attr["shape"] = "ellipse"
            attr["fillcolor"] = "red"
        else:
            content = f"<{name}>"

        if h_color:
            attr.update(get_node_style(h_color))

        graph.node(unique_id, f"{node_dfs_id}\n{content}", **attr)

        skipped_any = False
        for child in children:
            cid = dfs_by_key[id(child)]
            if is_in_intervals(cid, current_intervals):
                child_unique_id = second_pass(child)
                if child_unique_id:
                    graph.edge(unique_id, child_unique_id)
            else:
                visible_below = get_visible_descendants(child)
                if not visible_below:
                    skipped_any = True
                else:
                    for vd in visible_below:
                        vd_unique_id = second_pass(vd)
                        if vd_unique_id:
                            graph.edge(unique_id, vd_unique_id, style="dashed", color="grey")

        if skipped_any:
            skip_id = f"skip_{unique_id}"
            graph.node(skip_id, "...", shape="plain", fontsize=str(font_size))
            graph.edge(unique_id, skip_id, style="dotted", arrowhead="none")

        return unique_id

    return second_pass(tree)
