//! Data structures representing PDA transitions and their matching conditions.

use serde::{Deserialize, Serialize};

use super::alphabets::{NavigationAlphabet, StackAlphabet};

/// Upper bound on CST child counts for [`NodeTransition`].
#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub enum DepthBound {
    Exact(usize),
    Unbounded,
}

impl DepthBound {
    pub fn satisfies_upper(self, child_count: usize) -> bool {
        match self {
            DepthBound::Exact(max) => child_count <= max,
            DepthBound::Unbounded => true,
        }
    }
}

/// Condition that matches a CST node kind (or empty wildcard `""`) and child count bounds.
#[derive(Clone, Debug, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub struct NodeTransition {
    pub name: String,
    pub down: usize,
    pub up: DepthBound,
    /// Optional literal text required for named leaf nodes (e.g. `identifier`, `integer`).
    pub expected_text: Option<String>,
}

impl NodeTransition {
    pub fn new(name: impl Into<String>, down: usize, up: DepthBound) -> Self {
        Self {
            name: name.into(),
            down,
            up,
            expected_text: None,
        }
    }

    pub fn with_text(name: impl Into<String>, text: impl Into<String>, count: usize) -> Self {
        Self {
            name: name.into(),
            down: count,
            up: DepthBound::Exact(count),
            expected_text: Some(text.into()),
        }
    }

    pub fn any() -> Self {
        Self {
            name: String::new(),
            down: 1,
            up: DepthBound::Exact(1),
            expected_text: None,
        }
    }

    pub fn exact(name: impl Into<String>, count: usize) -> Self {
        Self {
            name: name.into(),
            down: count,
            up: DepthBound::Exact(count),
            expected_text: None,
        }
    }
}

/// Condition representing a named wildcard variable match (`?var`).
#[derive(Clone, Debug, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub struct NamedTransition {
    pub name: String,
}

/// Condition representing a call to a subpattern (`?$Name(args)`).
#[derive(Clone, Debug, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub struct CallTransition {
    pub subpattern_name: String,
    pub args: Vec<String>,
    pub context_type: Option<String>,
    pub call_id: Option<usize>,
}

/// Input symbol / condition `A` evaluated during a PDA transition.
#[derive(Clone, Debug, PartialEq, Eq, Hash, Serialize, Deserialize)]
#[serde(tag = "type")]
pub enum TransitionCondition {
    Node(NodeTransition),
    Named(NamedTransition),
    Call(CallTransition),
}

/// A transition 6-tuple `(q, alpha, A, t, q_prime, beta)` in the PDA `δ`.
///
/// - `q`: Source state index.
/// - `alpha`: Stack suffix expected/popped.
/// - `condition`: Transition condition `A` (`Node`, `Named`, or `Call`).
/// - `movements`: Sequence of tree navigation moves `t` (`LC`, `RS`, `P`).
/// - `q_prime`: Target state index.
/// - `beta`: Stack symbols pushed onto the stack.
#[derive(Clone, Debug, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub struct Transition {
    pub q: usize,
    pub alpha: Vec<StackAlphabet>,
    pub condition: TransitionCondition,
    pub movements: Vec<NavigationAlphabet>,
    pub q_prime: usize,
    pub beta: Vec<StackAlphabet>,
}

impl Transition {
    pub fn new(
        q: usize,
        alpha: Vec<StackAlphabet>,
        condition: TransitionCondition,
        movements: Vec<NavigationAlphabet>,
        q_prime: usize,
        beta: Vec<StackAlphabet>,
    ) -> Self {
        Self {
            q,
            alpha,
            condition,
            movements,
            q_prime,
            beta,
        }
    }
}
