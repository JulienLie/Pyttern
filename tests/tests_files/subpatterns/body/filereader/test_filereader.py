from pathlib import Path
import pytest

from pyttern import match_files, SubPatternCatalog
from pyttern.language_processors.languages import Languages
from pyttern.subpattern.subpattern_parser import parse_subpattern_from_file


@pytest.fixture
def catalog():
    cat = SubPatternCatalog()
    subpattern_file = Path(__file__).parent / "filereader.myt"
    cat.load_file(subpattern_file)
    return cat


def test_filereader_with_context_match(catalog):
    pattern_path = Path(__file__).parent / "filereader.pyt"
    code_path = Path(__file__).parent / "FileReader_ok1.py"

    res, det = match_files(pattern_path, code_path, match_details=True, catalog=catalog)
    assert res, det
    assert det.count() > 0
    bindings = det.matches[0].bindings
    assert bindings["clazz"].getText() == "FileReader"
    assert bindings["method"].getText() == "readLines"
    assert bindings["file"].getText() == "file"
    assert bindings["reader"].getText() == "f"
    assert bindings["lines"].getText() == "lines"


def test_filereader_open_close_match(catalog):
    pattern_path = Path(__file__).parent / "filereader.pyt"
    code_path = Path(__file__).parent / "FileReader_ok2.py"

    res, det = match_files(pattern_path, code_path, match_details=True, catalog=catalog)
    assert res, det
    assert det.count() > 0
    bindings = det.matches[0].bindings
    assert bindings["clazz"].getText() == "FileReader"
    assert bindings["method"].getText() == "readLines"
    assert bindings["file"].getText() == "file"
    assert bindings["reader"].getText() == "f"
    assert bindings["lines"].getText() == "lines"


def test_filereader_init_after_match(catalog):
    pattern_path = Path(__file__).parent / "filereader.pyt"
    code_path = Path(__file__).parent / "FileReader_ok3.py"

    res, det = match_files(pattern_path, code_path, match_details=True, catalog=catalog)
    assert res, det
    assert det.count() > 0
    bindings = det.matches[0].bindings
    assert bindings["clazz"].getText() == "FileReader"
    assert bindings["method"].getText() == "readLines"


def test_filereader_mismatch(catalog):
    pattern_path = Path(__file__).parent / "filereader.pyt"
    code_path = Path(__file__).parent / "FileReader_ko.py"

    res, det = match_files(pattern_path, code_path, match_details=True, catalog=catalog)
    assert not res


def test_filereader_no_close_mismatch(catalog):
    pattern_path = Path(__file__).parent / "filereader.pyt"
    code_path = Path(__file__).parent / "FileReader_no_close_ko.py"

    res, det = match_files(pattern_path, code_path, match_details=True, catalog=catalog)
    assert not res


def test_filereader_no_as_mismatch(catalog):
    pattern_path = Path(__file__).parent / "filereader.pyt"
    code_path = Path(__file__).parent / "FileReader_no_as_ko.py"

    res, det = match_files(pattern_path, code_path, match_details=True, catalog=catalog)
    assert not res


def test_filereader_no_open_mismatch(catalog):
    pattern_path = Path(__file__).parent / "filereader.pyt"
    code_path = Path(__file__).parent / "FileReader_no_open_ko.py"

    res, det = match_files(pattern_path, code_path, match_details=True, catalog=catalog)
    assert not res


def test_filereader_wrong_attr_mismatch(catalog):
    pattern_path = Path(__file__).parent / "filereader.pyt"
    code_path = Path(__file__).parent / "FileReader_wrong_attr_ko.py"

    res, det = match_files(pattern_path, code_path, match_details=True, catalog=catalog)
    assert not res


def test_filereader_subpattern_metadata():
    subpattern_file = Path(__file__).parent / "filereader.myt"
    ret = parse_subpattern_from_file(str(subpattern_file), Languages.PYTHON)
    assert len(ret) == 2
    by_name = {sp.name: sp for sp in ret}

    assert by_name["FileReaderClass"].type == "OR"
    assert by_name["FileReaderClass"].body_var == "body"
    assert by_name["FileReaderClass"].args_order == ["clazz", "file"]

    assert by_name["ReadMethod"].type == "OR"
    assert by_name["ReadMethod"].body_var == "body"
    assert by_name["ReadMethod"].args_order == ["method", "file"]
