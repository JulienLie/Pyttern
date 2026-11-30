//! PyO3 Python extension exposing direct Rust `#[pyclass]` types under `pyttern._rust`.

pub mod catalog;
pub mod matcher;
pub mod patterns;
pub mod results;

use std::path::Path;

use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::PyDict;
use pyttern_core::language_processors::{Languages, Processor};
use pyttern_core::simulator::matcher::Matcher;
use pyttern_core::simulator::pda::Pda;
use pyttern_core::subpattern::parser::{
    parse_subpatterns_from_file as core_parse_sp_file,
    parse_subpatterns_from_str as core_parse_sp_str,
};
use pyttern_core::{
    try_detect_language as core_try_detect, validate_syntax as core_validate,
    PatternCompiler as CoreCompiler,
};

use catalog::{check_opt_subpattern_lang, ParsedSubPatternInfo, SubPatternCatalog};
use matcher::PytternMatcher;
use patterns::{
    AndPattern, CompiledPattern, CompositePattern, LeafPattern, NotPattern, OrPattern,
    PatternCompiler,
};
use results::{Match, MatchResult, MatchSet, RustNode};

#[pyfunction]
#[pyo3(signature = (code, lang="python", prune_type_annotations=true))]
pub fn parse_tree_json(code: &str, lang: &str, prune_type_annotations: bool) -> PyResult<String> {
    let l = Languages::parse_loose(lang).map_err(PyValueError::new_err)?;
    let proc = Processor::for_language(l, prune_type_annotations);
    let tree = proc
        .generate_tree_from_code(code)
        .map_err(PyValueError::new_err)?;
    serde_json::to_string(&tree.to_json_value()).map_err(|e| PyValueError::new_err(e.to_string()))
}

#[pyfunction]
#[pyo3(signature = (pattern, lang="python", catalog=None, prune_type_annotations=true))]
pub fn compile_pda_json(
    pattern: &str,
    lang: &str,
    catalog: Option<&SubPatternCatalog>,
    prune_type_annotations: bool,
) -> PyResult<String> {
    let l = Languages::parse_loose(lang).map_err(PyValueError::new_err)?;
    let cat = catalog.map(|c| c.inner.clone()).unwrap_or_default();
    let mut compiler = CoreCompiler::with_language(l, prune_type_annotations, cat);
    let compiled = compiler
        .compile_code(pattern, None)
        .map_err(PyValueError::new_err)?;
    serde_json::to_string(&Pda::map_to_swagger_json_value(&compiled.pdas))
        .map_err(|e| PyValueError::new_err(e.to_string()))
}

#[pyfunction]
#[pyo3(signature = (pattern, code, lang="python", catalog=None, prune_type_annotations=true))]
pub fn match_with_trace_json(
    py: Python<'_>,
    pattern: &str,
    code: &str,
    lang: &str,
    catalog: Option<&SubPatternCatalog>,
    prune_type_annotations: bool,
) -> PyResult<String> {
    let l = Languages::parse_loose(lang).map_err(PyValueError::new_err)?;
    let mut cat = catalog.map(|c| c.inner.clone()).unwrap_or_default();
    py.allow_threads(|| -> Result<String, String> {
        let proc = Processor::for_language(l, prune_type_annotations);
        let pat_tree = proc.generate_tree_from_code(pattern)?;
        let pdas = proc.create_pda(&pat_tree, &mut cat)?;
        let main_pda = pdas
            .get("__main__")
            .ok_or_else(|| "Missing '__main__' PDA".to_string())?;
        let code_tree = proc.generate_tree_from_code(code)?;
        let (_, init_state, steps, n_step) =
            Matcher::match_pda_with_trace(main_pda, &code_tree, code_tree.root, &cat);
        let match_states: Vec<usize> = steps
            .iter()
            .enumerate()
            .filter_map(|(i, s)| if s.matched { Some(i) } else { None })
            .collect();
        let payload = serde_json::json!({
            "n_steps": n_step,
            "state": init_state,
            "match_states": match_states,
            "steps": steps,
        });
        serde_json::to_string(&payload).map_err(|e| e.to_string())
    })
    .map_err(PyValueError::new_err)
}

#[pyfunction]
#[pyo3(signature = (code, lang="python"))]
pub fn validate_syntax(py: Python<'_>, code: &str, lang: &str) -> PyResult<Option<PyObject>> {
    let l = Languages::parse_loose(lang).map_err(PyValueError::new_err)?;
    match core_validate(code, l) {
        Ok(()) => Ok(None),
        Err(err) => {
            let dict = PyDict::new(py);
            dict.set_item("line", err.line)?;
            dict.set_item("column", err.column)?;
            dict.set_item("symbol", err.symbol)?;
            dict.set_item("msg", err.msg)?;
            Ok(Some(dict.into_any().unbind()))
        }
    }
}

#[pyfunction]
pub fn try_detect_language(code: &str) -> PyResult<String> {
    core_try_detect(code)
        .map(|l| l.as_str().to_string())
        .map_err(PyValueError::new_err)
}

#[pyfunction]
#[pyo3(signature = (source, language=None))]
pub fn parse_subpattern_from_file(
    source: &Bound<'_, PyAny>,
    language: Option<&Bound<'_, PyAny>>,
) -> PyResult<Vec<ParsedSubPatternInfo>> {
    check_opt_subpattern_lang(language)?;
    let path_str = source.str()?.extract::<String>()?;
    let defs = core_parse_sp_file(Path::new(&path_str)).map_err(PyValueError::new_err)?;
    Ok(defs.iter().map(ParsedSubPatternInfo::from).collect())
}

#[pyfunction]
#[pyo3(signature = (code, language=None))]
pub fn parse_subpattern_from_string(
    code: &str,
    language: Option<&Bound<'_, PyAny>>,
) -> PyResult<Vec<ParsedSubPatternInfo>> {
    check_opt_subpattern_lang(language)?;
    let defs = core_parse_sp_str(code).map_err(PyValueError::new_err)?;
    Ok(defs.iter().map(ParsedSubPatternInfo::from).collect())
}

#[pymodule]
fn _rust(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<RustNode>()?;
    m.add_class::<Match>()?;
    m.add_class::<MatchSet>()?;
    m.add_class::<MatchResult>()?;
    m.add_class::<ParsedSubPatternInfo>()?;
    m.add_class::<SubPatternCatalog>()?;
    m.add_class::<CompiledPattern>()?;
    m.add_class::<LeafPattern>()?;
    m.add_class::<CompositePattern>()?;
    m.add_class::<AndPattern>()?;
    m.add_class::<OrPattern>()?;
    m.add_class::<NotPattern>()?;
    m.add_class::<PatternCompiler>()?;
    m.add_class::<PytternMatcher>()?;
    m.add_function(wrap_pyfunction!(parse_tree_json, m)?)?;
    m.add_function(wrap_pyfunction!(compile_pda_json, m)?)?;
    m.add_function(wrap_pyfunction!(match_with_trace_json, m)?)?;
    m.add_function(wrap_pyfunction!(validate_syntax, m)?)?;
    m.add_function(wrap_pyfunction!(try_detect_language, m)?)?;
    m.add_function(wrap_pyfunction!(parse_subpattern_from_file, m)?)?;
    m.add_function(wrap_pyfunction!(parse_subpattern_from_string, m)?)?;
    Ok(())
}
