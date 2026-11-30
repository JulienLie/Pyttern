//! Language processors for parsing and preprocessing Python and Java source and patterns.

use std::collections::BTreeMap;
use std::fs;
use std::path::Path;

use crate::simulator::pda::Pda;
use crate::subpattern::catalog::SubPatternCatalog;
use crate::subpattern::subpattern::{SubPatternCallContext, SubPatternDef};
use crate::tree::TreeArena;

pub mod java_processor;
pub mod languages;
pub mod python_processor;
pub mod type_annotation_pruner;

pub use java_processor::JavaProcessor;
pub use languages::Languages;
pub use python_processor::PythonProcessor;
pub use type_annotation_pruner::TypeAnnotationPruner;

/// Shared abstraction implemented by language-specific processors (`PythonProcessor`, `JavaProcessor`).
pub trait LanguageProcessor: Send + Sync {
    fn language(&self) -> Languages;
    fn generate_tree_from_code(&self, code: &str) -> Result<TreeArena, String>;
    fn prune_tree(&self, arena: &mut TreeArena);
    fn create_pda(
        &self,
        pattern_tree: &TreeArena,
        catalog: &mut SubPatternCatalog,
    ) -> Result<BTreeMap<String, Pda>, String>;
    fn compile_subpattern(
        &self,
        subpattern: &SubPatternDef,
        context: &SubPatternCallContext,
        catalog: &mut SubPatternCatalog,
    ) -> Result<BTreeMap<String, Pda>, String>;

    fn generate_tree_from_file(&self, path: &Path) -> Result<TreeArena, String> {
        let content = fs::read_to_string(path)
            .map_err(|e| format!("Failed to read file {}: {e}", path.display()))?;
        self.generate_tree_from_code(&content)
    }

    fn get_language_extensions(&self) -> &'static [&'static str] {
        self.language().extensions()
    }
}

/// Cloneable dispatch wrapper around supported [`LanguageProcessor`] implementations.
#[derive(Clone, Debug)]
pub enum Processor {
    Python(PythonProcessor),
    Java(JavaProcessor),
}

impl Default for Processor {
    fn default() -> Self {
        Self::Python(PythonProcessor::default())
    }
}

impl Processor {
    pub fn for_language(language: Languages, prune_type_annotations: bool) -> Self {
        match language {
            Languages::Python => Self::Python(PythonProcessor::new(prune_type_annotations)),
            Languages::Java => Self::Java(JavaProcessor::new()),
        }
    }

    pub fn language(&self) -> Languages {
        match self {
            Self::Python(_) => Languages::Python,
            Self::Java(_) => Languages::Java,
        }
    }

    pub fn generate_tree_from_code(&self, code: &str) -> Result<TreeArena, String> {
        match self {
            Self::Python(p) => p.generate_tree_from_code(code),
            Self::Java(p) => p.generate_tree_from_code(code),
        }
    }

    pub fn generate_tree_from_file(&self, path: &Path) -> Result<TreeArena, String> {
        match self {
            Self::Python(p) => p.generate_tree_from_file(path),
            Self::Java(p) => p.generate_tree_from_file(path),
        }
    }

    pub fn prune_tree(&self, arena: &mut TreeArena) {
        match self {
            Self::Python(p) => p.prune_tree(arena),
            Self::Java(p) => p.prune_tree(arena),
        }
    }

    pub fn create_pda(
        &self,
        pattern_tree: &TreeArena,
        catalog: &mut SubPatternCatalog,
    ) -> Result<BTreeMap<String, Pda>, String> {
        match self {
            Self::Python(p) => p.create_pda(pattern_tree, catalog),
            Self::Java(p) => p.create_pda(pattern_tree, catalog),
        }
    }

    pub fn compile_subpattern(
        &self,
        subpattern: &SubPatternDef,
        context: &SubPatternCallContext,
        catalog: &mut SubPatternCatalog,
    ) -> Result<BTreeMap<String, Pda>, String> {
        match self {
            Self::Python(p) => p.compile_subpattern(subpattern, context, catalog),
            Self::Java(p) => p.compile_subpattern(subpattern, context, catalog),
        }
    }

    pub fn get_language_extensions(&self) -> &'static [&'static str] {
        self.language().extensions()
    }
}
