//! Environment and simulation configuration representation.
//!
//! Mirrors `pyttern.simulator.configuration`.

use std::collections::BTreeMap;

use crate::tree::{NodeId, TreeArena};

/// Immutable mapping of wildcard variable names to bound target CST node IDs (`None` if unbound).
#[derive(Clone, Debug, PartialEq, Eq, Hash, PartialOrd, Ord)]
pub struct Environment {
    pub mapping: BTreeMap<String, Option<NodeId>>,
}

impl Environment {
    /// Create an empty environment with no bindings.
    pub fn empty() -> Self {
        Self {
            mapping: BTreeMap::new(),
        }
    }

    /// Create an environment from an existing map.
    pub fn from_map(mapping: BTreeMap<String, Option<NodeId>>) -> Self {
        Self { mapping }
    }

    /// Return a new environment with `key` bound to `node_id`.
    pub fn bind(&self, key: impl Into<String>, node_id: NodeId) -> Self {
        let mut next = self.mapping.clone();
        next.insert(key.into(), Some(node_id));
        Self { mapping: next }
    }

    /// Retrieve the bound node ID for `key`, if bound.
    pub fn get(&self, key: &str) -> Option<NodeId> {
        self.mapping.get(key).and_then(|v| *v)
    }

    /// Merge two environments against `tree`, checking structural equivalence on shared keys.
    ///
    /// Returns `None` if a variable is bound to non-equivalent subtrees in `self` and `other`.
    pub fn merge(&self, other: &Environment, tree: &TreeArena) -> Option<Environment> {
        if self.mapping.is_empty() {
            return Some(other.clone());
        }
        if other.mapping.is_empty() {
            return Some(self.clone());
        }

        for (key, val) in &self.mapping {
            if let (Some(v1), Some(Some(v2))) = (val, other.mapping.get(key)) {
                if v1 != v2 && !tree.structurally_equal(*v1, *v2) {
                    return None;
                }
            }
        }

        let mut merged = self.mapping.clone();
        for (key, val) in &other.mapping {
            if let Some(v2) = val {
                merged.entry(key.clone()).or_insert(Some(*v2));
                if merged.get(key).and_then(|x| *x).is_none() {
                    merged.insert(key.clone(), Some(*v2));
                }
            } else {
                merged.entry(key.clone()).or_insert(None);
            }
        }

        Some(Environment { mapping: merged })
    }
}

/// Active simulation configuration in the PDA worklist.
#[derive(Clone, Debug)]
pub struct Configuration {
    pub state: usize,
    pub node_id: NodeId,
    pub stack: String,
    pub environment: Environment,
    /// Match history of `(state_or_transition_index, node_id)` steps.
    pub history: Vec<(usize, NodeId)>,
}
