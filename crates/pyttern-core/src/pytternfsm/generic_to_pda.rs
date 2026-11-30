//! Generic CST-to-Pushdown Automaton (PDA) compiler base.
//!
//! Mirrors `pyttern.pytternfsm.generic_to_pda.Generic_to_PDA` and sticks strictly to the
//! formal PDA model `(Q, T, Γ, δ, q0, qf)`:
//! - `NavigationAlphabet`: `Parent` (`P`), `RightSibling` (`RS`), `LeftChild` (`LC`)
//! - `StackAlphabet`: `Epsilon` (`""`), `Body` (`"B"`), `Indent` (`"I"`)
//! - Acceptance by reaching `pda.final_state`.

use std::collections::BTreeMap;

use crate::simulator::pda::alphabets::{NavigationAlphabet, StackAlphabet};
use crate::simulator::pda::transition::{
    DepthBound, NamedTransition, NodeTransition, Transition, TransitionCondition,
};
use crate::simulator::pda::Pda;
use crate::tree::{NodeId, TreeArena};

/// Generic compiler state shared by language-specific AST/CST-to-PDA visitors.
pub struct GenericToPda {
    pub pda: Pda,
    pub current_state: usize,
    pub depth: usize,
    pub move_to_b: Vec<usize>,
    pub dict_pda: BTreeMap<String, Pda>,
    pub restrict_stmt: bool,
    pub is_last_branch: bool,
    pub call_counter: usize,
}

impl Default for GenericToPda {
    fn default() -> Self {
        Self::new()
    }
}

impl GenericToPda {
    pub fn new() -> Self {
        Self {
            pda: Pda::new(),
            current_state: 0,
            depth: 0,
            move_to_b: Vec::new(),
            dict_pda: BTreeMap::new(),
            restrict_stmt: false,
            is_last_branch: true,
            call_counter: 0,
        }
    }

    pub fn next_call_id(&mut self) -> usize {
        self.call_counter += 1;
        self.call_counter
    }

    pub fn finalize(mut self) -> BTreeMap<String, Pda> {
        self.depth = 0;
        self.pda.final_state = self.current_state;
        self.dict_pda.insert("__main__".to_string(), self.pda);
        self.dict_pda
    }

    /// Return true if `node_id` is on the terminal branch of the pattern tree.
    pub fn is_last_node(&self) -> bool {
        self.is_last_branch
    }

    /// Emit upward / right-sibling transitions when finishing a leaf or wildcard node.
    ///
    /// Mirrors `Generic_to_PDA._add_up_transition`.
    pub fn add_up_transition(&mut self, label: Option<TransitionCondition>) -> usize {
        let cond = label.unwrap_or_else(|| TransitionCondition::Node(NodeTransition::any()));

        if self.is_last_node() {
            let q = self.current_state;
            self.pda.add_transition(Transition::new(
                q,
                Vec::new(),
                TransitionCondition::Node(NodeTransition::any()),
                vec![NavigationAlphabet::RightSibling],
                q,
                Vec::new(),
            ));

            let last_state = self.pda.new_state();
            self.pda.add_transition(Transition::new(
                q,
                Vec::new(),
                cond,
                Vec::new(),
                last_state,
                Vec::new(),
            ));
            self.current_state = last_state;
            return last_state;
        }

        if !self.move_to_b.is_empty() {
            return self.add_up_to_b_transition(cond);
        }

        self.add_up_default_transition(cond)
    }

    /// Emit standard parent ascent popping `I * depth` and moving `P * depth + [RS]`.
    pub fn add_up_default_transition(&mut self, cond: TransitionCondition) -> usize {
        let next_state = self.pda.new_state();
        let to_pop = vec![StackAlphabet::Indent; self.depth];
        let mut to_up = vec![NavigationAlphabet::Parent; self.depth];
        to_up.push(NavigationAlphabet::RightSibling);
        self.depth = 0;

        self.pda.add_transition(Transition::new(
            self.current_state,
            to_pop,
            cond,
            to_up,
            next_state,
            Vec::new(),
        ));
        self.current_state = next_state;
        next_state
    }

    /// Emit upward ascent popping `I*` until reaching `B`, popping `B`, plus depth-0 bypass.
    ///
    /// Mirrors `Generic_to_PDA._add_up_to_B_transition`.
    pub fn add_up_to_b_transition(&mut self, cond: TransitionCondition) -> usize {
        let saved_depth = self.move_to_b.pop().unwrap_or(0);
        self.depth = saved_depth;

        let q_before_end = self.current_state;

        let match_state = self.pda.new_state();
        self.pda.add_transition(Transition::new(
            self.current_state,
            Vec::new(),
            cond,
            Vec::new(),
            match_state,
            Vec::new(),
        ));
        self.current_state = match_state;

        self.pda.add_transition(Transition::new(
            self.current_state,
            vec![StackAlphabet::Indent],
            TransitionCondition::Node(NodeTransition::any()),
            vec![NavigationAlphabet::Parent],
            self.current_state,
            Vec::new(),
        ));

        let next_state = self.pda.new_state();
        self.pda.add_transition(Transition::new(
            self.current_state,
            vec![StackAlphabet::Body],
            TransitionCondition::Node(NodeTransition::any()),
            Vec::new(),
            next_state,
            Vec::new(),
        ));
        self.current_state = next_state;

        self.add_up_transition(None);
        let q_after = self.current_state;

        // Bypass transition for depth 0 (when `B` is already on top of stack).
        self.pda.add_transition(Transition::new(
            q_before_end,
            vec![StackAlphabet::Body],
            TransitionCondition::Node(NodeTransition::any()),
            Vec::new(),
            q_after,
            Vec::new(),
        ));

        match_state
    }

    /// Push `B` onto the stack and optionally emit full `RS` / `LC` exploration loops.
    ///
    /// Mirrors `Generic_to_PDA.add_body_transition`.
    pub fn add_body_transition(&mut self, allow_multiple_compound: bool) -> usize {
        let dummy_state = self.pda.new_state();
        self.pda.add_transition(Transition::new(
            self.current_state,
            Vec::new(),
            TransitionCondition::Node(NodeTransition::any()),
            Vec::new(),
            dummy_state,
            vec![StackAlphabet::Body],
        ));
        self.current_state = dummy_state;
        self.move_to_b.push(self.depth);

        if allow_multiple_compound {
            let next_state = self.pda.new_state();
            self.pda.add_transition(Transition::new(
                self.current_state,
                Vec::new(),
                TransitionCondition::Node(NodeTransition::any()),
                Vec::new(),
                next_state,
                Vec::new(),
            ));
            self.pda.add_transition(Transition::new(
                next_state,
                Vec::new(),
                TransitionCondition::Node(NodeTransition::any()),
                vec![NavigationAlphabet::RightSibling],
                next_state,
                Vec::new(),
            ));
            self.pda.add_transition(Transition::new(
                next_state,
                Vec::new(),
                TransitionCondition::Node(NodeTransition::any()),
                vec![NavigationAlphabet::LeftChild],
                self.current_state,
                vec![StackAlphabet::Indent],
            ));
            self.current_state = next_state;
        }

        dummy_state
    }

    /// Visit a leaf/terminal node and emit a `NodeTransition` matching its text or kind.
    pub fn visit_terminal(&mut self, arena: &TreeArena, node_id: NodeId) -> usize {
        let node = arena.node(node_id);
        let cond = if node.is_block_end {
            TransitionCondition::Node(NodeTransition::exact("BlockEnd", 0))
        } else if node.kind == "<EOF>" {
            TransitionCondition::Node(NodeTransition::exact("<EOF>", 1))
        } else if !node.is_named {
            TransitionCondition::Node(NodeTransition::exact(node.text.trim(), 1))
        } else if node.children.is_empty() {
            // Named leaf (e.g. `identifier`, `integer`, `pass_statement`, `true`):
            // match both CST kind and literal token text.
            TransitionCondition::Node(NodeTransition::with_text(&node.kind, node.text.trim(), 0))
        } else {
            TransitionCondition::Node(NodeTransition::exact(&node.kind, 0))
        };

        self.add_up_transition(Some(cond))
    }

    /// Visit a simple wildcard (`?`) or variable wildcard (`?var`).
    pub fn visit_simple_wildcard(&mut self) -> usize {
        self.add_up_transition(None)
    }

    pub fn visit_var_wildcard(&mut self, name: &str) -> usize {
        self.pda.named_wildcards.insert(name.to_string());
        self.add_up_transition(Some(TransitionCondition::Named(NamedTransition {
            name: name.to_string(),
        })))
    }

    pub fn visit_list_wildcard(&mut self) -> usize {
        let q = self.current_state;
        self.pda.add_transition(Transition::new(
            q,
            Vec::new(),
            TransitionCondition::Node(NodeTransition::any()),
            vec![NavigationAlphabet::RightSibling],
            q,
            Vec::new(),
        ));
        q
    }

    /// Compile `?{low, high}` with exact `low..=high` semantics (including `low == 0`).
    pub fn visit_number_wildcard(
        &mut self,
        low: usize,
        high: DepthBound,
        is_last_in_parent: bool,
    ) -> Result<usize, String> {
        if let DepthBound::Exact(h) = high {
            if low > h {
                return Err(format!(
                    "Invalid number wildcard bounds: low={low} > high={h}"
                ));
            }
        }

        if low == 0 {
            if high == DepthBound::Exact(0) {
                if is_last_in_parent {
                    return Ok(self.add_up_transition(None));
                }
                return Ok(self.current_state);
            }
            if high == DepthBound::Unbounded {
                return Ok(self.visit_list_wildcard());
            }
            if let DepthBound::Exact(h) = high {
                if is_last_in_parent {
                    // When sitting on the last sibling slot: either consume 0 extra (via `add_up_transition`
                    // directly? No: `h >= 1` means 1..=h siblings or 0 if bypassed before).
                    // Here `is_last_in_parent` means at least 1 sibling exists at current cursor if reached.
                    let done_state = self.pda.new_state();
                    self.pda.add_transition(Transition::new(
                        self.current_state,
                        Vec::new(),
                        TransitionCondition::Node(NodeTransition::any()),
                        Vec::new(),
                        done_state,
                        Vec::new(),
                    ));
                    let mut cur = self.current_state;
                    for _ in 1..h {
                        let nxt = self.pda.new_state();
                        self.pda.add_transition(Transition::new(
                            cur,
                            Vec::new(),
                            TransitionCondition::Node(NodeTransition::any()),
                            vec![NavigationAlphabet::RightSibling],
                            nxt,
                            Vec::new(),
                        ));
                        self.pda.add_transition(Transition::new(
                            nxt,
                            Vec::new(),
                            TransitionCondition::Node(NodeTransition::any()),
                            Vec::new(),
                            done_state,
                            Vec::new(),
                        ));
                        cur = nxt;
                    }
                    self.current_state = done_state;
                    return Ok(self.add_up_transition(None));
                } else {
                    // Followed by another sibling (e.g. `BlockEnd` or another statement):
                    // `0..=h` `RIGHT_SIBLING` transitions land on the sibling after `?{0,h}`.
                    let done_state = self.pda.new_state();
                    self.pda.add_transition(Transition::new(
                        self.current_state,
                        Vec::new(),
                        TransitionCondition::Node(NodeTransition::any()),
                        Vec::new(),
                        done_state,
                        Vec::new(),
                    ));
                    let mut cur = self.current_state;
                    for _ in 0..h {
                        let nxt = self.pda.new_state();
                        self.pda.add_transition(Transition::new(
                            cur,
                            Vec::new(),
                            TransitionCondition::Node(NodeTransition::any()),
                            vec![NavigationAlphabet::RightSibling],
                            nxt,
                            Vec::new(),
                        ));
                        self.pda.add_transition(Transition::new(
                            nxt,
                            Vec::new(),
                            TransitionCondition::Node(NodeTransition::any()),
                            Vec::new(),
                            done_state,
                            Vec::new(),
                        ));
                        cur = nxt;
                    }
                    self.current_state = done_state;
                    return Ok(done_state);
                }
            }
        }

        // `low >= 1`: advance `low - 1` mandatory siblings, optionally `0..(high - low)` more,
        // then consume the final item via `add_up_transition`.
        for _ in 1..low {
            let next_state = self.pda.new_state();
            self.pda.add_transition(Transition::new(
                self.current_state,
                Vec::new(),
                TransitionCondition::Node(NodeTransition::any()),
                vec![NavigationAlphabet::RightSibling],
                next_state,
                Vec::new(),
            ));
            self.current_state = next_state;
        }

        match high {
            DepthBound::Exact(h) if h <= low => Ok(self.add_up_transition(None)),
            DepthBound::Unbounded => {
                // `low` mandatory + unbounded extra siblings before ascending/next sibling
                self.visit_list_wildcard();
                Ok(self.add_up_transition(None))
            }
            DepthBound::Exact(h) => {
                let dummy_state = self.pda.new_state();
                self.pda.add_transition(Transition::new(
                    self.current_state,
                    Vec::new(),
                    TransitionCondition::Node(NodeTransition::any()),
                    Vec::new(),
                    dummy_state,
                    Vec::new(),
                ));

                for _ in low..h {
                    let next_state = self.pda.new_state();
                    self.pda.add_transition(Transition::new(
                        self.current_state,
                        Vec::new(),
                        TransitionCondition::Node(NodeTransition::any()),
                        vec![NavigationAlphabet::RightSibling],
                        next_state,
                        Vec::new(),
                    ));
                    self.pda.add_transition(Transition::new(
                        next_state,
                        Vec::new(),
                        TransitionCondition::Node(NodeTransition::any()),
                        Vec::new(),
                        dummy_state,
                        Vec::new(),
                    ));
                    self.current_state = next_state;
                }

                self.current_state = dummy_state;
                Ok(self.add_up_transition(None))
            }
        }
    }
}
