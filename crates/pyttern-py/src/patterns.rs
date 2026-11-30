//! Direct PyO3 `#[pyclass]` bindings for `CompiledPattern`, `LeafPattern`, `CompositePattern`,
//! `AndPattern`, `OrPattern`, `NotPattern`, and `PatternCompiler`.

use std::fs;
use std::path::Path;
use std::sync::RwLock;

use pyo3::exceptions::{
    PyFileNotFoundError, PyNotADirectoryError, PyNotImplementedError, PyTypeError, PyValueError,
};
use pyo3::prelude::*;
use pyo3::types::{PyBool, PyDict, PyTuple};
use pyttern_core::language_processors::Languages;
use pyttern_core::pattern::composite::CompositeOp;
use pyttern_core::simulator::pda::Pda;
use pyttern_core::{
    CompiledPattern as CoreCompiledPattern, CompositePattern as CoreCompositePattern,
    PatternCompiler as CoreCompiler, PatternNode as CorePatternNode, Processor,
};
use serde_json::Value;

use crate::catalog::{language_to_py, parse_language_arg, SubPatternCatalog};
use crate::results::MatchResult;

fn py_type_name(obj: &Bound<'_, PyAny>) -> String {
    obj.get_type()
        .name()
        .map(|n| n.to_string())
        .unwrap_or_else(|_| "unknown".to_string())
}

pub fn is_pathlib_path(obj: &Bound<'_, PyAny>) -> PyResult<bool> {
    if let Ok(path_cls) = obj.py().import("pathlib").and_then(|m| m.getattr("Path")) {
        return obj.is_instance(&path_cls);
    }
    Ok(false)
}

/// Resolve a Python `str | Path` target into a code string (`TypeError` on invalid types).
pub fn read_target_code(target: &Bound<'_, PyAny>) -> PyResult<String> {
    if is_pathlib_path(target)? {
        let p_str = target.str()?.extract::<String>()?;
        return fs::read_to_string(Path::new(&p_str)).map_err(|e| {
            PyFileNotFoundError::new_err(format!("Failed to read target file {p_str}: {e}"))
        });
    }
    if let Ok(s) = target.extract::<String>() {
        if !s.contains('\n') {
            let p = Path::new(&s);
            if p.is_file() {
                return fs::read_to_string(p).map_err(|e| {
                    PyFileNotFoundError::new_err(format!("Failed to read target file {s}: {e}"))
                });
            }
        }
        return Ok(s);
    }
    Err(PyTypeError::new_err(format!(
        "Target must be a file path or code string, got {}",
        py_type_name(target)
    )))
}

pub fn path_or_str_arg(obj: &Bound<'_, PyAny>) -> PyResult<String> {
    if let Ok(s) = obj.extract::<String>() {
        return Ok(s);
    }
    if is_pathlib_path(obj)? {
        return obj.str()?.extract::<String>();
    }
    Err(PyTypeError::new_err(format!(
        "Unsupported path/source type: {}",
        py_type_name(obj)
    )))
}

/// Abstract/base compiled structural pattern (`#[pyclass(subclass, frozen)]`).
#[pyclass(subclass, frozen)]
#[derive(Debug)]
pub struct CompiledPattern {
    name_inner: RwLock<String>,
    language_inner: RwLock<Languages>,
}

impl CompiledPattern {
    pub fn with_values(name: impl Into<String>, language: Languages) -> Self {
        Self {
            name_inner: RwLock::new(name.into()),
            language_inner: RwLock::new(language),
        }
    }

    pub fn get_name(&self) -> String {
        self.name_inner
            .read()
            .map(|g| g.clone())
            .unwrap_or_default()
    }

    pub fn get_language_val(&self) -> Languages {
        self.language_inner
            .read()
            .map(|g| *g)
            .unwrap_or(Languages::Python)
    }
}

#[pymethods]
impl CompiledPattern {
    #[new]
    #[pyo3(signature = (*args, **kwargs))]
    pub fn new(args: &Bound<'_, PyTuple>, kwargs: Option<&Bound<'_, PyDict>>) -> PyResult<Self> {
        let mut resolved_name = "unnamed".to_string();
        if let Some(v) = kwargs.and_then(|kw| kw.get_item("name").ok().flatten()) {
            resolved_name = v.extract::<String>()?;
        } else if let Ok(v) = args.get_item(0) {
            if let Ok(s) = v.extract::<String>() {
                resolved_name = s;
            }
        }

        let mut resolved_lang = Languages::Python;
        if let Some(v) = kwargs.and_then(|kw| kw.get_item("language").ok().flatten()) {
            if !v.is_none() {
                resolved_lang = parse_language_arg(&v)?;
            }
        } else if let Ok(v) = args.get_item(1) {
            // Python subclasses (e.g., MockPattern(name, should_match)) pass extra args to __new__.
            if !v.is_none() && !v.is_instance_of::<PyBool>() {
                if let Ok(lang) = parse_language_arg(&v) {
                    resolved_lang = lang;
                }
            }
        }

        Ok(Self::with_values(resolved_name, resolved_lang))
    }

    #[pyo3(signature = (_target, _stop_at_first=None))]
    pub fn matches(
        &self,
        _target: &Bound<'_, PyAny>,
        _stop_at_first: Option<bool>,
    ) -> PyResult<Py<MatchResult>> {
        Err(PyNotImplementedError::new_err(
            "Subclasses of CompiledPattern must implement matches()",
        ))
    }

    #[pyo3(signature = (*_args, name=None, language=None, **_kwargs))]
    pub fn __init__(
        &self,
        _args: &Bound<'_, PyTuple>,
        name: Option<&str>,
        language: Option<&Bound<'_, PyAny>>,
        _kwargs: Option<&Bound<'_, PyDict>>,
    ) -> PyResult<()> {
        if let Some(n) = name {
            if let Ok(mut guard) = self.name_inner.write() {
                *guard = n.to_string();
            }
        }
        if let Some(l) = language {
            if !l.is_none() {
                let parsed = parse_language_arg(l)?;
                if let Ok(mut guard) = self.language_inner.write() {
                    *guard = parsed;
                }
            }
        }
        Ok(())
    }

    #[getter]
    pub fn name(&self) -> String {
        self.get_name()
    }

    #[getter]
    pub fn language(&self, py: Python<'_>) -> PyResult<PyObject> {
        language_to_py(py, self.get_language_val())
    }
}

/// Elementary compiled pattern wrapping a Rust Pushdown Automaton.
#[pyclass(extends=CompiledPattern, frozen)]
#[derive(Debug)]
pub struct LeafPattern {
    pub core: CoreCompiledPattern,
    #[pyo3(get)]
    pub catalog: Option<Py<SubPatternCatalog>>,
}

impl LeafPattern {
    pub fn from_core(
        py: Python<'_>,
        core: CoreCompiledPattern,
        catalog: Option<Py<SubPatternCatalog>>,
    ) -> PyResult<Py<LeafPattern>> {
        let base = CompiledPattern::with_values(core.name.clone(), core.processor.language());
        let init = PyClassInitializer::from(base).add_subclass(LeafPattern { core, catalog });
        Py::new(py, init)
    }
}

#[pymethods]
impl LeafPattern {
    #[getter]
    pub fn pda(&self, py: Python<'_>) -> PyResult<PyObject> {
        let val = Pda::map_to_swagger_json_value(&self.core.pdas);
        let main_val = val.get("__main__").unwrap_or(&val);
        let json_str =
            serde_json::to_string(main_val).map_err(|e| PyValueError::new_err(e.to_string()))?;
        let json_mod = py.import("json")?;
        Ok(json_mod.call_method1("loads", (json_str,))?.unbind())
    }

    pub fn to_pda_json(&self) -> PyResult<String> {
        self.core
            .main_pda()
            .to_json()
            .map_err(|e| PyValueError::new_err(e.to_string()))
    }

    pub fn to_swagger_pda_json(&self) -> PyResult<String> {
        serde_json::to_string(&Pda::map_to_swagger_json_value(&self.core.pdas))
            .map_err(|e| PyValueError::new_err(e.to_string()))
    }

    #[pyo3(signature = (target, stop_at_first=None))]
    pub fn matches(
        &self,
        py: Python<'_>,
        target: &Bound<'_, PyAny>,
        stop_at_first: Option<bool>,
    ) -> PyResult<Py<MatchResult>> {
        let code_str = read_target_code(target)?;
        let stop = stop_at_first.unwrap_or(false);
        let res = py
            .allow_threads(|| self.core.match_code(&code_str, stop))
            .map_err(PyValueError::new_err)?;
        MatchResult::from_core(py, res)
    }

    #[pyo3(signature = (codes, stop_at_first=None, parallel=true))]
    pub fn match_batch(
        &self,
        py: Python<'_>,
        codes: Vec<String>,
        stop_at_first: Option<bool>,
        parallel: bool,
    ) -> PyResult<Vec<Py<MatchResult>>> {
        let stop = stop_at_first.unwrap_or(false);
        let results = py
            .allow_threads(|| self.core.match_batch(&codes, stop, parallel))
            .map_err(PyValueError::new_err)?;
        results
            .into_iter()
            .map(|r| MatchResult::from_core(py, r))
            .collect()
    }

    pub fn __repr__(slf: PyRef<'_, Self>) -> String {
        let base = slf.as_super();
        format!(
            "LeafPattern(name={:?}, language={:?})",
            base.get_name(),
            base.get_language_val().as_str()
        )
    }
}

/// Base class for immutable composite patterns (`AndPattern`, `OrPattern`, `NotPattern`).
#[pyclass(extends=CompiledPattern, subclass, frozen)]
#[derive(Debug)]
pub struct CompositePattern {
    pub op: CompositeOp,
    pub children_vec: Vec<PyObject>,
    #[pyo3(get)]
    pub children: Py<PyTuple>,
    pub core_fast_path: Option<CoreCompositePattern>,
}

impl CompositePattern {
    fn build_from_py_children(
        py: Python<'_>,
        op: CompositeOp,
        children_objs: Vec<PyObject>,
        name: String,
        language: Option<Languages>,
    ) -> PyResult<PyClassInitializer<Self>> {
        let mut resolved_lang = language;
        let mut core_children: Option<Vec<CorePatternNode>> =
            Some(Vec::with_capacity(children_objs.len()));

        for obj in &children_objs {
            let bound = obj.bind(py);
            if resolved_lang.is_none() {
                if let Ok(cp) = bound.downcast::<CompiledPattern>() {
                    resolved_lang = Some(cp.borrow().get_language_val());
                }
            }
            if let Some(ref mut acc) = core_children {
                if let Ok(leaf) = bound.downcast::<LeafPattern>() {
                    acc.push(CorePatternNode::Leaf(leaf.borrow().core.clone()));
                } else if let Ok(comp) = bound.downcast::<CompositePattern>() {
                    if let Some(ref inner_comp) = comp.borrow().core_fast_path {
                        acc.push(CorePatternNode::Composite(inner_comp.clone()));
                    } else {
                        core_children = None;
                    }
                } else {
                    core_children = None;
                }
            }
        }

        let final_lang = resolved_lang.unwrap_or(Languages::Python);
        let core_fast_path = core_children.map(|ch| {
            let fallback_proc = if ch.is_empty() || language.is_some() {
                Some(Processor::for_language(final_lang, true))
            } else {
                None
            };
            CoreCompositePattern::new(op, ch, Some(name.clone()), fallback_proc)
        });
        let children_tuple = PyTuple::new(py, &children_objs)?.unbind();

        let base = CompiledPattern::with_values(name, final_lang);
        Ok(PyClassInitializer::from(base).add_subclass(Self {
            op,
            children_vec: children_objs,
            children: children_tuple,
            core_fast_path,
        }))
    }

    pub fn from_core(
        py: Python<'_>,
        core: CoreCompositePattern,
        catalog: Option<&Py<SubPatternCatalog>>,
    ) -> PyResult<PyObject> {
        let mut child_objs = Vec::with_capacity(core.children.len());
        for c in &core.children {
            match c {
                CorePatternNode::Leaf(leaf) => {
                    let py_leaf = LeafPattern::from_core(
                        py,
                        leaf.clone(),
                        catalog.map(|cat| cat.clone_ref(py)),
                    )?;
                    child_objs.push(py_leaf.into_any());
                }
                CorePatternNode::Composite(sub_comp) => {
                    child_objs.push(Self::from_core(py, sub_comp.clone(), catalog)?);
                }
            }
        }
        let lang = core
            .processor()
            .map(|p| p.language())
            .unwrap_or(Languages::Python);
        let op = core.op;
        let children_tuple = PyTuple::new(py, &child_objs)?.unbind();
        let base = CompiledPattern::with_values(core.name.clone(), lang);
        let comp = CompositePattern {
            op,
            children_vec: child_objs,
            children: children_tuple,
            core_fast_path: Some(core),
        };
        match op {
            CompositeOp::And => {
                let init = PyClassInitializer::from(base)
                    .add_subclass(comp)
                    .add_subclass(AndPattern);
                Ok(Py::new(py, init)?.into_any())
            }
            CompositeOp::Or => {
                let init = PyClassInitializer::from(base)
                    .add_subclass(comp)
                    .add_subclass(OrPattern);
                Ok(Py::new(py, init)?.into_any())
            }
            CompositeOp::Not => {
                let init = PyClassInitializer::from(base)
                    .add_subclass(comp)
                    .add_subclass(NotPattern);
                Ok(Py::new(py, init)?.into_any())
            }
        }
    }
}

#[pymethods]
impl CompositePattern {
    #[pyo3(signature = (target, stop_at_first=None))]
    pub fn matches(
        slf: PyRef<'_, Self>,
        py: Python<'_>,
        target: &Bound<'_, PyAny>,
        stop_at_first: Option<bool>,
    ) -> PyResult<Py<MatchResult>> {
        let name = slf.as_super().get_name();
        if let Some(ref core_comp) = slf.core_fast_path {
            let code_str = read_target_code(target)?;
            let res = py
                .allow_threads(|| core_comp.matches_code(&code_str, stop_at_first))
                .map_err(PyValueError::new_err)?;
            return MatchResult::from_core(py, res);
        }

        // Fallback for Python subclasses (e.g., MockPattern in unit tests): delegate cleanly per child.
        let op = slf.op;
        let stop = stop_at_first.unwrap_or(matches!(op, CompositeOp::Or));
        let stop_val = match stop_at_first {
            Some(b) => b.into_pyobject(py)?.to_owned().into_any(),
            None => py.None().into_bound(py),
        };
        let kwargs = PyDict::new(py);
        kwargs.set_item("stop_at_first", &stop_val)?;

        let mut child_results = Vec::with_capacity(slf.children_vec.len());
        let mut matched = matches!(op, CompositeOp::And | CompositeOp::Not);

        for ch in &slf.children_vec {
            let py_res = ch
                .bind(py)
                .call_method("matches", (target,), Some(&kwargs))?
                .extract::<Py<MatchResult>>()?;
            let c_matched = py_res.borrow(py).matched;
            child_results.push(py_res);
            match op {
                CompositeOp::And if !c_matched => {
                    matched = false;
                    if stop {
                        break;
                    }
                }
                CompositeOp::Or if c_matched => {
                    matched = true;
                    if stop {
                        break;
                    }
                }
                CompositeOp::Not if c_matched => {
                    matched = false;
                    if stop {
                        break;
                    }
                }
                _ => {}
            }
        }
        MatchResult::from_composite(py, name, matched, child_results)
    }

    pub fn __repr__(slf: PyRef<'_, Self>) -> String {
        let cls_name = match slf.op {
            CompositeOp::And => "AndPattern",
            CompositeOp::Or => "OrPattern",
            CompositeOp::Not => "NotPattern",
        };
        format!("{}(name={:?})", cls_name, slf.as_super().get_name())
    }
}

fn collect_children_arg(children: Option<&Bound<'_, PyAny>>) -> PyResult<Vec<PyObject>> {
    let mut out = Vec::new();
    if let Some(ch) = children {
        for item in ch.try_iter()? {
            out.push(item?.unbind());
        }
    }
    Ok(out)
}

fn init_list_composite<T: pyo3::PyClass<BaseType = CompositePattern>>(
    py: Python<'_>,
    op: CompositeOp,
    children: Option<&Bound<'_, PyAny>>,
    name: &str,
    language: Option<&Bound<'_, PyAny>>,
    leaf: T,
) -> PyResult<PyClassInitializer<T>> {
    let lang = match language {
        Some(l) => Some(parse_language_arg(l)?),
        None => None,
    };
    let objs = collect_children_arg(children)?;
    let parent_init =
        CompositePattern::build_from_py_children(py, op, objs, name.to_string(), lang)?;
    Ok(parent_init.add_subclass(leaf))
}

#[pyclass(extends=CompositePattern, frozen)]
#[derive(Debug)]
pub struct AndPattern;

#[pymethods]
impl AndPattern {
    #[new]
    #[pyo3(signature = (children=None, name="and", language=None))]
    pub fn new(
        py: Python<'_>,
        children: Option<&Bound<'_, PyAny>>,
        name: &str,
        language: Option<&Bound<'_, PyAny>>,
    ) -> PyResult<PyClassInitializer<Self>> {
        init_list_composite(py, CompositeOp::And, children, name, language, AndPattern)
    }
}

#[pyclass(extends=CompositePattern, frozen)]
#[derive(Debug)]
pub struct OrPattern;

#[pymethods]
impl OrPattern {
    #[new]
    #[pyo3(signature = (children=None, name="or", language=None))]
    pub fn new(
        py: Python<'_>,
        children: Option<&Bound<'_, PyAny>>,
        name: &str,
        language: Option<&Bound<'_, PyAny>>,
    ) -> PyResult<PyClassInitializer<Self>> {
        init_list_composite(py, CompositeOp::Or, children, name, language, OrPattern)
    }
}

#[pyclass(extends=CompositePattern, frozen)]
#[derive(Debug)]
pub struct NotPattern;

#[pymethods]
impl NotPattern {
    #[new]
    #[pyo3(signature = (child_or_children=None, name="not", language=None, *, child=None, children=None))]
    pub fn new(
        py: Python<'_>,
        child_or_children: Option<&Bound<'_, PyAny>>,
        name: &str,
        language: Option<&Bound<'_, PyAny>>,
        child: Option<&Bound<'_, PyAny>>,
        children: Option<&Bound<'_, PyAny>>,
    ) -> PyResult<PyClassInitializer<Self>> {
        let lang = match language {
            Some(l) => Some(parse_language_arg(l)?),
            None => None,
        };
        let objs = if let Some(c) = child {
            vec![c.clone().unbind()]
        } else if let Some(ch) = children {
            collect_children_arg(Some(ch))?
        } else if let Some(arg) = child_or_children {
            if arg.is_instance_of::<CompiledPattern>() {
                vec![arg.clone().unbind()]
            } else {
                collect_children_arg(Some(arg))?
            }
        } else {
            Vec::new()
        };
        let parent_init = CompositePattern::build_from_py_children(
            py,
            CompositeOp::Not,
            objs,
            name.to_string(),
            lang,
        )?;
        Ok(parent_init.add_subclass(NotPattern))
    }

    #[getter]
    pub fn child(slf: PyRef<'_, Self>, py: Python<'_>) -> Option<PyObject> {
        slf.as_super().children_vec.first().map(|c| c.clone_ref(py))
    }
}

/// High-level compiler exposing `compile_code`, `compile_file`, `compile_dir`, `compile_json`, `compile`.
#[pyclass]
#[derive(Debug)]
pub struct PatternCompiler {
    pub language_val: Languages,
    #[pyo3(get)]
    pub catalog: Py<SubPatternCatalog>,
    #[pyo3(get)]
    pub prune_type_annotations: bool,
}

impl PatternCompiler {
    fn core_compiler(&self, py: Python<'_>) -> CoreCompiler {
        let cat = self.catalog.borrow(py).inner.clone();
        CoreCompiler::with_language(self.language_val, self.prune_type_annotations, cat)
    }

    fn node_to_py(&self, py: Python<'_>, node: CorePatternNode) -> PyResult<PyObject> {
        match node {
            CorePatternNode::Leaf(leaf) => {
                Ok(LeafPattern::from_core(py, leaf, Some(self.catalog.clone_ref(py)))?.into_any())
            }
            CorePatternNode::Composite(comp) => {
                CompositePattern::from_core(py, comp, Some(&self.catalog))
            }
        }
    }
}

#[pymethods]
impl PatternCompiler {
    #[new]
    #[pyo3(signature = (language=None, catalog=None, prune_type_annotations=true))]
    pub fn new(
        py: Python<'_>,
        language: Option<&Bound<'_, PyAny>>,
        catalog: Option<Py<SubPatternCatalog>>,
        prune_type_annotations: bool,
    ) -> PyResult<Self> {
        let language_val = match language {
            Some(l) => parse_language_arg(l)?,
            None => Languages::Python,
        };
        let cat = match catalog {
            Some(c) => c,
            None => Py::new(py, SubPatternCatalog::new())?,
        };
        Ok(Self {
            language_val,
            catalog: cat,
            prune_type_annotations,
        })
    }

    #[getter]
    pub fn language(&self, py: Python<'_>) -> PyResult<PyObject> {
        language_to_py(py, self.language_val)
    }

    #[pyo3(signature = (code, name=None))]
    pub fn compile_code(
        &self,
        py: Python<'_>,
        code: &Bound<'_, PyAny>,
        name: Option<&str>,
    ) -> PyResult<Py<LeafPattern>> {
        let code_str = code.extract::<String>().map_err(|_| {
            let ty_name = code
                .get_type()
                .name()
                .map(|n| n.to_string())
                .unwrap_or_else(|_| "unknown".to_string());
            PyTypeError::new_err(format!("Pattern code must be a string, got {ty_name}"))
        })?;
        let mut compiler = self.core_compiler(py);
        let core = compiler
            .compile_code(&code_str, name)
            .map_err(PyValueError::new_err)?;
        LeafPattern::from_core(py, core, Some(self.catalog.clone_ref(py)))
    }

    #[pyo3(signature = (file_path, name=None))]
    pub fn compile_file(
        &self,
        py: Python<'_>,
        file_path: &Bound<'_, PyAny>,
        name: Option<&str>,
    ) -> PyResult<Py<LeafPattern>> {
        let p_str = path_or_str_arg(file_path)?;
        let p = Path::new(&p_str);
        if !p.is_file() {
            return Err(PyFileNotFoundError::new_err(format!(
                "Pattern file not found: {p_str}"
            )));
        }
        let mut compiler = self.core_compiler(py);
        let core = compiler
            .compile_file(p, name)
            .map_err(PyValueError::new_err)?;
        LeafPattern::from_core(py, core, Some(self.catalog.clone_ref(py)))
    }

    #[pyo3(signature = (path, op="and", name=None))]
    pub fn compile_dir(
        &self,
        py: Python<'_>,
        path: &Bound<'_, PyAny>,
        op: &str,
        name: Option<&str>,
    ) -> PyResult<PyObject> {
        let p_str = path_or_str_arg(path)?;
        let p = Path::new(&p_str);
        if !p.exists() {
            return Err(PyFileNotFoundError::new_err(format!(
                "Pattern directory not found: {p_str}"
            )));
        }
        if !p.is_dir() {
            return Err(PyNotADirectoryError::new_err(format!(
                "Path is not a directory: {p_str}"
            )));
        }
        let comp_op = CompositeOp::from_str_loose(op).map_err(PyValueError::new_err)?;
        let mut compiler = self.core_compiler(py);
        let core = compiler
            .compile_dir(p, comp_op, name)
            .map_err(PyValueError::new_err)?;
        CompositePattern::from_core(py, core, Some(&self.catalog))
    }

    #[pyo3(signature = (pattern_json, lang=None))]
    pub fn compile_json(
        &self,
        py: Python<'_>,
        pattern_json: &Bound<'_, PyAny>,
        lang: Option<&Bound<'_, PyAny>>,
    ) -> PyResult<PyObject> {
        let value: Value = if let Ok(s) = pattern_json.extract::<String>() {
            serde_json::from_str(&s)
                .map_err(|e| PyValueError::new_err(format!("Invalid JSON string: {e}")))?
        } else if pattern_json.is_instance_of::<pyo3::types::PyDict>() {
            let json_mod = py.import("json")?;
            let serialized = json_mod
                .call_method1("dumps", (pattern_json,))?
                .extract::<String>()?;
            serde_json::from_str(&serialized)
                .map_err(|e| PyValueError::new_err(format!("Invalid pattern JSON: {e}")))?
        } else {
            return Err(PyTypeError::new_err(format!(
                "Pattern JSON must be a dict or valid JSON string, got {}",
                py_type_name(pattern_json)
            )));
        };

        if !value.is_object() {
            return Err(PyTypeError::new_err(
                "Pattern JSON root must be a JSON object",
            ));
        }

        if let Some(l) = lang {
            let target_lang = parse_language_arg(l)?;
            let cat = self.catalog.borrow(py).inner.clone();
            let mut compiler =
                CoreCompiler::with_language(target_lang, self.prune_type_annotations, cat);
            let node = compiler
                .compile_json(&value)
                .map_err(PyValueError::new_err)?;
            return self.node_to_py(py, node);
        }

        let mut compiler = self.core_compiler(py);
        let node = compiler
            .compile_json(&value)
            .map_err(PyValueError::new_err)?;
        self.node_to_py(py, node)
    }

    #[pyo3(signature = (source, name=None))]
    pub fn compile(
        &self,
        py: Python<'_>,
        source: &Bound<'_, PyAny>,
        name: Option<&str>,
    ) -> PyResult<PyObject> {
        if source.is_instance_of::<pyo3::types::PyDict>() {
            return self.compile_json(py, source, None);
        }
        if is_pathlib_path(source)? {
            let p_str = source.str()?.extract::<String>()?;
            let p = Path::new(&p_str);
            if p.is_dir() {
                return self.compile_dir(py, source, "and", name);
            }
            return Ok(self.compile_file(py, source, name)?.into_any());
        }
        if let Ok(s) = source.extract::<String>() {
            let trimmed = s.trim();
            if (trimmed.starts_with('{') && trimmed.ends_with('}'))
                || (trimmed.starts_with('[') && trimmed.ends_with(']'))
            {
                if let Ok(parsed) = serde_json::from_str::<Value>(trimmed) {
                    if parsed.is_object() {
                        return self.compile_json(py, source, None);
                    }
                }
            }
            if !s.contains('\n') {
                let p = Path::new(&s);
                if p.is_dir() {
                    return self.compile_dir(py, source, "and", name);
                }
                if p.is_file() {
                    return Ok(self.compile_file(py, source, name)?.into_any());
                }
            }
            return Ok(self.compile_code(py, source, name)?.into_any());
        }
        Err(PyTypeError::new_err(format!(
            "Unsupported source type for compile: {}",
            py_type_name(source)
        )))
    }
}
