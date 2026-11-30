//! Match result data structures mirroring `pyttern.pattern.result` and `match_set`.

use std::collections::BTreeMap;

use crate::simulator::configuration::Environment;
use crate::tree::{NodeId, TreeArena};

/// Lightweight CST node span returned in variable bindings.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct NodeSpan {
    pub kind: String,
    pub text: String,
    pub start_line: usize,
    pub start_col: usize,
    pub end_line: usize,
    pub end_col: usize,
}

impl NodeSpan {
    pub fn from_arena(arena: &TreeArena, node_id: NodeId) -> Self {
        let n = arena.node(node_id);
        Self {
            kind: n.kind.clone(),
            text: arena.text(node_id).to_string(),
            start_line: n.start_line,
            start_col: n.start_col,
            end_line: n.end_line,
            end_col: n.end_col,
        }
    }
}

/// Internal PDA simulation match trace.
#[derive(Clone, Debug)]
pub struct Match {
    pub n_step: usize,
    pub environment: Environment,
    pub history: Vec<(usize, NodeId)>,
}

impl Match {
    pub fn new(n_step: usize, environment: Environment, history: Vec<(usize, NodeId)>) -> Self {
        Self {
            n_step,
            environment,
            history,
        }
    }
}

/// Collection of matches recorded by [`crate::simulator::matcher::Matcher`].
#[derive(Clone, Debug, Default)]
pub struct MatchSet {
    pub matches: Vec<Match>,
}

impl MatchSet {
    pub fn new() -> Self {
        Self::default()
    }

    pub fn record(&mut self, m: Match) {
        self.matches.push(m);
    }

    pub fn count(&self) -> usize {
        self.matches.len()
    }
}

/// Materialized match with resolved variable binding spans.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct ResolvedMatch {
    pub n_step: usize,
    pub bindings: BTreeMap<String, Option<NodeSpan>>,
}

/// High-level match result returned by [`crate::pattern::compiled::CompiledPattern`] and [`crate::pattern::composite::CompositePattern`].
#[derive(Clone, Debug)]
pub struct MatchResult {
    pub matched: bool,
    pub name: String,
    pub matches: Vec<ResolvedMatch>,
    pub children: Vec<MatchResult>,
    pub is_composite: bool,
}

impl MatchResult {
    pub fn from_match_set(name: String, match_set: &MatchSet, tree: &TreeArena) -> Self {
        let matches = match_set
            .matches
            .iter()
            .map(|m| {
                let bindings = m
                    .environment
                    .mapping
                    .iter()
                    .map(|(k, v)| (k.clone(), v.map(|nid| NodeSpan::from_arena(tree, nid))))
                    .collect();
                ResolvedMatch {
                    n_step: m.n_step,
                    bindings,
                }
            })
            .collect();
        Self {
            matched: match_set.count() > 0,
            name,
            matches,
            children: Vec::new(),
            is_composite: false,
        }
    }

    pub fn composite(name: String, matched: bool, children: Vec<MatchResult>) -> Self {
        Self {
            matched,
            name,
            matches: Vec::new(),
            children,
            is_composite: true,
        }
    }

    pub fn leaf_results(&self) -> Vec<&MatchResult> {
        if self.children.is_empty() && !self.is_composite {
            return vec![self];
        }
        let mut out = Vec::new();
        for child in &self.children {
            out.extend(child.leaf_results());
        }
        out
    }

    pub fn count(&self) -> usize {
        if !self.is_composite {
            self.matches.len()
        } else {
            self.children.iter().map(|c| c.count()).sum()
        }
    }
}
