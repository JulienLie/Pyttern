//! Compiled pattern executable wrapper with single-file and `rayon` parallel batch matching.
//!
//! Mirrors `pyttern.pattern.compiled.LeafPattern`.

use std::collections::BTreeMap;

use rayon::prelude::*;

use crate::language_processors::Processor;
use crate::pattern::result::MatchResult;
use crate::simulator::matcher::Matcher;
use crate::simulator::pda::Pda;
use crate::subpattern::catalog::SubPatternCatalog;
use crate::tree::TreeArena;

/// Compiled pattern backed by a Pushdown Automaton dictionary (`"__main__"` + subpatterns).
#[derive(Clone, Debug)]
pub struct CompiledPattern {
    pub name: String,
    pub pdas: BTreeMap<String, Pda>,
    pub catalog: SubPatternCatalog,
    pub processor: Processor,
}

impl CompiledPattern {
    pub fn main_pda(&self) -> &Pda {
        self.pdas
            .get("__main__")
            .expect("CompiledPattern always contains '__main__' PDA")
    }

    /// Match this compiled pattern against a pre-parsed [`TreeArena`].
    pub fn match_tree(&self, tree: &TreeArena, stop_at_first: bool) -> MatchResult {
        let match_set = Matcher::match_pda(
            self.main_pda(),
            tree,
            tree.root,
            stop_at_first,
            None,
            &self.catalog,
        );
        MatchResult::from_match_set(self.name.clone(), &match_set, tree)
    }

    /// Match this compiled pattern against a source code string.
    pub fn match_code(&self, code: &str, stop_at_first: bool) -> Result<MatchResult, String> {
        let tree = self.processor.generate_tree_from_code(code)?;
        Ok(self.match_tree(&tree, stop_at_first))
    }

    /// Match this compiled pattern across a batch of Python source strings (optionally in parallel).
    pub fn match_batch(
        &self,
        codes: &[String],
        stop_at_first: bool,
        parallel: bool,
    ) -> Result<Vec<MatchResult>, String> {
        if parallel {
            codes
                .par_iter()
                .map(|code| self.match_code(code, stop_at_first))
                .collect()
        } else {
            codes
                .iter()
                .map(|code| self.match_code(code, stop_at_first))
                .collect()
        }
    }
}
