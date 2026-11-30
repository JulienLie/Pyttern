//! Python language processor for parsing, pruning, and compiling Python patterns and code.
//!
//! Mirrors `pyttern.language_processors.python_processor.PythonProcessor`.

use std::collections::BTreeMap;
use std::fs;
use std::path::Path;

use crate::pytternfsm::{PythonToPda, TreePruner};
use crate::simulator::pda::Pda;
use crate::subpattern::catalog::SubPatternCatalog;
use crate::subpattern::subpattern::{
    prepare_transformation_tree, SubPatternCallContext, SubPatternDef,
};
use crate::tree::TreeArena;

use super::languages::Languages;
use super::type_annotation_pruner::TypeAnnotationPruner;
use super::LanguageProcessor;

/// Processor for Python source files and Pyttern patterns.
#[derive(Clone, Debug)]
pub struct PythonProcessor {
    pub prune_type_annotations: bool,
}

impl Default for PythonProcessor {
    fn default() -> Self {
        Self::new(true)
    }
}

impl PythonProcessor {
    pub fn new(prune_type_annotations: bool) -> Self {
        Self {
            prune_type_annotations,
        }
    }

    /// Parse Python or Pyttern code into a pruned [`TreeArena`].
    pub fn generate_tree_from_code(&self, code: &str) -> Result<TreeArena, String> {
        let normalized = format!("{}\n", code.trim());
        let mut arena = TreeArena::parse(&normalized)?;
        self.prune_tree(&mut arena);
        Ok(arena)
    }

    /// Parse a Python or Pyttern file into a pruned [`TreeArena`].
    pub fn generate_tree_from_file(&self, path: &Path) -> Result<TreeArena, String> {
        let content = fs::read_to_string(path)
            .map_err(|e| format!("Failed to read file {}: {e}", path.display()))?;
        self.generate_tree_from_code(&content)
    }

    /// Apply configured pruning passes (`TypeAnnotationPruner` + `TreePruner`).
    pub fn prune_tree(&self, arena: &mut TreeArena) {
        if self.prune_type_annotations {
            TypeAnnotationPruner::prune(arena);
        }
        TreePruner::prune(arena);
    }

    /// Compile a pattern [`TreeArena`] into a dictionary of PDAs (`"__main__"` + subpatterns).
    pub fn create_pda(
        &self,
        pattern_tree: &TreeArena,
        catalog: &mut SubPatternCatalog,
    ) -> Result<BTreeMap<String, Pda>, String> {
        PythonToPda::new(catalog, self.prune_type_annotations).compile(pattern_tree)
    }

    /// Compile all transformation branches of `subpattern` for a call-site `context`.
    pub fn compile_subpattern(
        &self,
        subpattern: &SubPatternDef,
        context: &SubPatternCallContext,
        catalog: &mut SubPatternCatalog,
    ) -> Result<BTreeMap<String, Pda>, String> {
        let mut compiled = BTreeMap::new();
        for (name, trans_arena) in &subpattern.transformations {
            let mut prepared = prepare_transformation_tree(subpattern, trans_arena, context)?;
            self.prune_tree(&mut prepared);
            let pda_map = PythonToPda::with_root_context(
                catalog,
                self.prune_type_annotations,
                context.is_statement_site,
            )
            .compile(&prepared)?;
            if let Some(main_pda) = pda_map.get("__main__").cloned() {
                compiled.insert(name.clone(), main_pda);
            }
        }
        Ok(compiled)
    }
}

impl LanguageProcessor for PythonProcessor {
    fn language(&self) -> Languages {
        Languages::Python
    }

    fn generate_tree_from_code(&self, code: &str) -> Result<TreeArena, String> {
        PythonProcessor::generate_tree_from_code(self, code)
    }

    fn prune_tree(&self, arena: &mut TreeArena) {
        PythonProcessor::prune_tree(self, arena);
    }

    fn create_pda(
        &self,
        pattern_tree: &TreeArena,
        catalog: &mut SubPatternCatalog,
    ) -> Result<BTreeMap<String, Pda>, String> {
        PythonProcessor::create_pda(self, pattern_tree, catalog)
    }

    fn compile_subpattern(
        &self,
        subpattern: &SubPatternDef,
        context: &SubPatternCallContext,
        catalog: &mut SubPatternCatalog,
    ) -> Result<BTreeMap<String, Pda>, String> {
        PythonProcessor::compile_subpattern(self, subpattern, context, catalog)
    }
}
