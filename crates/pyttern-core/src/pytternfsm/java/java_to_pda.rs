//! Java pattern-to-PDA compiler translating `tree-sitter-jattern` CSTs into PDAs.
//!
//! Mirrors `pyttern.pytternfsm.java.java_to_pda.Java_to_PDA`.

use std::collections::BTreeMap;

use crate::simulator::pda::alphabets::{NavigationAlphabet, StackAlphabet};
use crate::simulator::pda::transition::{
    DepthBound, NodeTransition, Transition, TransitionCondition,
};
use crate::simulator::pda::Pda;
use crate::tree::{NodeId, TreeArena};

use super::super::generic_to_pda::GenericToPda;

/// Java compound statement kinds whose headers wrap a `block` / `switch_block`.
const JAVA_COMPOUND_STATEMENTS: &[&str] = &[
    "if_statement",
    "for_statement",
    "enhanced_for_statement",
    "while_statement",
    "do_statement",
    "try_statement",
    "try_with_resources_statement",
    "switch_expression",
    "synchronized_statement",
    "labeled_statement",
];

/// Intermediate clause/container kinds inside Java compound statements.
const JAVA_COMPOUND_CLAUSES: &[&str] = &[
    "catch_clause",
    "finally_clause",
    "switch_block",
    "switch_rule",
];

/// Compiles a pruned `tree-sitter-jattern` CST into `{ "__main__": Pda }`.
pub struct JavaToPda {
    pub core: GenericToPda,
}

impl Default for JavaToPda {
    fn default() -> Self {
        Self::new()
    }
}

impl JavaToPda {
    pub fn new() -> Self {
        Self {
            core: GenericToPda::new(),
        }
    }

    /// Compile `arena` starting at `arena.root` into `{ "__main__": Pda }`.
    pub fn compile(mut self, arena: &TreeArena) -> Result<BTreeMap<String, Pda>, String> {
        self.visit_node(arena, arena.root)?;
        Ok(self.core.finalize())
    }

    /// True when `variable_declarator` has a wildcard `name` and omits `dimensions`,
    /// matching scalar or array-suffixed declarators (`x` or `x[]`) per `Java_to_PDA`.
    fn is_wildcard_declarator_without_dims(arena: &TreeArena, node_id: NodeId) -> bool {
        let node = arena.node(node_id);
        if node.kind != "variable_declarator" {
            return false;
        }
        let has_dims = node
            .children
            .iter()
            .any(|&cid| arena.node(cid).kind == "dimensions");
        let has_wildcard_name = node.children.first().is_some_and(|&cid| {
            matches!(
                arena.node(cid).kind.as_str(),
                "simple_wildcard" | "var_wildcard"
            )
        });
        !has_dims && has_wildcard_name
    }

    /// Compute `(down, up)` child count bounds for a non-terminal Java CST node.
    pub fn define_boundaries(arena: &TreeArena, node_id: NodeId) -> (usize, DepthBound) {
        let node = arena.node(node_id);
        match node.kind.as_str() {
            "program" | "class_body" | "interface_body" | "record_body" | "enum_body" | "block"
            | "constructor_body" => (0, DepthBound::Unbounded),
            _ => {
                let mut down = 0usize;
                let mut up = DepthBound::Exact(0);
                for &cid in &node.children {
                    let ckind = arena.node(cid).kind.as_str();
                    if ckind == "multiple_wildcard" {
                        up = DepthBound::Unbounded;
                        continue;
                    }
                    if ckind == "number_wildcard" {
                        let (min_n, max_n) =
                            GenericToPda::parse_number_bounds(arena.text(cid), '(', ')');
                        down += min_n;
                        up = match (up, max_n) {
                            (DepthBound::Unbounded, _) | (_, DepthBound::Unbounded) => {
                                DepthBound::Unbounded
                            }
                            (DepthBound::Exact(a), DepthBound::Exact(b)) => {
                                DepthBound::Exact(a + b)
                            }
                        };
                        continue;
                    }
                    down += 1;
                    if let DepthBound::Exact(u) = up {
                        up = DepthBound::Exact(u + 1);
                    }
                }
                if Self::is_wildcard_declarator_without_dims(arena, node_id) {
                    up = DepthBound::Unbounded;
                }
                (down, up)
            }
        }
    }

    fn visit_node(&mut self, arena: &TreeArena, node_id: NodeId) -> Result<usize, String> {
        let node = arena.node(node_id);

        if node.is_block_end {
            let q = self.core.current_state;
            self.core.pda.add_transition(Transition::new(
                q,
                Vec::new(),
                TransitionCondition::Node(NodeTransition::any()),
                vec![NavigationAlphabet::RightSibling],
                q,
                Vec::new(),
            ));
            return Ok(self.core.visit_terminal(arena, node_id));
        }

        match node.kind.as_str() {
            "simple_wildcard" => {
                self.core.emit_skippable_stmt_loop_if_needed(arena, node_id);
                Ok(self.core.visit_simple_wildcard())
            }
            "var_wildcard" => {
                self.core.emit_skippable_stmt_loop_if_needed(arena, node_id);
                let raw = arena.text(node_id).trim();
                let name = raw.strip_prefix('#').unwrap_or(raw).trim();
                Ok(self.core.visit_var_wildcard(name))
            }
            "multiple_wildcard" => Ok(self.visit_multiple_wildcard(arena, node_id)),
            "number_wildcard" => {
                self.core.emit_skippable_stmt_loop_if_needed(arena, node_id);
                let (low, high) = GenericToPda::parse_number_bounds(arena.text(node_id), '(', ')');
                let is_last = arena
                    .parent(node_id)
                    .is_some_and(|pid| arena.node(pid).children.last() == Some(&node_id));
                self.core.visit_number_wildcard(low, high, is_last)
            }
            "contains_wildcard" => {
                self.core.emit_skippable_stmt_loop_if_needed(arena, node_id);
                self.visit_contains_wildcard(arena, node_id)
            }
            "compound_wildcard" => self.visit_compound_wildcard(arena, node_id),
            "multiple_compound_wildcard" => self.visit_multiple_compound_wildcard(arena, node_id),
            "formal_parameters"
            | "argument_list"
            | "array_initializer"
            | "element_value_array_initializer"
            | "block"
            | "constructor_body"
            | "class_body"
            | "interface_body"
            | "record_body"
            | "enum_body" => self.visit_list_container(arena, node_id),
            _ => self.visit_children(arena, node_id),
        }
    }

    fn visit_list_container(
        &mut self,
        arena: &TreeArena,
        node_id: NodeId,
    ) -> Result<usize, String> {
        if let Some(res) = self
            .core
            .visit_zero_or_more_container(arena, node_id, '(', ')')
        {
            return res;
        }
        self.visit_children(arena, node_id)
    }

    fn visit_children(&mut self, arena: &TreeArena, node_id: NodeId) -> Result<usize, String> {
        let node = arena.node(node_id);
        if node.children.is_empty() {
            if arena.is_stmt(node_id) {
                self.core.emit_skippable_stmt_loop_if_needed(arena, node_id);
            }
            return Ok(self.core.visit_terminal(arena, node_id));
        }

        let mut children = node.children.clone();
        let (down, up) = Self::define_boundaries(arena, node_id);

        while children.len() > 1
            && GenericToPda::is_trailing_skippable_wildcard(
                arena,
                *children.last().unwrap(),
                '(',
                ')',
            )
        {
            children.pop();
        }

        self.core.emit_skippable_stmt_loop_if_needed(arena, node_id);

        let next_state = self.core.pda.new_state();
        self.core.pda.add_transition(Transition::new(
            self.core.current_state,
            Vec::new(),
            TransitionCondition::Node(NodeTransition::new(&node.kind, down, up)),
            vec![NavigationAlphabet::LeftChild],
            next_state,
            vec![StackAlphabet::Indent],
        ));
        self.core.current_state = next_state;

        let saved_is_last = self.core.is_last_branch;
        self.core.is_last_branch = false;
        let saved_move_to_b = std::mem::take(&mut self.core.move_to_b);
        let saved_depth = self.core.depth;
        self.core.depth = 0;

        let wildcard_declarator = Self::is_wildcard_declarator_without_dims(arena, node_id);
        let count = children.len();
        for (i, &cid) in children.iter().enumerate() {
            if i == count - 1 {
                self.core.depth = saved_depth + 1;
                self.core.move_to_b = saved_move_to_b.clone();
                self.core.is_last_branch = saved_is_last;
            }
            self.visit_node(arena, cid)?;
            if i == 0 && wildcard_declarator && count > 1 {
                let q = self.core.current_state;
                self.core.pda.add_transition(Transition::new(
                    q,
                    Vec::new(),
                    TransitionCondition::Node(NodeTransition::new(
                        "dimensions",
                        0,
                        DepthBound::Unbounded,
                    )),
                    vec![NavigationAlphabet::RightSibling],
                    q,
                    Vec::new(),
                ));
            }
        }

        Ok(next_state)
    }

    fn visit_multiple_wildcard(&mut self, arena: &TreeArena, node_id: NodeId) -> usize {
        if let Some(parent_id) = arena.parent(node_id) {
            let parent = arena.node(parent_id);
            if matches!(
                parent.kind.as_str(),
                "program" | "block" | "constructor_body" | "class_body" | "interface_body"
            ) {
                return self.core.current_state;
            }
        }
        self.core.visit_list_wildcard()
    }

    fn visit_contains_wildcard(
        &mut self,
        arena: &TreeArena,
        node_id: NodeId,
    ) -> Result<usize, String> {
        self.core.add_body_transition(true);
        let inner_id = arena
            .node(node_id)
            .children
            .iter()
            .copied()
            .find(|&cid| arena.node(cid).is_named)
            .ok_or_else(|| "Empty contains_wildcard".to_string())?;
        self.visit_node(arena, inner_id)
    }

    /// Compile `#{ ... }` and bounded `#(m, n) { ... }` Java compound wildcards.
    fn visit_compound_wildcard(
        &mut self,
        arena: &TreeArena,
        node_id: NodeId,
    ) -> Result<usize, String> {
        let node = arena.node(node_id);
        let block_id = node
            .children
            .iter()
            .copied()
            .find(|&cid| arena.node(cid).kind == "block")
            .ok_or_else(|| "Missing block body in Java compound_wildcard".to_string())?;

        let bounds = node
            .children
            .iter()
            .copied()
            .find(|&cid| arena.node(cid).kind == "wildcard_number")
            .map(|cid| GenericToPda::parse_number_bounds(arena.text(cid), '(', ')'));

        let (min, max) = bounds.unwrap_or((1, DepthBound::Exact(1)));
        if let DepthBound::Exact(m) = max {
            if min > m {
                return Err(format!(
                    "Invalid Java compound_wildcard bounds: {min} > {m}"
                ));
            }
        }

        self.core.emit_skippable_stmt_loop_if_needed(arena, node_id);

        let dummy_state = self.core.add_body_transition(false);
        let after_block_enter = self.core.pda.new_state();

        // Depth-0 bypass when `min == 0`
        if min == 0 {
            self.core.pda.add_transition(Transition::new(
                dummy_state,
                vec![StackAlphabet::Body],
                TransitionCondition::Node(NodeTransition::any()),
                Vec::new(),
                after_block_enter,
                vec![StackAlphabet::Body],
            ));
        }

        let finite_levels = match max {
            DepthBound::Exact(m) => m,
            DepthBound::Unbounded => min.max(1),
        };

        let mut lvl_state = dummy_state;
        for level in 1..=finite_levels {
            let header_scan = self.core.pda.new_state();
            // Path A: Bare `{ ... }` block directly at the current statement slot.
            if level >= min {
                self.core.pda.add_transition(Transition::new(
                    lvl_state,
                    Vec::new(),
                    TransitionCondition::Node(NodeTransition::new(
                        "block",
                        1,
                        DepthBound::Unbounded,
                    )),
                    vec![NavigationAlphabet::LeftChild],
                    after_block_enter,
                    vec![StackAlphabet::Indent],
                ));
            }
            // Path B: Compound statements (`if`, `for`, `while`, `do`, `try`, `switch`, `synchronized`, `labeled`).
            for &stmt_kind in JAVA_COMPOUND_STATEMENTS {
                self.core.pda.add_transition(Transition::new(
                    lvl_state,
                    Vec::new(),
                    TransitionCondition::Node(NodeTransition::new(
                        stmt_kind,
                        1,
                        DepthBound::Unbounded,
                    )),
                    vec![NavigationAlphabet::LeftChild],
                    header_scan,
                    vec![StackAlphabet::Indent],
                ));
            }
            self.core.pda.add_transition(Transition::new(
                header_scan,
                Vec::new(),
                TransitionCondition::Node(NodeTransition::any()),
                vec![NavigationAlphabet::RightSibling],
                header_scan,
                Vec::new(),
            ));
            for &clause in JAVA_COMPOUND_CLAUSES {
                self.core.pda.add_transition(Transition::new(
                    header_scan,
                    Vec::new(),
                    TransitionCondition::Node(NodeTransition::new(
                        clause,
                        1,
                        DepthBound::Unbounded,
                    )),
                    vec![NavigationAlphabet::LeftChild],
                    header_scan,
                    vec![StackAlphabet::Indent],
                ));
            }

            if level >= min {
                for body_kind in ["block", "switch_block_statement_group"] {
                    self.core.pda.add_transition(Transition::new(
                        header_scan,
                        Vec::new(),
                        TransitionCondition::Node(NodeTransition::new(
                            body_kind,
                            1,
                            DepthBound::Unbounded,
                        )),
                        vec![NavigationAlphabet::LeftChild],
                        after_block_enter,
                        vec![StackAlphabet::Indent],
                    ));
                }
            }

            if level < finite_levels || max == DepthBound::Unbounded {
                let next_lvl = self.core.pda.new_state();
                for body_kind in ["block", "switch_block_statement_group"] {
                    self.core.pda.add_transition(Transition::new(
                        header_scan,
                        Vec::new(),
                        TransitionCondition::Node(NodeTransition::new(
                            body_kind,
                            1,
                            DepthBound::Unbounded,
                        )),
                        vec![NavigationAlphabet::LeftChild],
                        next_lvl,
                        vec![StackAlphabet::Indent],
                    ));
                }
                self.core.pda.add_transition(Transition::new(
                    next_lvl,
                    Vec::new(),
                    TransitionCondition::Node(NodeTransition::any()),
                    vec![NavigationAlphabet::RightSibling],
                    next_lvl,
                    Vec::new(),
                ));
                lvl_state = next_lvl;
            }
        }

        if max == DepthBound::Unbounded {
            let explore = self.core.pda.new_state();
            self.core.pda.add_transition(Transition::new(
                lvl_state,
                Vec::new(),
                TransitionCondition::Node(NodeTransition::any()),
                Vec::new(),
                explore,
                Vec::new(),
            ));
            self.core.pda.add_transition(Transition::new(
                explore,
                Vec::new(),
                TransitionCondition::Node(NodeTransition::any()),
                vec![NavigationAlphabet::RightSibling],
                explore,
                Vec::new(),
            ));
            self.core.pda.add_transition(Transition::new(
                explore,
                Vec::new(),
                TransitionCondition::Node(NodeTransition::any()),
                vec![NavigationAlphabet::LeftChild],
                lvl_state,
                vec![StackAlphabet::Indent],
            ));
            for body_kind in ["block", "switch_block_statement_group"] {
                self.core.pda.add_transition(Transition::new(
                    explore,
                    Vec::new(),
                    TransitionCondition::Node(NodeTransition::new(
                        body_kind,
                        1,
                        DepthBound::Unbounded,
                    )),
                    vec![NavigationAlphabet::LeftChild],
                    after_block_enter,
                    vec![StackAlphabet::Indent],
                ));
            }
        }

        self.core.current_state = after_block_enter;
        let ret = self.visit_block_children_only(arena, block_id)?;

        if max == DepthBound::Exact(0) {
            self.core.pda.add_transition(Transition::new(
                dummy_state,
                vec![StackAlphabet::Body],
                TransitionCondition::Node(NodeTransition::any()),
                Vec::new(),
                ret,
                vec![StackAlphabet::Body],
            ));
        }

        Ok(ret)
    }

    /// Compile `#*{ ... }` (0 or more nested compound levels, anywhere in statement/class/constructor/switch bodies).
    fn visit_multiple_compound_wildcard(
        &mut self,
        arena: &TreeArena,
        node_id: NodeId,
    ) -> Result<usize, String> {
        let block_id = arena
            .node(node_id)
            .children
            .iter()
            .copied()
            .find(|&cid| arena.node(cid).kind == "block")
            .ok_or_else(|| "Body of multiple compound wildcard cannot be empty".to_string())?;

        self.core.emit_skippable_stmt_loop_if_needed(arena, node_id);
        self.core.add_body_transition(true);
        self.visit_block_children_only(arena, block_id)
    }

    fn visit_block_children_only(
        &mut self,
        arena: &TreeArena,
        block_id: NodeId,
    ) -> Result<usize, String> {
        let mut children = arena.node(block_id).children.clone();
        while children.len() > 1
            && GenericToPda::is_trailing_skippable_wildcard(
                arena,
                *children.last().unwrap(),
                '(',
                ')',
            )
        {
            children.pop();
        }
        if children.is_empty() {
            return Err("Body of compound wildcard cannot be empty".to_string());
        }

        let saved_is_last = self.core.is_last_branch;
        self.core.is_last_branch = false;
        let saved_move_to_b = std::mem::take(&mut self.core.move_to_b);
        let saved_depth = self.core.depth;
        self.core.depth = 0;

        let count = children.len();
        for (i, &cid) in children.iter().enumerate() {
            if i == count - 1 {
                self.core.depth = saved_depth;
                self.core.move_to_b = saved_move_to_b.clone();
                self.core.is_last_branch = saved_is_last;
            }
            self.visit_node(arena, cid)?;
        }

        Ok(self.core.current_state)
    }
}
