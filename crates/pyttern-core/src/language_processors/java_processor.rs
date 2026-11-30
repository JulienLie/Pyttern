//! Java language processor for parsing, pruning, and compiling Java source and Jattern patterns.
//!
//! Mirrors `pyttern.language_processors.java_processor.JavaProcessor`.

use std::collections::BTreeMap;
use std::fs;
use std::path::Path;

use crate::pytternfsm::{JavaToPda, JavaTreePruner};
use crate::simulator::pda::Pda;
use crate::subpattern::catalog::SubPatternCatalog;
use crate::subpattern::subpattern::{SubPatternCallContext, SubPatternDef};
use crate::tree::TreeArena;

use super::languages::Languages;
use super::LanguageProcessor;

/// Processor for Java source files and Jattern (`.jat`) patterns.
#[derive(Clone, Debug, Default)]
pub struct JavaProcessor;

impl JavaProcessor {
    pub fn new() -> Self {
        Self
    }

    pub fn generate_tree_from_code(&self, code: &str) -> Result<TreeArena, String> {
        let mut arena = TreeArena::parse_for_language(code, Languages::Java)?;
        self.prune_tree(&mut arena);
        Ok(arena)
    }

    pub fn generate_tree_from_file(&self, path: &Path) -> Result<TreeArena, String> {
        let content = fs::read_to_string(path)
            .map_err(|e| format!("Failed to read file {}: {e}", path.display()))?;
        self.generate_tree_from_code(&content)
    }

    pub fn prune_tree(&self, arena: &mut TreeArena) {
        JavaTreePruner::prune(arena);
    }

    pub fn create_pda(
        &self,
        pattern_tree: &TreeArena,
        _catalog: &mut SubPatternCatalog,
    ) -> Result<BTreeMap<String, Pda>, String> {
        JavaToPda::new().compile(pattern_tree)
    }

    pub fn compile_subpattern(
        &self,
        _subpattern: &SubPatternDef,
        _context: &SubPatternCallContext,
        _catalog: &mut SubPatternCatalog,
    ) -> Result<BTreeMap<String, Pda>, String> {
        Err("Subpatterns are not yet supported for Java.".to_string())
    }

    pub fn get_language_extensions(&self) -> &'static [&'static str] {
        Languages::Java.extensions()
    }
}

impl LanguageProcessor for JavaProcessor {
    fn language(&self) -> Languages {
        Languages::Java
    }

    fn generate_tree_from_code(&self, code: &str) -> Result<TreeArena, String> {
        JavaProcessor::generate_tree_from_code(self, code)
    }

    fn prune_tree(&self, arena: &mut TreeArena) {
        JavaProcessor::prune_tree(self, arena);
    }

    fn create_pda(
        &self,
        pattern_tree: &TreeArena,
        catalog: &mut SubPatternCatalog,
    ) -> Result<BTreeMap<String, Pda>, String> {
        JavaProcessor::create_pda(self, pattern_tree, catalog)
    }

    fn compile_subpattern(
        &self,
        subpattern: &SubPatternDef,
        context: &SubPatternCallContext,
        catalog: &mut SubPatternCatalog,
    ) -> Result<BTreeMap<String, Pda>, String> {
        JavaProcessor::compile_subpattern(self, subpattern, context, catalog)
    }
}
