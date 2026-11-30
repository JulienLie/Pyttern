//! Direct PyO3 `#[pyclass]` bindings for `SubPatternCatalog` and `ParsedSubPatternInfo`.

use std::collections::BTreeMap;
use std::path::PathBuf;

use pyo3::exceptions::{PyNotImplementedError, PyValueError};
use pyo3::prelude::*;
use pyttern_core::language_processors::Languages;
use pyttern_core::subpattern::subpattern::SubPatternDef;
use pyttern_core::SubPatternCatalog as CoreCatalog;

/// Convert a Python `str` or `Languages` enum into `pyttern_core::Languages`.
pub fn parse_language_arg(arg: &Bound<'_, PyAny>) -> PyResult<Languages> {
    if let Ok(s) = arg.extract::<String>() {
        return Languages::parse_loose(&s)
            .map_err(|_| PyValueError::new_err(format!("Unsupported language: {s}")));
    }
    if let Ok(val_attr) = arg.getattr("value") {
        if let Ok(s) = val_attr.extract::<String>() {
            return Languages::parse_loose(&s)
                .map_err(|_| PyValueError::new_err(format!("Unsupported language: {s}")));
        }
    }
    Err(PyValueError::new_err(format!(
        "Unsupported language: {}",
        arg.repr().map(|r| r.to_string()).unwrap_or_default()
    )))
}

/// Convert `pyttern_core::Languages` into a Python `pyttern.language_processors.languages.Languages` enum value.
pub fn language_to_py(py: Python<'_>, lang: Languages) -> PyResult<PyObject> {
    let mod_lang = py.import("pyttern.language_processors.languages")?;
    let enum_cls = mod_lang.getattr("Languages")?;
    let instance = enum_cls.call1((lang.as_str(),))?;
    Ok(instance.unbind())
}

pub fn ensure_python_subpattern_lang(lang: Languages) -> PyResult<()> {
    if lang == Languages::Java {
        return Err(PyNotImplementedError::new_err(
            "Subpatterns are not yet supported for Java.",
        ));
    }
    Ok(())
}

/// Validate an optional subpattern `language` argument (currently rejecting Java).
pub fn check_opt_subpattern_lang(language: Option<&Bound<'_, PyAny>>) -> PyResult<()> {
    if let Some(l) = language {
        let lang = parse_language_arg(l)?;
        ensure_python_subpattern_lang(lang)?;
    }
    Ok(())
}

/// Lightweight parsed subpattern descriptor exposed to Python (`inspect_subpatterns`, `load_file`, `load_string`).
#[pyclass]
#[derive(Clone, Debug)]
pub struct ParsedSubPatternInfo {
    #[pyo3(get)]
    pub name: String,
    #[pyo3(get, name = "type")]
    pub kind: String,
    #[pyo3(get)]
    pub args_order: Vec<String>,
    #[pyo3(get)]
    pub body_var: Option<String>,
    #[pyo3(get)]
    pub code: String,
    #[pyo3(get)]
    pub transformations: BTreeMap<String, String>,
}

impl From<&SubPatternDef> for ParsedSubPatternInfo {
    fn from(d: &SubPatternDef) -> Self {
        let transformations = d
            .transformations
            .keys()
            .map(|k| (k.clone(), k.clone()))
            .collect();
        Self {
            name: d.name.clone(),
            kind: d.kind.as_str().to_string(),
            args_order: d.args_order.clone(),
            body_var: d.body_var.clone(),
            code: d.code.clone(),
            transformations,
        }
    }
}

#[pymethods]
impl ParsedSubPatternInfo {
    #[new]
    #[pyo3(signature = (name, r#type="AND", args_order=None, body_var=None, code="", transformations=None))]
    pub fn new(
        name: String,
        r#type: &str,
        args_order: Option<Vec<String>>,
        body_var: Option<String>,
        code: &str,
        transformations: Option<BTreeMap<String, String>>,
    ) -> Self {
        Self {
            name,
            kind: r#type.to_string(),
            args_order: args_order.unwrap_or_default(),
            body_var,
            code: code.to_string(),
            transformations: transformations.unwrap_or_default(),
        }
    }
}

/// Subpattern catalog directly backed by `pyttern_core::SubPatternCatalog`.
#[pyclass]
#[derive(Clone, Debug, Default)]
pub struct SubPatternCatalog {
    pub inner: CoreCatalog,
}

impl SubPatternCatalog {
    fn infos_for_names(&self, names: &[String]) -> Vec<ParsedSubPatternInfo> {
        names
            .iter()
            .filter_map(|name| self.inner.get(name).map(ParsedSubPatternInfo::from))
            .collect()
    }
}

#[pymethods]
impl SubPatternCatalog {
    #[new]
    pub fn new() -> Self {
        Self {
            inner: CoreCatalog::new(),
        }
    }

    #[pyo3(signature = (subpattern, r#override=true))]
    pub fn register(
        &mut self,
        subpattern: &Bound<'_, PyAny>,
        r#override: bool,
    ) -> PyResult<Vec<String>> {
        let code: String = subpattern
            .getattr("code")
            .and_then(|c| c.extract::<String>())
            .map_err(|_| PyValueError::new_err("Subpattern object must expose '.code'"))?;
        if code.is_empty() {
            return Err(PyValueError::new_err(
                "Subpattern object must expose non-empty '.code'",
            ));
        }
        self.inner
            .load_string(&code, r#override)
            .map_err(PyValueError::new_err)
    }

    #[pyo3(signature = (file_path, language=None, r#override=true))]
    pub fn load_file(
        &mut self,
        file_path: &Bound<'_, PyAny>,
        language: Option<&Bound<'_, PyAny>>,
        r#override: bool,
    ) -> PyResult<Vec<ParsedSubPatternInfo>> {
        check_opt_subpattern_lang(language)?;
        let path_str = file_path.str()?.extract::<String>()?;
        let path = PathBuf::from(&path_str);
        let names = self
            .inner
            .load_file(&path, r#override)
            .map_err(PyValueError::new_err)?;
        Ok(self.infos_for_names(&names))
    }

    #[pyo3(signature = (code, language=None, r#override=true))]
    pub fn load_string(
        &mut self,
        code: &str,
        language: Option<&Bound<'_, PyAny>>,
        r#override: bool,
    ) -> PyResult<Vec<ParsedSubPatternInfo>> {
        check_opt_subpattern_lang(language)?;
        let names = self
            .inner
            .load_string(code, r#override)
            .map_err(PyValueError::new_err)?;
        Ok(self.infos_for_names(&names))
    }

    pub fn remove(&mut self, name: &str) -> bool {
        self.inner.remove(name)
    }

    pub fn clear(&mut self) {
        self.inner.clear();
    }

    pub fn clear_cache(&self) {}

    pub fn names(&self) -> Vec<String> {
        self.inner.names()
    }

    pub fn keys(&self) -> Vec<String> {
        self.inner.names()
    }

    #[pyo3(signature = (name, default=None))]
    pub fn get(&self, py: Python<'_>, name: &str, default: Option<PyObject>) -> PyObject {
        if self.inner.get(name).is_some() {
            name.into_pyobject(py).unwrap().into_any().unbind()
        } else {
            default.unwrap_or_else(|| py.None())
        }
    }

    pub fn __contains__(&self, name: &Bound<'_, PyAny>) -> bool {
        if let Ok(s) = name.extract::<String>() {
            self.inner.get(&s).is_some()
        } else {
            false
        }
    }

    pub fn __len__(&self) -> usize {
        self.inner.names().len()
    }
}
