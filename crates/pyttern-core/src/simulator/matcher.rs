//! Core pattern matching execution engine simulating Pushdown Automata.
//!
//! Mirrors `pyttern.simulator.Matcher`.

use std::collections::BTreeMap;

use crate::pattern::result::{Match, MatchSet};
use crate::simulator::configuration::{Configuration, Environment};
use crate::simulator::pda::alphabets::{stack_symbols_to_string, NavigationAlphabet};
use crate::simulator::pda::transition::{CallTransition, NodeTransition, TransitionCondition};
use crate::simulator::pda::Pda;
use crate::simulator::subpatterns;
use crate::subpattern::catalog::SubPatternCatalog;
use crate::tree::{NodeId, TreeArena};

/// Pushdown Automaton execution engine for structural CST matching.
pub struct Matcher<'a> {
    pub pda: &'a Pda,
    pub tree: &'a TreeArena,
    pub parse_tree_root: NodeId,
    pub catalog: &'a SubPatternCatalog,
    pub configurations: Vec<Configuration>,
    pub match_set: MatchSet,
    pub n_step: usize,
}

impl<'a> Matcher<'a> {
    pub fn new(
        pda: &'a Pda,
        tree: &'a TreeArena,
        parse_tree_root: NodeId,
        catalog: &'a SubPatternCatalog,
    ) -> Self {
        Self {
            pda,
            tree,
            parse_tree_root,
            catalog,
            configurations: Vec::new(),
            match_set: MatchSet::new(),
            n_step: 0,
        }
    }

    /// Run PDA simulation starting at `parse_tree_root` and return all recorded matches.
    pub fn match_pda(
        pda: &Pda,
        tree: &TreeArena,
        parse_tree_root: NodeId,
        stop_at_first: bool,
        initial_bindings: Option<&Environment>,
        catalog: &SubPatternCatalog,
    ) -> MatchSet {
        let mut matcher = Matcher::new(pda, tree, parse_tree_root, catalog);
        matcher.start(initial_bindings);
        while !matcher.configurations.is_empty() {
            matcher.step();
            if stop_at_first && matcher.match_set.count() > 0 {
                break;
            }
        }
        matcher.match_set
    }

    pub fn start(&mut self, initial_bindings: Option<&Environment>) {
        let mut mapping: BTreeMap<String, Option<NodeId>> = self
            .pda
            .named_wildcards
            .iter()
            .map(|name| (name.clone(), None))
            .collect();
        if let Some(init) = initial_bindings {
            for (k, v) in &init.mapping {
                mapping.insert(k.clone(), *v);
            }
        }
        self.configurations.push(Configuration {
            state: self.pda.initial_state,
            node_id: self.parse_tree_root,
            stack: String::new(),
            environment: Environment::from_map(mapping),
            history: Vec::new(),
        });
    }

    pub fn step(&mut self) {
        let Some(current_config) = self.configurations.pop() else {
            return;
        };

        let current_fsm = current_config.state;
        let current_node = current_config.node_id;
        let stack = current_config.stack;
        let variables = current_config.environment;
        let history = current_config.history;

        for (t_idx, transition) in self.pda.get_transitions(current_fsm).iter().enumerate() {
            let alpha = stack_symbols_to_string(&transition.alpha);
            if !stack.ends_with(&alpha) {
                continue;
            }
            let mut new_stack = stack[..stack.len() - alpha.len()].to_string();
            let beta = stack_symbols_to_string(&transition.beta);

            let new_vars: Vec<(Environment, usize)> = match &transition.condition {
                TransitionCondition::Node(node_tr) => {
                    if !Self::match_node(self.tree, current_node, node_tr) {
                        continue;
                    }
                    vec![(variables.clone(), 0)]
                }
                TransitionCondition::Named(named_tr) => {
                    let var_name = &named_tr.name;
                    match variables.get(var_name) {
                        None => vec![(variables.bind(var_name, current_node), 0)],
                        Some(bound_id) => {
                            if self.tree.structurally_equal(bound_id, current_node) {
                                vec![(variables.clone(), 0)]
                            } else {
                                continue;
                            }
                        }
                    }
                }
                TransitionCondition::Call(call_tr) => {
                    let res = self.call_subpattern(call_tr, current_node, &variables);
                    if res.is_empty() {
                        continue;
                    }
                    res
                }
            };

            new_stack.push_str(&beta);
            let mut new_history = history.clone();
            new_history.push((t_idx, current_node));

            for (vars, skip) in new_vars {
                if transition.q_prime == self.pda.final_state {
                    self.match_set.record(Match::new(
                        self.n_step,
                        vars.clone(),
                        new_history.clone(),
                    ));
                }

                let curr = if skip > 0 {
                    match self.tree.skip_siblings(current_node, skip) {
                        Some(n) => n,
                        None => continue,
                    }
                } else {
                    current_node
                };

                let Some(next_node) = self.get_next_node(curr, &transition.movements) else {
                    continue;
                };

                self.configurations.push(Configuration {
                    state: transition.q_prime,
                    node_id: next_node,
                    stack: new_stack.clone(),
                    environment: vars,
                    history: new_history.clone(),
                });
            }
        }

        self.n_step += 1;
    }

    fn call_subpattern(
        &self,
        transition: &CallTransition,
        current_node: NodeId,
        bindings: &Environment,
    ) -> Vec<(Environment, usize)> {
        let Some(subp) = self.catalog.get(&transition.subpattern_name) else {
            return Vec::new();
        };

        subpatterns::call_subpattern(
            subp,
            self.tree,
            current_node,
            bindings,
            &transition.args,
            self.catalog,
            transition.context_type.as_deref(),
            transition.call_id,
        )
    }

    /// Navigate from `node_id` along `movements`, never escaping `self.parse_tree_root`.
    pub fn get_next_node(
        &self,
        node_id: NodeId,
        movements: &[NavigationAlphabet],
    ) -> Option<NodeId> {
        let mut curr = node_id;
        for dir in movements {
            curr = match dir {
                NavigationAlphabet::RightSibling => {
                    if curr == self.parse_tree_root {
                        return None;
                    }
                    self.tree.right_sibling(curr)?
                }
                NavigationAlphabet::LeftChild => self.tree.left_child(curr)?,
                NavigationAlphabet::Parent => {
                    if curr == self.parse_tree_root {
                        return None;
                    }
                    self.tree.parent(curr)?
                }
            };
        }
        Some(curr)
    }

    /// Evaluate whether `node_id` satisfies `cond`.
    pub fn match_node(tree: &TreeArena, node_id: NodeId, cond: &NodeTransition) -> bool {
        if cond.name.is_empty() {
            return true;
        }
        let n = tree.node(node_id);

        if let Some(expected_text) = &cond.expected_text {
            return n.kind == cond.name
                && n.children.is_empty()
                && n.text.trim() == expected_text.as_str();
        }

        if n.is_block_end {
            return cond.name == "BlockEnd" && cond.down == 0 && cond.up.satisfies_upper(0);
        }

        if n.kind == "<EOF>" {
            return cond.name == "<EOF>";
        }

        if !n.is_named {
            return n.text.trim() == cond.name;
        }

        let child_count = n.children.len();
        n.kind == cond.name && child_count >= cond.down && cond.up.satisfies_upper(child_count)
    }
}
