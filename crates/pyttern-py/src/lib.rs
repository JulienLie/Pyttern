//! PyO3 Python bindings exposing `pyttern._rust` backed by `pyttern_core`.

use std::collections::HashMap;
use std::path::{Path, PathBuf};

use pyo3::exceptions::{PyFileNotFoundError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::PyDict;
use pyttern_core::language_processors::{Languages, Processor};
use pyttern_core::pattern::composite::CompositeOp;
use pyttern_core::pattern::result::{MatchResult as CoreMatchResult, NodeSpan};
use pyttern_core::simulator::matcher::Matcher;
use pyttern_core::simulator::pda::Pda;
use pyttern_core::subpattern::parser::{
    parse_subpatterns_from_file as core_parse_sp_file,
    parse_subpatterns_from_str as core_parse_sp_str,
};
use pyttern_core::{
    try_detect_language as core_try_detect, validate_syntax as core_validate,
    CompiledPattern as CoreCompiledPattern, PatternCompiler as CoreCompiler,
    PatternNode as CorePatternNode, PytternMatcher as CorePytternMatcher,
    SubPatternCatalog as CoreCatalog,
};

fn parse_lang(lang: &str) -> PyResult<Languages> {
    Languages::parse_loose(lang).map_err(PyValueError::new_err)
}

/// Lightweight CST node span returned in variable bindings on the Rust backend.
#[pyclass(eq, hash, frozen)]
#[derive(Clone, Debug, PartialEq, Eq, Hash)]
pub struct RustNode {
    #[pyo3(get)]
    pub kind: String,
    #[pyo3(get)]
    pub text: String,
    #[pyo3(get)]
    pub start_line: usize,
    #[pyo3(get)]
    pub start_col: usize,
    #[pyo3(get)]
    pub end_line: usize,
    #[pyo3(get)]
    pub end_col: usize,
}

impl From<&NodeSpan> for RustNode {
    fn from(span: &NodeSpan) -> Self {
        Self {
            kind: span.kind.clone(),
            text: span.text.clone(),
            start_line: span.start_line,
            start_col: span.start_col,
            end_line: span.end_line,
            end_col: span.end_col,
        }
    }
}

#[pymethods]
impl RustNode {
    /// ANTLR-compatible helper returning the node's source text.
    #[allow(non_snake_case)]
    pub fn getText(&self) -> &str {
        &self.text
    }

    pub fn __str__(&self) -> &str {
        &self.text
    }

    pub fn __repr__(&self) -> String {
        format!(
            "RustNode(kind={:?}, text={:?}, line={}:{}..{}:{})",
            self.kind, self.text, self.start_line, self.start_col, self.end_line, self.end_col
        )
    }
}

/// Individual PDA simulation match record returned by `RustCompiledPattern`.
#[pyclass]
#[derive(Clone, Debug)]
pub struct RustMatch {
    #[pyo3(get)]
    pub n_step: usize,
    #[pyo3(get)]
    pub bindings: HashMap<String, Option<RustNode>>,
}

#[pymethods]
impl RustMatch {
    pub fn __repr__(&self) -> String {
        format!(
            "RustMatch(n_step={}, bindings={:?})",
            self.n_step,
            self.bindings.keys().collect::<Vec<_>>()
        )
    }
}

/// Match result produced by `RustCompiledPattern`, `RustPattern`, and `RustPytternMatcher`.
#[pyclass]
#[derive(Clone, Debug)]
pub struct RustMatchResult {
    #[pyo3(get)]
    pub matched: bool,
    #[pyo3(get)]
    pub name: String,
    #[pyo3(get)]
    pub matches: Vec<RustMatch>,
    #[pyo3(get)]
    pub children: Vec<RustMatchResult>,
    #[pyo3(get)]
    pub is_composite: bool,
}

impl From<CoreMatchResult> for RustMatchResult {
    fn from(res: CoreMatchResult) -> Self {
        let matches = res
            .matches
            .into_iter()
            .map(|m| {
                let bindings = m
                    .bindings
                    .into_iter()
                    .map(|(k, v)| (k, v.as_ref().map(RustNode::from)))
                    .collect();
                RustMatch {
                    n_step: m.n_step,
                    bindings,
                }
            })
            .collect();
        let children = res
            .children
            .into_iter()
            .map(RustMatchResult::from)
            .collect();
        Self {
            matched: res.matched,
            name: res.name,
            matches,
            children,
            is_composite: res.is_composite,
        }
    }
}

#[pymethods]
impl RustMatchResult {
    pub fn __bool__(&self) -> bool {
        self.matched
    }

    pub fn count(&self) -> usize {
        if !self.is_composite {
            self.matches.len()
        } else {
            self.children.iter().map(|c| c.count()).sum()
        }
    }

    #[getter]
    pub fn leaf_results(&self) -> Vec<RustMatchResult> {
        if self.children.is_empty() && !self.is_composite {
            return vec![self.clone()];
        }
        let mut out = Vec::new();
        for child in &self.children {
            out.extend(child.leaf_results());
        }
        out
    }

    #[getter]
    pub fn bindings(&self) -> Vec<HashMap<String, Option<RustNode>>> {
        self.matches.iter().map(|m| m.bindings.clone()).collect()
    }

    #[getter]
    pub fn binding(&self) -> Option<HashMap<String, Option<RustNode>>> {
        self.matches.first().map(|m| m.bindings.clone())
    }
}

/// Subpattern catalog holding parsed `.myt` definitions for the Rust engine.
#[pyclass]
#[derive(Clone, Debug, Default)]
pub struct RustCatalog {
    pub inner: CoreCatalog,
}

#[pymethods]
impl RustCatalog {
    #[new]
    pub fn new() -> Self {
        Self {
            inner: CoreCatalog::new(),
        }
    }

    #[pyo3(signature = (code, override_existing=true))]
    pub fn load_string(&mut self, code: &str, override_existing: bool) -> PyResult<Vec<String>> {
        self.inner
            .load_string(code, override_existing)
            .map_err(PyValueError::new_err)
    }

    #[pyo3(signature = (path, override_existing=true))]
    pub fn load_file(&mut self, path: &str, override_existing: bool) -> PyResult<Vec<String>> {
        self.inner
            .load_file(&PathBuf::from(path), override_existing)
            .map_err(PyValueError::new_err)
    }

    pub fn names(&self) -> Vec<String> {
        self.inner.names()
    }

    pub fn remove(&mut self, name: &str) -> bool {
        self.inner.remove(name)
    }

    pub fn clear(&mut self) {
        self.inner.clear();
    }
}

/// Compiled PDA-backed leaf pattern exposed to Python.
#[pyclass]
#[derive(Clone, Debug)]
pub struct RustCompiledPattern {
    inner: CoreCompiledPattern,
}

#[pymethods]
impl RustCompiledPattern {
    #[new]
    #[pyo3(signature = (pattern, name=None, catalog=None, prune_type_annotations=true, language="python"))]
    pub fn new(
        pattern: &str,
        name: Option<&str>,
        catalog: Option<&RustCatalog>,
        prune_type_annotations: bool,
        language: &str,
    ) -> PyResult<Self> {
        let lang = parse_lang(language)?;
        let core_cat = catalog.map(|c| c.inner.clone()).unwrap_or_default();
        let mut compiler = CoreCompiler::with_language(lang, prune_type_annotations, core_cat);
        let inner = compiler
            .compile_code(pattern, name)
            .map_err(PyValueError::new_err)?;
        Ok(Self { inner })
    }

    #[getter]
    pub fn name(&self) -> &str {
        &self.inner.name
    }

    #[pyo3(signature = (code, stop_at_first=false))]
    pub fn match_code(
        &self,
        py: Python<'_>,
        code: &str,
        stop_at_first: bool,
    ) -> PyResult<RustMatchResult> {
        let res = py
            .allow_threads(|| self.inner.match_code(code, stop_at_first))
            .map_err(PyValueError::new_err)?;
        Ok(res.into())
    }

    #[pyo3(signature = (codes, stop_at_first=false, parallel=true))]
    pub fn match_batch(
        &self,
        py: Python<'_>,
        codes: Vec<String>,
        stop_at_first: bool,
        parallel: bool,
    ) -> PyResult<Vec<RustMatchResult>> {
        let results = py
            .allow_threads(|| self.inner.match_batch(&codes, stop_at_first, parallel))
            .map_err(PyValueError::new_err)?;
        Ok(results.into_iter().map(RustMatchResult::from).collect())
    }

    pub fn to_pda_json(&self) -> PyResult<String> {
        self.inner
            .main_pda()
            .to_json()
            .map_err(|e| PyValueError::new_err(e.to_string()))
    }

    pub fn to_swagger_pda_json(&self) -> PyResult<String> {
        serde_json::to_string(&Pda::map_to_swagger_json_value(&self.inner.pdas))
            .map_err(|e| PyValueError::new_err(e.to_string()))
    }
}

/// Polymorphic compiled pattern (leaf PDA or composite AND/OR/NOT tree) in Rust.
#[pyclass]
#[derive(Clone, Debug)]
pub struct RustPattern {
    inner: CorePatternNode,
}

#[pymethods]
impl RustPattern {
    #[staticmethod]
    #[pyo3(signature = (source, language="python", name=None, catalog=None, prune_type_annotations=true))]
    pub fn compile(
        source: &str,
        language: &str,
        name: Option<&str>,
        catalog: Option<&RustCatalog>,
        prune_type_annotations: bool,
    ) -> PyResult<Self> {
        let lang = parse_lang(language)?;
        let cat = catalog.map(|c| c.inner.clone()).unwrap_or_default();
        let mut compiler = CoreCompiler::with_language(lang, prune_type_annotations, cat);
        let inner = compiler
            .compile(source, name)
            .map_err(PyValueError::new_err)?;
        Ok(Self { inner })
    }

    #[staticmethod]
    #[pyo3(signature = (path, language="python", op="and", name=None, catalog=None, prune_type_annotations=true))]
    pub fn compile_dir(
        path: &str,
        language: &str,
        op: &str,
        name: Option<&str>,
        catalog: Option<&RustCatalog>,
        prune_type_annotations: bool,
    ) -> PyResult<Self> {
        let p = Path::new(path);
        if !p.exists() {
            return Err(PyFileNotFoundError::new_err(format!(
                "Pattern directory not found: {path}"
            )));
        }
        let lang = parse_lang(language)?;
        let comp_op = CompositeOp::from_str_loose(op).map_err(PyValueError::new_err)?;
        let cat = catalog.map(|c| c.inner.clone()).unwrap_or_default();
        let mut compiler = CoreCompiler::with_language(lang, prune_type_annotations, cat);
        let comp = compiler
            .compile_dir(p, comp_op, name)
            .map_err(PyValueError::new_err)?;
        Ok(Self {
            inner: CorePatternNode::Composite(comp),
        })
    }

    #[staticmethod]
    #[pyo3(signature = (json_str, language="python", catalog=None, prune_type_annotations=true))]
    pub fn compile_json(
        json_str: &str,
        language: &str,
        catalog: Option<&RustCatalog>,
        prune_type_annotations: bool,
    ) -> PyResult<Self> {
        let lang = parse_lang(language)?;
        let val: serde_json::Value = serde_json::from_str(json_str)
            .map_err(|e| PyValueError::new_err(format!("Invalid pattern JSON: {e}")))?;
        let cat = catalog.map(|c| c.inner.clone()).unwrap_or_default();
        let mut compiler = CoreCompiler::with_language(lang, prune_type_annotations, cat);
        let inner = compiler.compile_json(&val).map_err(PyValueError::new_err)?;
        Ok(Self { inner })
    }

    #[getter]
    pub fn name(&self) -> &str {
        self.inner.name()
    }

    #[getter]
    pub fn is_composite(&self) -> bool {
        matches!(self.inner, CorePatternNode::Composite(_))
    }

    #[pyo3(signature = (target, stop_at_first=None))]
    pub fn matches(
        &self,
        py: Python<'_>,
        target: &str,
        stop_at_first: Option<bool>,
    ) -> PyResult<RustMatchResult> {
        let code = if !target.contains('\n') && Path::new(target).is_file() {
            std::fs::read_to_string(Path::new(target))
                .map_err(|e| PyValueError::new_err(format!("Failed to read {target}: {e}")))?
        } else {
            target.to_string()
        };
        let res = py
            .allow_threads(|| self.inner.matches_code(&code, stop_at_first))
            .map_err(PyValueError::new_err)?;
        Ok(res.into())
    }

    #[pyo3(signature = (codes, stop_at_first=None, parallel=true))]
    pub fn match_batch(
        &self,
        py: Python<'_>,
        codes: Vec<String>,
        stop_at_first: Option<bool>,
        parallel: bool,
    ) -> PyResult<Vec<RustMatchResult>> {
        let results = py
            .allow_threads(|| self.inner.match_batch(&codes, stop_at_first, parallel))
            .map_err(PyValueError::new_err)?;
        Ok(results.into_iter().map(RustMatchResult::from).collect())
    }
}

/// Rust-backed orchestrator mirroring `pyttern.PytternMatcher`.
#[pyclass]
#[derive(Clone, Debug)]
pub struct RustPytternMatcher {
    inner: CorePytternMatcher,
}

#[pymethods]
impl RustPytternMatcher {
    #[new]
    #[pyo3(signature = (match_details=false, stop_at_first=None, catalog=None, prune_type_annotations=true))]
    pub fn new(
        match_details: bool,
        stop_at_first: Option<bool>,
        catalog: Option<&RustCatalog>,
        prune_type_annotations: bool,
    ) -> Self {
        let cat = catalog.map(|c| c.inner.clone()).unwrap_or_default();
        Self {
            inner: CorePytternMatcher::new(
                match_details,
                stop_at_first,
                cat,
                prune_type_annotations,
            ),
        }
    }

    #[getter]
    pub fn match_details(&self) -> bool {
        self.inner.match_details
    }

    #[getter]
    pub fn stop_at_first(&self) -> bool {
        self.inner.stop_at_first
    }

    pub fn match_target(
        &mut self,
        pattern: &str,
        code: &str,
        lang: &str,
    ) -> PyResult<RustMatchResult> {
        let l = parse_lang(lang)?;
        let res = self
            .inner
            .match_target(pattern, code, l)
            .map_err(PyValueError::new_err)?;
        Ok(res.into())
    }

    pub fn match_file_matrix(
        &mut self,
        pattern_paths: Vec<String>,
        code_paths: Vec<String>,
    ) -> PyResult<HashMap<String, HashMap<String, RustMatchResult>>> {
        let matrix = self
            .inner
            .match_file_matrix(&pattern_paths, &code_paths)
            .map_err(PyValueError::new_err)?;
        Ok(matrix
            .into_iter()
            .map(|(c, row)| {
                (
                    c,
                    row.into_iter()
                        .map(|(p, r)| (p, RustMatchResult::from(r)))
                        .collect(),
                )
            })
            .collect())
    }
}

#[pyfunction]
#[pyo3(signature = (code, lang="python", prune_type_annotations=true))]
pub fn parse_tree_json(code: &str, lang: &str, prune_type_annotations: bool) -> PyResult<String> {
    let l = parse_lang(lang)?;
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
    catalog: Option<&RustCatalog>,
    prune_type_annotations: bool,
) -> PyResult<String> {
    let l = parse_lang(lang)?;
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
    catalog: Option<&RustCatalog>,
    prune_type_annotations: bool,
) -> PyResult<String> {
    let l = parse_lang(lang)?;
    let mut cat = catalog.map(|c| c.inner.clone()).unwrap_or_default();
    let res = py
        .allow_threads(|| -> Result<String, String> {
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
        .map_err(PyValueError::new_err)?;
    Ok(res)
}

#[pyfunction]
#[pyo3(signature = (code, lang="python"))]
pub fn validate_syntax(py: Python<'_>, code: &str, lang: &str) -> PyResult<Option<PyObject>> {
    let l = parse_lang(lang)?;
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
pub fn inspect_subpatterns_json(source: &str, is_file: bool) -> PyResult<String> {
    let defs = if is_file {
        core_parse_sp_file(Path::new(source))
    } else {
        core_parse_sp_str(source)
    }
    .map_err(PyValueError::new_err)?;

    let out: Vec<serde_json::Value> = defs
        .into_iter()
        .map(|d| {
            let trans_names: Vec<String> = d.transformations.keys().cloned().collect();
            serde_json::json!({
                "name": d.name,
                "type": d.kind.as_str(),
                "args_order": d.args_order,
                "body_var": d.body_var,
                "code": d.code,
                "transformations": trans_names,
            })
        })
        .collect();
    serde_json::to_string(&out).map_err(|e| PyValueError::new_err(e.to_string()))
}

#[pymodule]
fn _rust(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<RustNode>()?;
    m.add_class::<RustMatch>()?;
    m.add_class::<RustMatchResult>()?;
    m.add_class::<RustCatalog>()?;
    m.add_class::<RustCompiledPattern>()?;
    m.add_class::<RustPattern>()?;
    m.add_class::<RustPytternMatcher>()?;
    m.add_function(wrap_pyfunction!(parse_tree_json, m)?)?;
    m.add_function(wrap_pyfunction!(compile_pda_json, m)?)?;
    m.add_function(wrap_pyfunction!(match_with_trace_json, m)?)?;
    m.add_function(wrap_pyfunction!(validate_syntax, m)?)?;
    m.add_function(wrap_pyfunction!(try_detect_language, m)?)?;
    m.add_function(wrap_pyfunction!(inspect_subpatterns_json, m)?)?;
    Ok(())
}
