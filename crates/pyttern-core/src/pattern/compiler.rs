//! Pattern compiler translating Pyttern pattern strings/files into [`CompiledPattern`].
//!
//! Mirrors `pyttern.pattern.compiler.PatternCompiler`.

use std::fs;
use std::path::Path;

use crate::language_processors::PythonProcessor;
use crate::pattern::compiled::CompiledPattern;
use crate::subpattern::catalog::SubPatternCatalog;

/// Compiles Pyttern pattern code/files into PDA-backed [`CompiledPattern`] objects.
#[derive(Clone, Debug)]
pub struct PatternCompiler {
    pub processor: PythonProcessor,
    pub catalog: SubPatternCatalog,
}

impl Default for PatternCompiler {
    fn default() -> Self {
        Self::new(true, SubPatternCatalog::new())
    }
}

impl PatternCompiler {
    pub fn new(prune_type_annotations: bool, catalog: SubPatternCatalog) -> Self {
        Self {
            processor: PythonProcessor::new(prune_type_annotations),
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
}
