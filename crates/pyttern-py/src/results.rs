//! Direct PyO3 `#[pyclass]` bindings for `RustNode`, `Match`, `MatchSet`, and `MatchResult`.

use std::collections::HashMap;

use pyo3::exceptions::PyKeyError;
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyTuple};
use pyttern_core::pattern::result::{MatchResult as CoreMatchResult, NodeSpan};

/// Lightweight CST node span returned in variable bindings.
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

/// Individual PDA simulation match record.
#[pyclass(frozen)]
#[derive(Clone, Debug)]
pub struct Match {
    #[pyo3(get)]
    pub n_step: usize,
    #[pyo3(get)]
    pub bindings: HashMap<String, Option<RustNode>>,
}

#[pymethods]
impl Match {
    #[new]
    #[pyo3(signature = (n_step=0, bindings=None))]
    pub fn new(n_step: usize, bindings: Option<HashMap<String, Option<RustNode>>>) -> Self {
        Self {
            n_step,
            bindings: bindings.unwrap_or_default(),
        }
    }

    #[getter]
    pub fn binding(&self) -> HashMap<String, Option<RustNode>> {
        self.bindings.clone()
    }

    pub fn __repr__(&self) -> String {
        format!(
            "Match(n_step={}, bindings={:?})",
            self.n_step,
            self.bindings.keys().collect::<Vec<_>>()
        )
    }
}

/// Collection of matches recorded during PDA simulation.
#[pyclass(frozen)]
#[derive(Clone, Debug, Default)]
pub struct MatchSet {
    #[pyo3(get)]
    pub matches: Vec<Match>,
}

#[pymethods]
impl MatchSet {
    #[new]
    #[pyo3(signature = (matches=None))]
    pub fn new(matches: Option<Vec<Match>>) -> Self {
        Self {
            matches: matches.unwrap_or_default(),
        }
    }

    pub fn count(&self) -> usize {
        self.matches.len()
    }

    pub fn __len__(&self) -> usize {
        self.matches.len()
    }

    pub fn __bool__(&self) -> bool {
        !self.matches.is_empty()
    }

    pub fn __repr__(&self) -> String {
        format!("MatchSet(count={})", self.matches.len())
    }
}

/// Immutable match result returned by `LeafPattern`, `CompositePattern`, and `PytternMatcher`.
#[pyclass(frozen)]
#[derive(Debug)]
pub struct MatchResult {
    #[pyo3(get)]
    pub matched: bool,
    #[pyo3(get)]
    pub name: String,
    #[pyo3(get)]
    pub matches: Option<Py<MatchSet>>,
    children_vec: Vec<Py<MatchResult>>,
    #[pyo3(get)]
    pub children: Py<PyTuple>,
}

fn build_children_tuple(py: Python<'_>, children: &[Py<MatchResult>]) -> PyResult<Py<PyTuple>> {
    let child_objs: Vec<PyObject> = children
        .iter()
        .map(|c| c.clone_ref(py).into_any())
        .collect();
    Ok(PyTuple::new(py, &child_objs)?.unbind())
}

impl MatchResult {
    /// Materialize a `pyttern_core::MatchResult` directly into a Python `MatchResult` without intermediate conversion.
    pub fn from_core(py: Python<'_>, res: CoreMatchResult) -> PyResult<Py<Self>> {
        let mut py_children = Vec::with_capacity(res.children.len());
        for child in res.children {
            py_children.push(Self::from_core(py, child)?);
        }

        let matches = if res.is_composite {
            None
        } else {
            let rust_matches: Vec<Match> = res
                .matches
                .into_iter()
                .map(|m| Match {
                    n_step: m.n_step,
                    bindings: m
                        .bindings
                        .into_iter()
                        .map(|(k, v)| (k, v.as_ref().map(RustNode::from)))
                        .collect(),
                })
                .collect();
            Some(Py::new(
                py,
                MatchSet {
                    matches: rust_matches,
                },
            )?)
        };

        let children_tuple = build_children_tuple(py, &py_children)?;

        Py::new(
            py,
            Self {
                matched: res.matched,
                name: res.name,
                matches,
                children_vec: py_children,
                children: children_tuple,
            },
        )
    }

    pub fn from_composite(
        py: Python<'_>,
        name: String,
        matched: bool,
        py_children: Vec<Py<MatchResult>>,
    ) -> PyResult<Py<Self>> {
        let children_tuple = build_children_tuple(py, &py_children)?;
        Py::new(
            py,
            Self {
                matched,
                name,
                matches: None,
                children_vec: py_children,
                children: children_tuple,
            },
        )
    }

    fn collect_leaf_results(
        &self,
        py: Python<'_>,
        self_ref: Py<MatchResult>,
        out: &mut Vec<Py<MatchResult>>,
    ) {
        if self.children_vec.is_empty() {
            out.push(self_ref);
            return;
        }
        for child in &self.children_vec {
            let c_borrowed = child.borrow(py);
            c_borrowed.collect_leaf_results(py, child.clone_ref(py), out);
        }
    }
}

#[pymethods]
impl MatchResult {
    #[new]
    #[pyo3(signature = (matched, name, matches=None, children=None))]
    pub fn new(
        py: Python<'_>,
        matched: bool,
        name: String,
        matches: Option<Py<MatchSet>>,
        children: Option<&Bound<'_, PyAny>>,
    ) -> PyResult<Self> {
        let mut py_children = Vec::new();
        if let Some(ch_any) = children {
            for item in ch_any.try_iter()? {
                let item = item?;
                py_children.push(item.extract::<Py<MatchResult>>()?);
            }
        }
        let children_tuple = build_children_tuple(py, &py_children)?;
        Ok(Self {
            matched,
            name,
            matches,
            children_vec: py_children,
            children: children_tuple,
        })
    }

    pub fn __bool__(&self) -> bool {
        self.matched
    }

    #[getter]
    pub fn bindings(&self, py: Python<'_>) -> Vec<HashMap<String, Option<RustNode>>> {
        match &self.matches {
            Some(ms) => ms
                .borrow(py)
                .matches
                .iter()
                .map(|m| m.bindings.clone())
                .collect(),
            None => Vec::new(),
        }
    }

    #[getter]
    pub fn binding(&self, py: Python<'_>) -> Option<HashMap<String, Option<RustNode>>> {
        self.matches
            .as_ref()
            .and_then(|ms| ms.borrow(py).matches.first().map(|m| m.bindings.clone()))
    }

    pub fn count(&self, py: Python<'_>) -> usize {
        if let Some(ref ms) = self.matches {
            return ms.borrow(py).count();
        }
        self.children_vec
            .iter()
            .map(|c| c.borrow(py).count(py))
            .sum()
    }

    #[getter]
    pub fn leaf_results(slf: PyRef<'_, Self>, py: Python<'_>) -> PyResult<Vec<Py<MatchResult>>> {
        let self_py: Py<MatchResult> = Py::from(slf);
        let mut out = Vec::new();
        self_py
            .borrow(py)
            .collect_leaf_results(py, self_py.clone_ref(py), &mut out);
        Ok(out)
    }

    pub fn __getitem__(&self, py: Python<'_>, key: &str) -> PyResult<PyObject> {
        match key {
            "matched" | "result" => Ok(self
                .matched
                .into_pyobject(py)?
                .to_owned()
                .into_any()
                .unbind()),
            "name" => Ok(self.name.clone().into_pyobject(py)?.into_any().unbind()),
            "matches" => Ok(match &self.matches {
                Some(ms) => ms.clone_ref(py).into_any(),
                None => py.None(),
            }),
            "children" => Ok(self.children.clone_ref(py).into_any()),
            "bindings" => Ok(self.bindings(py).into_pyobject(py)?.into_any().unbind()),
            _ => Err(PyKeyError::new_err(key.to_string())),
        }
    }

    pub fn to_dict(&self, py: Python<'_>) -> PyResult<Py<PyDict>> {
        let dict = PyDict::new(py);
        dict.set_item("name", &self.name)?;
        dict.set_item("result", self.matched)?;
        if !self.children_vec.is_empty() {
            let mut ch_dicts = Vec::with_capacity(self.children_vec.len());
            for c in &self.children_vec {
                ch_dicts.push(c.borrow(py).to_dict(py)?);
            }
            dict.set_item("children", ch_dicts)?;
        }
        if let Some(ref ms) = self.matches {
            dict.set_item("matches", ms.clone_ref(py))?;
        } else if self.children_vec.is_empty() {
            dict.set_item("matches", py.None())?;
        }
        Ok(dict.unbind())
    }

    pub fn __repr__(&self) -> String {
        format!(
            "MatchResult(matched={}, name={:?}, children={})",
            self.matched,
            self.name,
            self.children_vec.len()
        )
    }
}
