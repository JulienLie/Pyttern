//! PyO3 Python bindings exposing `pyttern._rust` backed by `pyttern_core`.

use std::collections::HashMap;
use std::path::PathBuf;

use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyttern_core::pattern::result::{MatchResult as CoreMatchResult, NodeSpan};
use pyttern_core::{
    CompiledPattern as CoreCompiledPattern, PatternCompiler as CoreCompiler,
    SubPatternCatalog as CoreCatalog,
};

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

/// Match result produced by `RustCompiledPattern.match_code`.
#[pyclass]
#[derive(Clone, Debug)]
pub struct RustMatchResult {
    #[pyo3(get)]
    pub matched: bool,
    #[pyo3(get)]
    pub name: String,
    #[pyo3(get)]
    pub matches: Vec<RustMatch>,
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
        Self {
            matched: res.matched,
            name: res.name,
            matches,
        }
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

    pub fn clear(&mut self) {
        self.inner.clear();
    }
}

/// Compiled PDA-backed Python pattern exposed to Python.
#[pyclass]
#[derive(Clone, Debug)]
pub struct RustCompiledPattern {
    inner: CoreCompiledPattern,
}

#[pymethods]
impl RustCompiledPattern {
    #[new]
    #[pyo3(signature = (pattern, name=None, catalog=None, prune_type_annotations=true))]
    pub fn new(
        pattern: &str,
        name: Option<&str>,
        catalog: Option<&RustCatalog>,
        prune_type_annotations: bool,
    ) -> PyResult<Self> {
        let core_cat = catalog.map(|c| c.inner.clone()).unwrap_or_default();
        let mut compiler = CoreCompiler::new(prune_type_annotations, core_cat);
        let inner = compiler
            .compile_code(pattern, name)
            .map_err(PyValueError::new_err)?;
        Ok(Self { inner })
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
}

#[pymodule]
fn _rust(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<RustNode>()?;
    m.add_class::<RustMatch>()?;
    m.add_class::<RustMatchResult>()?;
    m.add_class::<RustCatalog>()?;
    m.add_class::<RustCompiledPattern>()?;
    Ok(())
}
