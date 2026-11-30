//! High-level match orchestrator mirroring `pyttern.main.PytternMatcher`.

use std::collections::BTreeMap;
use std::fs;
use std::path::Path;

use crate::editor_support::determine_language_from_path;
use crate::language_processors::{Languages, Processor};
use crate::pattern::compiler::PatternCompiler;
use crate::pattern::composite::PatternNode;
use crate::pattern::result::MatchResult;
use crate::subpattern::catalog::SubPatternCatalog;

/// Coordinates pattern compilation, target tree parsing, and PDA matching in Rust.
#[derive(Clone, Debug)]
pub struct PytternMatcher {
    pub match_details: bool,
    pub stop_at_first: bool,
    pub catalog: SubPatternCatalog,
    pub prune_type_annotations: bool,
}

impl Default for PytternMatcher {
    fn default() -> Self {
        Self::new(false, None, SubPatternCatalog::new(), true)
    }
}

impl PytternMatcher {
    pub fn new(
        match_details: bool,
        stop_at_first: Option<bool>,
        catalog: SubPatternCatalog,
        prune_type_annotations: bool,
    ) -> Self {
        let stop = if !match_details {
            true
        } else {
            stop_at_first.unwrap_or(false)
        };
        Self {
            match_details,
            stop_at_first: stop,
            catalog,
            prune_type_annotations,
        }
    }

    /// Match a pattern (file, directory, inline code, or JSON) against a target code file or string.
    pub fn match_target(
        &mut self,
        pattern: &str,
        code: &str,
        lang: Languages,
    ) -> Result<MatchResult, String> {
        let mut compiler =
            PatternCompiler::with_language(lang, self.prune_type_annotations, self.catalog.clone());
        let compiled = compiler.compile(pattern, None)?;
        let code_content = if !code.contains('\n') && Path::new(code).is_file() {
            fs::read_to_string(Path::new(code))
                .map_err(|e| format!("Failed to read code file {code}: {e}"))?
        } else {
            code.to_string()
        };
        compiled.matches_code(&code_content, Some(self.stop_at_first))
    }

    /// Single-pass O(M + N) matrix matching: compiles each pattern once and parses each code file once.
    pub fn match_file_matrix(
        &mut self,
        pattern_paths: &[String],
        code_paths: &[String],
    ) -> Result<BTreeMap<String, BTreeMap<String, MatchResult>>, String> {
        let mut compiled: Vec<(String, PatternNode)> = Vec::with_capacity(pattern_paths.len());
        for p in pattern_paths {
            let path = Path::new(p);
            let lang = determine_language_from_path(path)
                .or_else(|| {
                    code_paths
                        .iter()
                        .find_map(|c| determine_language_from_path(Path::new(c)))
                })
                .unwrap_or(Languages::Python);
            let mut compiler = PatternCompiler::with_language(
                lang,
                self.prune_type_annotations,
                self.catalog.clone(),
            );
            compiled.push((p.clone(), compiler.compile(p, None)?));
        }

        let mut results = BTreeMap::new();
        for c in code_paths {
            let c_path = Path::new(c);
            let Some(lang) = determine_language_from_path(c_path) else {
                continue;
            };
            let proc = Processor::for_language(lang, self.prune_type_annotations);
            let code_tree = proc.generate_tree_from_file(c_path)?;
            let mut row = BTreeMap::new();
            for (p_name, pat) in &compiled {
                let res = pat.matches_tree(&code_tree, Some(self.stop_at_first));
                row.insert(p_name.clone(), res);
            }
            results.insert(c.clone(), row);
        }
        Ok(results)
    }
}
