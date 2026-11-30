//! Alphabet definitions for Pushdown Automata (PDA) navigation and stack operations.

use serde::{Deserialize, Serialize};
use std::fmt;

/// Navigation directions in the Concrete Syntax Tree.
///
/// Matches `pyttern.simulator.pda.PDA_alphabets.NavigationAlphabet`.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub enum NavigationAlphabet {
    /// Move to the parent node (`P`).
    Parent,
    /// Move to the next right sibling node (`RS`).
    RightSibling,
    /// Move to the first child node (`LC`).
    LeftChild,
}

impl fmt::Display for NavigationAlphabet {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            NavigationAlphabet::Parent => write!(f, "P"),
            NavigationAlphabet::RightSibling => write!(f, "RS"),
            NavigationAlphabet::LeftChild => write!(f, "LC"),
        }
    }
}

/// Stack symbols used in the PDA stack `Γ`.
///
/// Matches `pyttern.simulator.pda.PDA_alphabets.StackAlphabet`.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub enum StackAlphabet {
    /// Empty stack operation symbol (`""`).
    Epsilon,
    /// Stack symbol marking a compound/containment body context (`"B"`).
    Body,
    /// Stack symbol marking an indentation/tree-descent level context (`"I"`).
    Indent,
}

impl StackAlphabet {
    pub fn as_str(self) -> &'static str {
        match self {
            StackAlphabet::Epsilon => "",
            StackAlphabet::Body => "B",
            StackAlphabet::Indent => "I",
        }
    }
}

impl fmt::Display for StackAlphabet {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(self.as_str())
    }
}

/// Helper to convert a slice of [`StackAlphabet`] symbols into its stack string representation.
pub fn stack_symbols_to_string(symbols: &[StackAlphabet]) -> String {
    let mut out = String::new();
    for s in symbols {
        out.push_str(s.as_str());
    }
    out
}
