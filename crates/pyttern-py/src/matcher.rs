//! Direct PyO3 `#[pyclass]` binding for `PytternMatcher`.

use std::collections::HashMap;
use std::path::Path;

use pyo3::exceptions::{PyFileNotFoundError, PyValueError};
use pyo3::prelude::*;
use pyttern_core::{
    MatchResult as CoreMatchResult, PatternCompiler as CoreCompiler,
    PytternMatcher as CorePytternMatcher,
};

use crate::catalog::{parse_language_arg, SubPatternCatalog};
use crate::patterns::{is_pathlib_path, path_or_str_arg, read_target_code};
use crate::results::MatchResult;

fn format_match_output(
    py: Python<'_>,
    res: CoreMatchResult,
    match_details: bool,
) -> PyResult<PyObject> {
    if match_details {
        let matched = res.matched;
        let py_res = MatchResult::from_core(py, res)?;
        Ok((matched, py_res).into_pyobject(py)?.into_any().unbind())
    } else {
        Ok(res
            .matched
            .into_pyobject(py)?
            .to_owned()
            .into_any()
            .unbind())
    }
}

/// Rust-backed orchestrator mirroring `pyttern.PytternMatcher`.
#[pyclass]
#[derive(Debug)]
pub struct PytternMatcher {
    #[pyo3(get)]
    pub match_details: bool,
    #[pyo3(get)]
    pub stop_at_first: bool,
    #[pyo3(get)]
    pub catalog: Py<SubPatternCatalog>,
    #[pyo3(get)]
    pub prune_type_annotations: bool,
}

#[pymethods]
impl PytternMatcher {
    #[new]
    #[pyo3(signature = (match_details=false, stop_at_first=None, catalog=None, prune_type_annotations=true))]
    pub fn new(
        py: Python<'_>,
        match_details: bool,
        stop_at_first: Option<bool>,
        catalog: Option<Py<SubPatternCatalog>>,
        prune_type_annotations: bool,
    ) -> PyResult<Self> {
        let stop = if !match_details {
            true
        } else {
            stop_at_first.unwrap_or(false)
        };
        let cat = match catalog {
            Some(c) => c,
            None => Py::new(py, SubPatternCatalog::new())?,
        };
        Ok(Self {
            match_details,
            stop_at_first: stop,
            catalog: cat,
            prune_type_annotations,
        })
    }

    pub fn r#match(
        &self,
        py: Python<'_>,
        pattern_path: &Bound<'_, PyAny>,
        code_path: &Bound<'_, PyAny>,
        lang: &Bound<'_, PyAny>,
    ) -> PyResult<PyObject> {
        let l = parse_language_arg(lang)?;
        let pattern_src = path_or_str_arg(pattern_path)?;
        if is_pathlib_path(pattern_path)? && !Path::new(&pattern_src).exists() {
            return Err(PyFileNotFoundError::new_err(format!(
                "Pattern file not found: {pattern_src}"
            )));
        }
        let code_str = read_target_code(code_path)?;
        let cat = self.catalog.borrow(py).inner.clone();
        let prune = self.prune_type_annotations;
        let stop = self.stop_at_first;

        let res = py
            .allow_threads(|| -> Result<CoreMatchResult, String> {
                let mut compiler = CoreCompiler::with_language(l, prune, cat);
                let compiled = compiler.compile(&pattern_src, None)?;
                compiled.matches_code(&code_str, Some(stop))
            })
            .map_err(PyValueError::new_err)?;

        format_match_output(py, res, self.match_details)
    }

    pub fn match_wildcards(
        &self,
        py: Python<'_>,
        pattern_path: &Bound<'_, PyAny>,
        code_path: &Bound<'_, PyAny>,
    ) -> PyResult<HashMap<String, HashMap<String, PyObject>>> {
        let p_glob = path_or_str_arg(pattern_path)?;
        let c_glob = path_or_str_arg(code_path)?;

        let glob_mod = py.import("glob")?;
        let glob_fn = glob_mod.getattr("glob")?;
        let mut p_files: Vec<String> = glob_fn.call1((&p_glob,))?.extract()?;
        let mut c_files: Vec<String> = glob_fn.call1((&c_glob,))?.extract()?;
        p_files.sort();
        c_files.sort();

        // Filter to existing files in case glob returned dirs or symlinks cleanly
        p_files.retain(|s| Path::new(s).exists());
        c_files.retain(|s| Path::new(s).is_file());

        let cat = self.catalog.borrow(py).inner.clone();
        let match_details = self.match_details;
        let stop = self.stop_at_first;
        let prune = self.prune_type_annotations;

        let matrix = py
            .allow_threads(|| {
                let mut matcher = CorePytternMatcher::new(match_details, Some(stop), cat, prune);
                matcher.match_file_matrix(&p_files, &c_files)
            })
            .map_err(PyValueError::new_err)?;

        let mut py_out: HashMap<String, HashMap<String, PyObject>> =
            HashMap::with_capacity(matrix.len());
        for (c_name, row) in matrix {
            let mut py_row = HashMap::with_capacity(row.len());
            for (p_name, core_res) in row {
                let val = format_match_output(py, core_res, match_details)?;
                py_row.insert(p_name, val);
            }
            py_out.insert(c_name, py_row);
        }
        Ok(py_out)
    }
}
