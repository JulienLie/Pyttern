from pathlib import Path

import pytest

from pyttern import match_files, SubPatternCatalog


@pytest.fixture
def catalog():
    cat = SubPatternCatalog()
    subpattern_path = Path(__file__).parent / "unbound.myt"
    cat.load_file(subpattern_path)
    return cat


@pytest.mark.timeout(2)
def test_unbound_assign(catalog):
    pattern_path = Path(__file__).parent / "unbound.pyt"
    code_path = Path(__file__).parent / "unbound_assign_ok.py"

    res, det = match_files(pattern_path, code_path, match_details=True, catalog=catalog)
    assert res, det

    assert len(det.matches) == 1, f"Expected 1 match, got {len(det.matches)}"
    match = det.matches[0]
    bindings = match.bindings
    assert "x" in bindings, "Expected binding for 'x'"
    binding_x = bindings["x"]
    assert binding_x.__class__.__name__ in ("NameContext", "RustNode", "ArenaNodeRef"), f"Expected binding type 'NameContext', 'RustNode', or 'ArenaNodeRef', got {binding_x.__class__.__name__}"
    assert binding_x.getText() == "a", f"Expected binding text 'a', got {binding_x.getText()}"


@pytest.mark.timeout(2)
def test_unbound_use(catalog):
    pattern_path = Path(__file__).parent / "unbound.pyt"
    code_path = Path(__file__).parent / "unbound_use_ok.py"

    res, det = match_files(pattern_path, code_path, match_details=True, catalog=catalog)
    assert res, det

    assert len(det.matches) == 1, f"Expected 1 match, got {len(det.matches)}"
    match = det.matches[0]
    bindings = match.bindings
    assert "x" in bindings, "Expected binding for 'x'"
    binding_x = bindings["x"]
    assert binding_x.__class__.__name__ in ("TerminalNodeImpl", "RustNode", "ArenaNodeRef"), (f"Expected binding type 'TerminalNodeImpl', 'RustNode', or 'ArenaNodeRef', "
                                                        f"got {binding_x.__class__.__name__}")
    assert binding_x.getText() == "10", f"Expected binding text '10', got {binding_x.getText()}"


@pytest.mark.timeout(2)
def test_unbound_call(catalog):
    pattern_path = Path(__file__).parent / "unbound.pyt"
    code_path = Path(__file__).parent / "unbound_call_ok.py"

    res, det = match_files(pattern_path, code_path, match_details=True, catalog=catalog)
    assert res, det

    assert len(det.matches) == 1, f"Expected 1 match, got {len(det.matches)}"
    match = det.matches[0]
    bindings = match.bindings
    assert "x" in bindings, "Expected binding for 'x'"
    binding_x = bindings["x"]
    assert binding_x.__class__.__name__ in ("NameContext", "RustNode", "ArenaNodeRef"), f"Expected binding type 'NameContext', 'RustNode', or 'ArenaNodeRef', got {binding_x.__class__.__name__}"
    assert binding_x.getText() == "print", f"Expected binding text 'print', got {binding_x.getText()}"
