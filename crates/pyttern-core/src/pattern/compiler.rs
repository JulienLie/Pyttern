//! Pattern compiler translating Pyttern pattern strings/files into [`CompiledPattern`].
//!
//! Mirrors `pyttern.pattern.compiler.PatternCompiler`.

use std::fs;
use std::path::Path;

use serde_json::Value;

use crate::language_processors::{Languages, Processor};
use crate::pattern::compiled::CompiledPattern;
use crate::pattern::composite::{CompositeOp, CompositePattern, PatternNode};
use crate::subpattern::catalog::SubPatternCatalog;

/// Compiles Pyttern/Jattern pattern code/files into PDA-backed [`CompiledPattern`] objects.
#[derive(Clone, Debug)]
pub struct PatternCompiler {
    pub processor: Processor,
    pub catalog: SubPatternCatalog,
}

impl Default for PatternCompiler {
    fn default() -> Self {
        Self::new(true, SubPatternCatalog::new())
    }
}

impl PatternCompiler {
    pub fn new(prune_type_annotations: bool, catalog: SubPatternCatalog) -> Self {
        Self::with_language(Languages::Python, prune_type_annotations, catalog)
    }

    pub fn with_language(
        language: Languages,
        prune_type_annotations: bool,
        catalog: SubPatternCatalog,
    ) -> Self {
        Self {
            processor: Processor::for_language(language, prune_type_annotations),
            catalog,
        }
    }

    pub fn compile_code(
        &mut self,
        code: &str,
        name: Option<&str>,
    ) -> Result<CompiledPattern, String> {
        let tree = self.processor.generate_tree_from_code(code)?;
        let pdas = self.processor.create_pda(&tree, &mut self.catalog)?;
        Ok(CompiledPattern {
            name: name.unwrap_or("unnamed").to_string(),
            pdas,
            catalog: self.catalog.clone(),
            processor: self.processor.clone(),
        })
    }

    pub fn compile_file(
        &mut self,
        path: &Path,
        name: Option<&str>,
    ) -> Result<CompiledPattern, String> {
        let content = fs::read_to_string(path)
            .map_err(|e| format!("Failed to read pattern file {}: {e}", path.display()))?;
        let default_name = path
            .file_name()
            .and_then(|n| n.to_str())
            .unwrap_or("unnamed");
        self.compile_code(&content, Some(name.unwrap_or(default_name)))
    }

    /// Recursively compile a directory of patterns (`and`/`or`/`not` subdirectories).
    pub fn compile_dir(
        &mut self,
        path: &Path,
        op: CompositeOp,
        name: Option<&str>,
    ) -> Result<CompositePattern, String> {
        if !path.exists() {
            return Err(format!("Pattern directory not found: {}", path.display()));
        }
        if !path.is_dir() {
            return Err(format!("Path is not a directory: {}", path.display()));
        }

        let pattern_name = name.unwrap_or_else(|| op.as_str()).to_string();
        let exts = self.processor.get_language_extensions();

        let mut entries: Vec<_> = fs::read_dir(path)
            .map_err(|e| format!("Failed to read directory {}: {e}", path.display()))?
            .filter_map(|e| e.ok())
            .collect();
        entries.sort_by_key(|e| e.file_name());

        let mut children = Vec::new();
        for entry in entries {
            let fname_os = entry.file_name();
            let fname = fname_os.to_string_lossy();
            if fname.starts_with('.') || fname == "__pycache__" {
                continue;
            }
            let item_path = entry.path();
            if item_path.is_dir() {
                let sub_op = match fname.to_ascii_lowercase().as_str() {
                    "or" => CompositeOp::Or,
                    "not" => CompositeOp::Not,
                    _ => CompositeOp::And,
                };
                let sub = self.compile_dir(&item_path, sub_op, None)?;
                children.push(PatternNode::Composite(sub));
            } else if item_path.is_file() {
                let ext = item_path
                    .extension()
                    .and_then(|s| s.to_str())
                    .map(|s| s.to_ascii_lowercase())
                    .unwrap_or_default();
                if exts.contains(&ext.as_str()) {
                    let leaf = self.compile_file(&item_path, None)?;
                    children.push(PatternNode::Leaf(leaf));
                }
            }
        }

        Ok(CompositePattern::new(
            op,
            children,
            Some(pattern_name),
            Some(self.processor.clone()),
        ))
    }

    /// Recursively compile a nested JSON `PatternTree` / compound pattern definition.
    pub fn compile_json(&mut self, value: &Value) -> Result<PatternNode, String> {
        let obj = value
            .as_object()
            .ok_or_else(|| "Pattern JSON node must be a JSON object".to_string())?;

        if let Some(children_val) = obj.get("children") {
            let children_arr = children_val
                .as_array()
                .ok_or_else(|| "'children' in pattern JSON must be an array".to_string())?;
            let raw_name = obj.get("name").and_then(|v| v.as_str()).unwrap_or("and");
            let op = match raw_name.trim().to_ascii_lowercase().as_str() {
                "or" => CompositeOp::Or,
                "not" => CompositeOp::Not,
                _ => CompositeOp::And,
            };
            let mut children = Vec::with_capacity(children_arr.len());
            for child in children_arr {
                children.push(self.compile_json(child)?);
            }
            return Ok(PatternNode::Composite(CompositePattern::new(
                op,
                children,
                Some(raw_name.to_string()),
                Some(self.processor.clone()),
            )));
        }

        let name = obj
            .get("filename")
            .or_else(|| obj.get("name"))
            .and_then(|v| v.as_str())
            .unwrap_or("unnamed");

        if let Some(code) = obj
            .get("code")
            .or_else(|| obj.get("pattern"))
            .and_then(|v| v.as_str())
        {
            Ok(PatternNode::Leaf(self.compile_code(code, Some(name))?))
        } else if let Some(file_path) = obj
            .get("file")
            .or_else(|| obj.get("path"))
            .and_then(|v| v.as_str())
        {
            Ok(PatternNode::Leaf(
                self.compile_file(Path::new(file_path), Some(name))?,
            ))
        } else {
            Err(format!(
                "Leaf pattern JSON must contain 'code', 'pattern', 'file', or 'path': {value}"
            ))
        }
    }

    /// Polymorphic compile from path (file or directory) or inline pattern/JSON string.
    pub fn compile(&mut self, source: &str, name: Option<&str>) -> Result<PatternNode, String> {
        let trimmed = source.trim();
        if (trimmed.starts_with('{') && trimmed.ends_with('}'))
            || (trimmed.starts_with('[') && trimmed.ends_with(']'))
        {
            if let Ok(parsed) = serde_json::from_str::<Value>(trimmed) {
                if parsed.is_object() {
                    return self.compile_json(&parsed);
                }
            }
        }
        if !source.contains('\n') {
            let p = Path::new(source);
            if p.is_dir() {
                return Ok(PatternNode::Composite(self.compile_dir(
                    p,
                    CompositeOp::And,
                    name,
                )?));
            }
            if p.is_file() {
                return Ok(PatternNode::Leaf(self.compile_file(p, name)?));
            }
        }
        Ok(PatternNode::Leaf(self.compile_code(source, name)?))
    }
}
