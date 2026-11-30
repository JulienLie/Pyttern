//! Subpattern catalog and compiled transformation cache.
//!
//! Mirrors `pyttern.subpattern.catalog.SubPatternCatalog`.

use std::collections::BTreeMap;
use std::path::Path;

use crate::language_processors::PythonProcessor;
use crate::simulator::pda::Pda;

use super::parser::{parse_subpatterns_from_file, parse_subpatterns_from_str};
use super::subpattern::{SubPatternCallContext, SubPatternDef};

/// Cache key `(subpattern_name, context_kind, call_id_for_body_calls)`.
type CacheKey = (String, String, Option<usize>);

/// Explicit catalog and compilation cache for `.myt` subpattern definitions.
#[derive(Clone, Debug, Default)]
pub struct SubPatternCatalog {
    subpatterns: BTreeMap<String, SubPatternDef>,
    compiled_cache: BTreeMap<CacheKey, BTreeMap<String, Pda>>,
}

impl SubPatternCatalog {
    pub fn new() -> Self {
        Self::default()
    }

    pub fn register(
        &mut self,
        subpattern: SubPatternDef,
        override_existing: bool,
    ) -> Result<(), String> {
        if !override_existing && self.subpatterns.contains_key(&subpattern.name) {
            return Err(format!(
                "Subpattern '{}' is already registered in this catalog.",
                subpattern.name
            ));
        }
        self.subpatterns.insert(subpattern.name.clone(), subpattern);
        Ok(())
    }

    pub fn load_string(
        &mut self,
        code: &str,
        override_existing: bool,
    ) -> Result<Vec<String>, String> {
        let parsed = parse_subpatterns_from_str(code)?;
        let mut names = Vec::with_capacity(parsed.len());
        for sp in parsed {
            let name = sp.name.clone();
            self.register(sp, override_existing)?;
            names.push(name);
        }
        Ok(names)
    }

    pub fn load_file(
        &mut self,
        path: &Path,
        override_existing: bool,
    ) -> Result<Vec<String>, String> {
        let parsed = parse_subpatterns_from_file(path)?;
        let mut names = Vec::with_capacity(parsed.len());
        for sp in parsed {
            let name = sp.name.clone();
            self.register(sp, override_existing)?;
            names.push(name);
        }
        Ok(names)
    }

    pub fn get(&self, name: &str) -> Option<&SubPatternDef> {
        self.subpatterns.get(name)
    }

    pub fn names(&self) -> Vec<String> {
        self.subpatterns.keys().cloned().collect()
    }

    pub fn definitions(&self) -> impl Iterator<Item = &SubPatternDef> {
        self.subpatterns.values()
    }

    pub fn remove(&mut self, name: &str) -> bool {
        let removed = self.subpatterns.remove(name).is_some();
        if removed {
            self.compiled_cache
                .retain(|(sp_name, _, _), _| sp_name != name);
        }
        removed
    }

    pub fn clear(&mut self) {
        self.subpatterns.clear();
        self.compiled_cache.clear();
    }

    pub fn get_compiled(
        &self,
        name: &str,
        context_kind: &str,
        call_id: Option<usize>,
    ) -> Option<&BTreeMap<String, Pda>> {
        if let Some(cid) = call_id {
            let key = (name.to_string(), context_kind.to_string(), Some(cid));
            if let Some(res) = self.compiled_cache.get(&key) {
                return Some(res);
            }
        }
        let key = (name.to_string(), context_kind.to_string(), None);
        self.compiled_cache.get(&key)
    }

    /// Retrieve or compile all transformation PDAs for `name` under `context`.
    pub fn get_or_compile(
        &mut self,
        name: &str,
        context: &SubPatternCallContext,
        processor: &PythonProcessor,
    ) -> Result<BTreeMap<String, Pda>, String> {
        let subp = self.subpatterns.get(name).cloned().ok_or_else(|| {
            format!(
                "Subpattern '{}' not found in catalog. Available: {:?}",
                name,
                self.names()
            )
        })?;

        let cache_call_id = if subp.body_var.is_some() {
            context.call_id
        } else {
            None
        };
        let key = (
            name.to_string(),
            context.ast_ctx_kind.clone(),
            cache_call_id,
        );
        if let Some(cached) = self.compiled_cache.get(&key) {
            return Ok(cached.clone());
        }

        let compiled = processor.compile_subpattern(&subp, context, self)?;
        self.compiled_cache.insert(key, compiled.clone());
        Ok(compiled)
    }

    /// Fallback lookup when context kind differs slightly between compile time and runtime.
    pub fn find_any_compiled(&self, name: &str) -> Option<&BTreeMap<String, Pda>> {
        self.compiled_cache
            .iter()
            .find(|((k_name, _, _), _)| k_name == name)
            .map(|(_, v)| v)
    }
}
