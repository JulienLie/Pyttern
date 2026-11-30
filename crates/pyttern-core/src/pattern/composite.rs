//! Composite pattern tree (`AND`, `OR`, `NOT`) mirroring `pyttern.pattern.composite`.

use rayon::prelude::*;

use crate::language_processors::{Languages, Processor};
use crate::pattern::compiled::CompiledPattern;
use crate::pattern::result::MatchResult;
use crate::tree::TreeArena;

/// Logical operator combining child patterns inside a [`CompositePattern`].
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum CompositeOp {
    And,
    Or,
    Not,
}

impl CompositeOp {
    pub fn as_str(&self) -> &'static str {
        match self {
            CompositeOp::And => "and",
            CompositeOp::Or => "or",
            CompositeOp::Not => "not",
        }
    }

    pub fn from_str_loose(s: &str) -> Result<Self, String> {
        match s.trim().to_ascii_lowercase().as_str() {
            "and" => Ok(CompositeOp::And),
            "or" => Ok(CompositeOp::Or),
            "not" => Ok(CompositeOp::Not),
            other => Err(format!("Unsupported logical operator: {other}")),
        }
    }
}

/// Recursive pattern AST node representing either a compiled leaf PDA or a logical composite.
#[derive(Clone, Debug)]
pub enum PatternNode {
    Leaf(CompiledPattern),
    Composite(CompositePattern),
}

impl PatternNode {
    pub fn name(&self) -> &str {
        match self {
            Self::Leaf(p) => &p.name,
            Self::Composite(c) => &c.name,
        }
    }

    pub fn processor(&self) -> Option<&Processor> {
        match self {
            Self::Leaf(p) => Some(&p.processor),
            Self::Composite(c) => c.processor(),
        }
    }

    /// Match this pattern node against a pre-parsed [`TreeArena`].
    pub fn matches_tree(&self, tree: &TreeArena, stop_at_first: Option<bool>) -> MatchResult {
        let stop = stop_at_first.unwrap_or(false);
        match self {
            Self::Leaf(p) => p.match_tree(tree, stop),
            Self::Composite(c) => c.matches_tree(tree, stop_at_first),
        }
    }

    /// Match this pattern node against a raw source string (parsing the target once).
    pub fn matches_code(
        &self,
        code: &str,
        stop_at_first: Option<bool>,
    ) -> Result<MatchResult, String> {
        let proc = self
            .processor()
            .cloned()
            .unwrap_or_else(|| Processor::for_language(Languages::Python, true));
        let tree = proc.generate_tree_from_code(code)?;
        Ok(self.matches_tree(&tree, stop_at_first))
    }

    /// Match this pattern node across a batch of source strings (optionally in parallel).
    pub fn match_batch(
        &self,
        codes: &[String],
        stop_at_first: Option<bool>,
        parallel: bool,
    ) -> Result<Vec<MatchResult>, String> {
        if parallel {
            codes
                .par_iter()
                .map(|c| self.matches_code(c, stop_at_first))
                .collect()
        } else {
            codes
                .iter()
                .map(|c| self.matches_code(c, stop_at_first))
                .collect()
        }
    }
}

/// Immutable composite pattern (`AND`, `OR`, `NOT`).
#[derive(Clone, Debug)]
pub struct CompositePattern {
    pub op: CompositeOp,
    pub name: String,
    pub children: Vec<PatternNode>,
    pub processor: Option<Processor>,
}

impl CompositePattern {
    pub fn new(
        op: CompositeOp,
        children: Vec<PatternNode>,
        name: Option<String>,
        processor: Option<Processor>,
    ) -> Self {
        let resolved_name = name.unwrap_or_else(|| op.as_str().to_string());
        Self {
            op,
            name: resolved_name,
            children,
            processor,
        }
    }

    pub fn processor(&self) -> Option<&Processor> {
        if let Some(ref p) = self.processor {
            return Some(p);
        }
        for child in &self.children {
            if let Some(p) = child.processor() {
                return Some(p);
            }
        }
        None
    }

    pub fn matches_tree(&self, tree: &TreeArena, stop_at_first: Option<bool>) -> MatchResult {
        match self.op {
            CompositeOp::And => {
                let stop = stop_at_first.unwrap_or(false);
                let mut child_results = Vec::new();
                let mut matched = true;
                for child in &self.children {
                    let res = child.matches_tree(tree, stop_at_first);
                    let child_matched = res.matched;
                    child_results.push(res);
                    if !child_matched {
                        matched = false;
                        if stop {
                            break;
                        }
                    }
                }
                MatchResult::composite(self.name.clone(), matched, child_results)
            }
            CompositeOp::Or => {
                let stop = stop_at_first.unwrap_or(true);
                let mut child_results = Vec::new();
                let mut matched = false;
                for child in &self.children {
                    let res = child.matches_tree(tree, stop_at_first);
                    let child_matched = res.matched;
                    child_results.push(res);
                    if child_matched {
                        matched = true;
                        if stop {
                            break;
                        }
                    }
                }
                MatchResult::composite(self.name.clone(), matched, child_results)
            }
            CompositeOp::Not => {
                let stop = stop_at_first.unwrap_or(false);
                let mut child_results = Vec::new();
                let mut any_matched = false;
                for child in &self.children {
                    let res = child.matches_tree(tree, stop_at_first);
                    let child_matched = res.matched;
                    child_results.push(res);
                    if child_matched {
                        any_matched = true;
                        if stop {
                            break;
                        }
                    }
                }
                MatchResult::composite(self.name.clone(), !any_matched, child_results)
            }
        }
    }

    pub fn matches_code(
        &self,
        code: &str,
        stop_at_first: Option<bool>,
    ) -> Result<MatchResult, String> {
        let proc = self
            .processor()
            .cloned()
            .unwrap_or_else(|| Processor::for_language(Languages::Python, true));
        let tree = proc.generate_tree_from_code(code)?;
        Ok(self.matches_tree(&tree, stop_at_first))
    }
}
