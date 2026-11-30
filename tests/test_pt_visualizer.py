import json
from unittest.mock import MagicMock, patch

from pyttern._rust import parse_tree_json
from pyttern.visualizer.pt_visualizer import (
    flatten_tree_dict,
    get_node_style,
    is_in_intervals,
    parse_intervals,
    visualize_parse_tree,
)


def test_get_node_style():
    style = get_node_style("red")
    assert style["fillcolor"] == "#ff0000"
    assert style["fontcolor"] == "white"

    style = get_node_style("#FFFFFF")
    assert style["fillcolor"] == "#ffffff"
    assert style["fontcolor"] == "black"

    style = get_node_style("invalid")
    assert style["fillcolor"] == "#c8c8c8"


def test_parse_intervals():
    assert parse_intervals(None) is None
    assert parse_intervals("all") is None
    assert parse_intervals("1,2-5, 10") == [(1, 1), (2, 5), (10, 10)]
    assert parse_intervals([1, "2-5"]) == [(1, 1), (2, 5)]


def test_is_in_intervals():
    intervals = [(1, 1), (5, 10)]
    assert is_in_intervals(1, intervals) is True
    assert is_in_intervals(2, intervals) is False
    assert is_in_intervals(5, intervals) is True
    assert is_in_intervals(11, intervals) is False
    assert is_in_intervals(5, None) is True


def test_flatten_tree_dict():
    t1 = {"name": "a", "children": []}
    t2 = {"name": "b", "children": []}
    t3 = {"name": "c", "children": []}

    flat = flatten_tree_dict({"__main__": t1, "sub": {"__main__": t2, "nested": t3}})
    assert flat["__main__"] == t1
    assert flat["sub"] == t2
    assert flat["nested"] == t3


@patch("graphviz.Digraph")
def test_visualize_parse_tree_font_size(mock_digraph_class):
    mock_dot = MagicMock()
    mock_digraph_class.return_value = mock_dot

    tree = json.loads(parse_tree_json("x = 1", lang="python"))
    visualize_parse_tree(tree, "dummy_path", font_size=20, node_intervals="all")
    mock_dot.attr.assert_any_call(fontsize="20")


@patch("graphviz.Digraph")
def test_visualize_parse_tree_highlights(mock_digraph_class):
    mock_dot = MagicMock()
    mock_digraph_class.return_value = mock_dot

    tree = json.loads(parse_tree_json("x = 1", lang="python"))
    visualize_parse_tree(tree, "dummy_path", highlights={"0": {"color": "green"}}, node_intervals="all")

    found_green = any(
        args[1].startswith("0\n") and kwargs.get("fillcolor") == "#008000"
        for args, kwargs in mock_dot.node.call_args_list
    )
    assert found_green


@patch("graphviz.Digraph")
def test_visualize_parse_tree_node_intervals(mock_digraph_class):
    mock_dot = MagicMock()
    mock_digraph_class.return_value = mock_dot

    tree = json.loads(parse_tree_json("x = 1\ny = 2\nz = 3", lang="python"))
    visualize_parse_tree(tree, "dummy_path", node_intervals="0-2")

    skip_found = any(
        len(args) > 1 and args[1] == "..."
        for args, _ in mock_dot.node.call_args_list
    )
    assert skip_found


@patch("graphviz.Digraph")
def test_visualize_parse_tree_with_subpatterns_dict(mock_digraph_class):
    mock_dot = MagicMock()
    mock_digraph_class.return_value = mock_dot
    mock_subgraph = MagicMock()
    mock_dot.subgraph.return_value.__enter__.return_value = mock_subgraph

    tree1 = json.loads(parse_tree_json("x = 1", lang="python"))
    tree2 = json.loads(parse_tree_json("y = 2", lang="python"))
    tree_dict = {"__main__": tree1, "SubPattern::trans": tree2}

    visualize_parse_tree(tree_dict, "dummy_path", node_intervals="all")
    mock_dot.subgraph.assert_any_call(name="cluster_SubPattern__trans")
    mock_subgraph.attr.assert_any_call(label="SubPattern::trans", color="grey", style="dashed")
    mock_dot.edge.assert_any_call(
        str(tree1["id"]), f"SubPattern__trans_{tree2['id']}", style="invis"
    )
