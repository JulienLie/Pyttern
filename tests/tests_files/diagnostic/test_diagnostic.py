from pathlib import Path
import pytest

from pyttern.editor_support import run_diagnostics

BASE = Path(__file__).parent


@pytest.mark.timeout(1)
def test_diagnostic_ok():
    content = (BASE / "code_ok.pyt").read_text(encoding="utf-8")
    assert run_diagnostics(content) == []


def test_contains_ko():
    content = (BASE / "contains_ko.pyt").read_text(encoding="utf-8")
    res = run_diagnostics(content)
    assert len(res) >= 1
    assert res[0]["line"] == 1
    assert res[0]["msg"]
