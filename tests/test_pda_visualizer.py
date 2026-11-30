import json
from unittest.mock import MagicMock, patch

from pyttern._rust import compile_pda_json
from pyttern.visualizer.pda_visualizer import (
    add_node_to_graph,
    format_stack,
    format_transition_label,
    get_node_style,
    is_in_intervals,
    parse_intervals,
    visualize_pda,
)


def _sample_pda(num_states: int = 2, final_state: int = 1) -> dict:
    return {
        "states": list(range(num_states)),
        "named_wildcards": [],
        "transitions": {
            "0": [
                {
                    "q": 0,
                    "alpha": "",
                    "A": {"type": "NodeTransition", "name": "TestContext", "down": 1, "up": 1},
                    "t": ["LEFT_CHILD"],
                    "q_prime": final_state,
                    "beta": "",
                }
            ]
        },
        "initial_state": 0,
        "final_states": final_state,
    }


def test_get_node_style():
    style = get_node_style("red")
    assert style["fillcolor"] == "#ff0000"
    assert style["fontcolor"] == "white"

    style = get_node_style("#FFFFFF")
    assert style["fillcolor"] == "#ffffff"
    assert style["fontcolor"] == "black"

    style = get_node_style("invalid")
    assert style["fillcolor"] == "#c8c8c8"


def test_format_stack():
    assert format_stack(None) == "ε"
    assert format_stack([]) == "ε"
    assert format_stack("B") == "B"
    assert format_stack(["B", "I"]) == "BI"
    assert format_stack(["X", "Y"]) == "XY"


def test_format_transition_label():
    t = {
        "q": 0,
        "alpha": "",
        "A": {"type": "NodeTransition", "name": "TestContext", "down": 1, "up": 1},
        "t": ["LEFT_CHILD"],
        "q_prime": 1,
        "beta": "",
    }
    label = format_transition_label(t)
    assert "Test" in label
    assert "LC" in label

    t2 = {
        "q": 0,
        "alpha": "",
        "A": {"type": "NamedTransition", "name": "var"},
        "t": [],
        "q_prime": 1,
        "beta": "",
    }
    assert "<var>" in format_transition_label(t2)

    t3 = {
        "q": 0,
        "alpha": "",
        "A": {"type": "CallTransition", "subpattern_name": "sub", "args": ["arg1"]},
        "t": [],
        "q_prime": 1,
        "beta": "",
    }
    assert "sub(arg1)" in format_transition_label(t3)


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


@patch("graphviz.Digraph")
def test_visualize_pda_font_size(mock_digraph_class):
    mock_dot = MagicMock()
    mock_digraph_class.return_value = mock_dot

    pda = json.loads(compile_pda_json("x = ?", lang="python"))
    visualize_pda(pda, "dummy_path", font_size=20, node_intervals="all")

    mock_dot.edge_attr.update.assert_any_call(fontsize="20")
    node_calls = list(mock_dot.node.call_args_list)
    assert len(node_calls) >= 2
    for _, kwargs in node_calls:
        assert kwargs["fontsize"] == "12"


def test_add_node_to_graph_fixed_font_size():
    mock_graph = MagicMock()
    pda = _sample_pda()

    add_node_to_graph(mock_graph, 0, pda)
    mock_graph.node.assert_called_with(
        "0",
        "0",
        shape="circle",
        fixedsize="true",
        width="0.6",
        fontsize="12",
        style="filled",
        fillcolor="lightblue",
        fontcolor="black",
    )


@patch("graphviz.Digraph")
def test_visualize_pda_highlights(mock_digraph_class):
    mock_dot = MagicMock()
    mock_digraph_class.return_value = mock_dot

    pda = _sample_pda(num_states=3, final_state=1)
    visualize_pda(pda, "dummy_path", highlights={"2": {"color": "green"}}, node_intervals="all")

    found_green = any(
        args[0] == "2" and kwargs.get("fillcolor") == "#008000"
        for args, kwargs in mock_dot.node.call_args_list
    )
    assert found_green


@patch("graphviz.Digraph")
def test_visualize_pda_wrap_at(mock_digraph_class):
    mock_dot = MagicMock()
    mock_digraph_class.return_value = mock_dot
    mock_subgraph = MagicMock()
    mock_dot.subgraph.return_value.__enter__.return_value = mock_subgraph

    pda = _sample_pda(num_states=6, final_state=5)
    visualize_pda(pda, "dummy_path", wrap_at=2, node_intervals="all")

    assert mock_dot.subgraph.call_count == 3
    mock_subgraph.attr.assert_any_call(rank="same")


@patch("graphviz.Digraph")
def test_visualize_pda_with_subpatterns(mock_digraph_class):
    mock_dot = MagicMock()
    mock_digraph_class.return_value = mock_dot
    mock_subgraph = MagicMock()
    mock_dot.subgraph.return_value.__enter__.return_value = mock_subgraph

    pda_dict = {
        "__main__": _sample_pda(),
        "SubPattern::trans": _sample_pda(),
    }
    visualize_pda(pda_dict, "dummy_path", node_intervals="all")
    mock_dot.subgraph.assert_any_call(name="cluster_SubPattern__trans")
