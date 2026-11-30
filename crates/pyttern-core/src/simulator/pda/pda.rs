//! Pushdown Automaton (PDA) graph model and JSON serialization.

use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};

use super::alphabets::{stack_symbols_to_string, NavigationAlphabet};
use super::transition::{DepthBound, Transition, TransitionCondition};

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

    /// Serialize this PDA to the OpenAPI / web visualizer JSON structure (`PDAEncoder` compatible).
    pub fn to_swagger_json_value(&self) -> serde_json::Value {
        let states: Vec<usize> = (0..self.num_states).collect();
        let named_wildcards: Vec<&String> = self.named_wildcards.iter().collect();

        let mut transitions_map = serde_json::Map::new();
        for (q, list) in self.transitions.iter().enumerate() {
            let serialized: Vec<serde_json::Value> = list
                .iter()
                .map(|tr| {
                    let cond = match &tr.condition {
                        TransitionCondition::Node(nt) => {
                            let up_val = match nt.up {
                                DepthBound::Exact(u) => serde_json::json!(u),
                                DepthBound::Unbounded => serde_json::json!("∞"),
                            };
                            serde_json::json!({
                                "type": "NodeTransition",
                                "name": nt.name,
                                "down": nt.down,
                                "up": up_val,
                                "expected_text": nt.expected_text,
                            })
                        }
                        TransitionCondition::Named(nt) => serde_json::json!({
                            "type": "NamedTransition",
                            "name": nt.name,
                        }),
                        TransitionCondition::Call(ct) => serde_json::json!({
                            "type": "CallTransition",
                            "subpattern_name": ct.subpattern_name,
                            "args": ct.args,
                            "context_type": ct.context_type,
                            "call_id": ct.call_id,
                        }),
                    };
                    let moves: Vec<&'static str> = tr
                        .movements
                        .iter()
                        .map(|m| match m {
                            NavigationAlphabet::Parent => "PARENT",
                            NavigationAlphabet::RightSibling => "RIGHT_SIBLING",
                            NavigationAlphabet::LeftChild => "LEFT_CHILD",
                        })
                        .collect();
                    serde_json::json!({
                        "q": tr.q,
                        "alpha": stack_symbols_to_string(&tr.alpha),
                        "A": cond,
                        "t": moves,
                        "q_prime": tr.q_prime,
                        "beta": stack_symbols_to_string(&tr.beta),
                    })
                })
                .collect();
            transitions_map.insert(q.to_string(), serde_json::Value::Array(serialized));
        }

        serde_json::json!({
            "states": states,
            "named_wildcards": named_wildcards,
            "transitions": serde_json::Value::Object(transitions_map),
            "initial_state": self.initial_state,
            "final_states": self.final_state,
        })
    }

    /// Serialize a named map of PDAs (`{ "__main__": ..., ... }`) for the web API / visualizers.
    pub fn map_to_swagger_json_value(pdas: &BTreeMap<String, Pda>) -> serde_json::Value {
        let mut obj = serde_json::Map::new();
        for (name, pda) in pdas {
            obj.insert(name.clone(), pda.to_swagger_json_value());
        }
        serde_json::Value::Object(obj)
    }
}
