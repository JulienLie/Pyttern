//! Pushdown Automaton (PDA) graph model and JSON serialization.

use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;

use super::transition::Transition;

/// Pushdown Automaton `(Q, T, Γ, δ, q0, qf)` where `Q = 0..num_states`.
///
/// Mirrors `pyttern.simulator.pda.PDA.PDA`.
#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct Pda {
    pub num_states: usize,
    pub named_wildcards: BTreeSet<String>,
    /// Transitions indexed by source state `q`.
    pub transitions: Vec<Vec<Transition>>,
    pub initial_state: usize,
    pub final_state: usize,
}

impl Default for Pda {
    fn default() -> Self {
        Self::new()
    }
}

impl Pda {
    /// Create a PDA initialized with a single state `0`.
    pub fn new() -> Self {
        Self {
            num_states: 1,
            named_wildcards: BTreeSet::new(),
            transitions: vec![Vec::new()],
            initial_state: 0,
            final_state: 0,
        }
    }

    /// Create and register a new state in the automaton, returning its index.
    pub fn new_state(&mut self) -> usize {
        let id = self.num_states;
        self.num_states += 1;
        self.transitions.push(Vec::new());
        id
    }

    /// Return the highest state index currently in the PDA.
    pub fn last_state(&self) -> usize {
        self.num_states - 1
    }

    /// Add a transition originating from `transition.q`, avoiding exact duplicates.
    pub fn add_transition(&mut self, transition: Transition) {
        let q = transition.q;
        assert!(q < self.num_states, "State {q} not in the PDA");
        if !self.transitions[q].contains(&transition) {
            self.transitions[q].push(transition);
        }
    }

    /// Retrieve transitions originating from a specific state `q`.
    pub fn get_transitions(&self, state: usize) -> &[Transition] {
        &self.transitions[state]
    }

    /// Serialize this PDA to pretty-printed JSON.
    pub fn to_json(&self) -> Result<String, serde_json::Error> {
        serde_json::to_string_pretty(self)
    }
}
