//! Python pattern-to-PDA compiler translating `tree-sitter-pyttern` CSTs into PDAs.
//!
//! Mirrors `pyttern.pytternfsm.python.python_to_pda.Python_to_PDA`.

use std::collections::BTreeMap;

use crate::language_processors::PythonProcessor;
use crate::simulator::pda::alphabets::{NavigationAlphabet, StackAlphabet};
use crate::simulator::pda::transition::{
    DepthBound, NodeTransition, Transition, TransitionCondition,
};
use crate::simulator::pda::Pda;
use crate::subpattern::catalog::SubPatternCatalog;
use crate::subpattern::subpattern::SubPatternCallContext;
use crate::tree::{NodeId, TreeArena};

use super::generic_to_pda::GenericToPda;

/// Compiles a pruned `tree-sitter-pyttern` CST into a dictionary of PDAs (`"__main__"` + subpatterns).
pub struct PythonToPda<'a> {
    pub core: GenericToPda,
    pub catalog: &'a mut SubPatternCatalog,
    pub prune_type_annotations: bool,
    /// Whether the root of the compiled arena sits in statement context (true for `module`
    /// and statement-site subpattern transformations).
    pub root_is_statement: bool,
}

impl<'a> PythonToPda<'a> {
    pub fn new(catalog: &'a mut SubPatternCatalog, prune_type_annotations: bool) -> Self {
        Self::with_root_context(catalog, prune_type_annotations, true)
    }

    pub fn with_root_context(
        catalog: &'a mut SubPatternCatalog,
        prune_type_annotations: bool,
        root_is_statement: bool,
    ) -> Self {
        Self {
            core: GenericToPda::new(),
            catalog,
            prune_type_annotations,
            root_is_statement,
        }
    }

    /// Compile `arena` starting at `arena.root` into `{ "__main__": Pda, ... }`.
    pub fn compile(mut self, arena: &TreeArena) -> Result<BTreeMap<String, Pda>, String> {
        self.visit_node(arena, arena.root)?;
        Ok(self.core.finalize())
    }

    /// Parse `number_wildcard` / `wildcard_number` bounds (`{m}`, `{m,}`, `{m,n}`).
    pub fn parse_number_bounds(raw: &str) -> (usize, DepthBound) {
        let trimmed = raw.trim();
        let inner = trimmed
            .find('{')
            .and_then(|s| trimmed.rfind('}').map(|e| &trimmed[s + 1..e]))
            .unwrap_or("");
        if let Some((left, right)) = inner.split_once(',') {
            let min = left.trim().parse::<usize>().unwrap_or(0);
            let right_trim = right.trim();
            let max = if right_trim.is_empty() {
                DepthBound::Unbounded
            } else {
                DepthBound::Exact(right_trim.parse::<usize>().unwrap_or(min))
            };
            (min, max)
        } else {
            let exact = inner.trim().parse::<usize>().unwrap_or(1);
            (exact, DepthBound::Exact(exact))
        }
    }

    /// Return true if `node_id` is `multiple_wildcard` (`?*`) or a zero-min `number_wildcard`.
    fn is_trailing_skippable_wildcard(arena: &TreeArena, node_id: NodeId) -> bool {
        let kind = arena.node(node_id).kind.as_str();
        if kind == "multiple_wildcard" {
            return true;
        }
        if kind == "number_wildcard" {
            let (low, _) = Self::parse_number_bounds(arena.text(node_id));
            return low == 0;
        }
        false
    }

    /// Compute `(down, up)` child count bounds for a non-terminal CST node.
    ///
    /// Mirrors `Python_to_PDA.define_boundaries`.
    pub fn define_boundaries(arena: &TreeArena, node_id: NodeId) -> (usize, DepthBound) {
        let node = arena.node(node_id);
        match node.kind.as_str() {
            "module"
            | "block"
            | "if_statement"
            | "try_statement"
            | "match_statement"
            | "decorated_definition"
            | "comparison_operator" => (1, DepthBound::Unbounded),
            _ => {
                let mut down = 0usize;
                let mut up = DepthBound::Exact(0);
                for &cid in &node.children {
                    let ckind = arena.node(cid).kind.as_str();
                    if matches!(
                        ckind,
                        "multiple_wildcard" | "call_wildcard" | "compound_call_wildcard"
                    ) {
                        up = DepthBound::Unbounded;
                        continue;
                    }
                    if ckind == "number_wildcard" {
                        let (min_n, max_n) = Self::parse_number_bounds(arena.text(cid));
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
                (down, up)
            }
        }
    }

    fn emit_skippable_stmt_loop_if_needed(&mut self, arena: &TreeArena, node_id: NodeId) {
        if arena.is_stmt(node_id) {
            if !self.core.restrict_stmt {
                let q = self.core.current_state;
                self.core.pda.add_transition(Transition::new(
                    q,
                    Vec::new(),
                    TransitionCondition::Node(NodeTransition::any()),
                    vec![NavigationAlphabet::RightSibling],
                    q,
                    Vec::new(),
                ));
            } else {
                self.core.restrict_stmt = false;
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
            "simple_wildcard" => Ok(self.core.visit_simple_wildcard()),
            "var_wildcard" => {
                self.emit_skippable_stmt_loop_if_needed(arena, node_id);
                let raw = arena.text(node_id).trim();
                let name = raw.strip_prefix('?').unwrap_or(raw).trim();
                Ok(self.core.visit_var_wildcard(name))
            }
            "multiple_wildcard" => self.visit_multiple_wildcard(arena, node_id),
            "number_wildcard" => {
                let (low, high) = Self::parse_number_bounds(arena.text(node_id));
                let is_last = arena
                    .parent(node_id)
                    .is_some_and(|pid| arena.node(pid).children.last() == Some(&node_id));
                self.core.visit_number_wildcard(low, high, is_last)
            }
            "contains_wildcard" => {
                self.emit_skippable_stmt_loop_if_needed(arena, node_id);
                self.visit_contains_wildcard(arena, node_id)
            }
            "compound_wildcard" => self.visit_compound_wildcard(arena, node_id),
            "multiple_compound_wildcard" => self.visit_multiple_compound_wildcard(arena, node_id),
            "call_wildcard" | "compound_call_wildcard" => self.visit_call_wildcard(arena, node_id),
            "parameters" | "argument_list" | "list" | "tuple" | "set" | "dictionary" => {
                self.visit_list_container(arena, node_id)
            }
            _ => self.visit_children(arena, node_id),
        }
    }

    fn visit_list_container(
        &mut self,
        arena: &TreeArena,
        node_id: NodeId,
    ) -> Result<usize, String> {
        let kids = &arena.node(node_id).children;
        // Handle empty-or-zero list containers (`def ?f(?*):`, `foo(?*)`, `def ?f(?{0,2}):`).
        if kids.len() == 1 {
            let sole = kids[0];
            let skind = arena.node(sole).kind.as_str();
            if skind == "multiple_wildcard" {
                return Ok(self.core.add_up_transition(None));
            }
            if skind == "number_wildcard" {
                let (low, high) = Self::parse_number_bounds(arena.text(sole));
                if low == 0 {
                    // Match `parameters`/`argument_list` node with `0..=high` children:
                    // - 0 children: match container directly and ascend (`add_up_transition`).
                    // - >= 1 children: descend `LEFT_CHILD` and match `1..=high` items.
                    let node = arena.node(node_id);
                    let entry_state = self.core.current_state;
                    let saved_depth = self.core.depth;
                    let saved_move_to_b = self.core.move_to_b.clone();
                    let saved_last = self.core.is_last_branch;

                    // Path A: 0 children
                    let zero_match = self.core.pda.new_state();
                    self.core.pda.add_transition(Transition::new(
                        entry_state,
                        Vec::new(),
                        TransitionCondition::Node(NodeTransition::exact(&node.kind, 0)),
                        Vec::new(),
                        zero_match,
                        Vec::new(),
                    ));
                    self.core.current_state = zero_match;
                    let zero_end = self.core.add_up_transition(None);

                    if high == DepthBound::Exact(0) {
                        return Ok(zero_end);
                    }

                    // Path B: >= 1 children
                    self.core.current_state = entry_state;
                    self.core.depth = saved_depth;
                    self.core.move_to_b = saved_move_to_b;
                    self.core.is_last_branch = saved_last;

                    let child_enter = self.core.pda.new_state();
                    self.core.pda.add_transition(Transition::new(
                        entry_state,
                        Vec::new(),
                        TransitionCondition::Node(NodeTransition::new(&node.kind, 1, high)),
                        vec![NavigationAlphabet::LeftChild],
                        child_enter,
                        vec![StackAlphabet::Indent],
                    ));
                    self.core.current_state = child_enter;
                    self.core.depth = saved_depth + 1;
                    self.core.visit_number_wildcard(1, high, true)?;
                    let non_zero_end = self.core.current_state;

                    // Merge both paths if not final (when final, both paths already hit accepting transitions?
                    // Note: `Pda` has a single `final_state`, so unify via epsilon when `saved_last`!).
                    if saved_last {
                        let unified = self.core.pda.new_state();
                        self.core.pda.add_transition(Transition::new(
                            zero_end,
                            Vec::new(),
                            TransitionCondition::Node(NodeTransition::any()),
                            Vec::new(),
                            unified,
                            Vec::new(),
                        ));
                        self.core.pda.add_transition(Transition::new(
                            non_zero_end,
                            Vec::new(),
                            TransitionCondition::Node(NodeTransition::any()),
                            Vec::new(),
                            unified,
                            Vec::new(),
                        ));
                        self.core.current_state = unified;
                        return Ok(unified);
                    } else {
                        // Connect `zero_end` -> `non_zero_end` with epsilon so downstream continues from one state.
                        self.core.pda.add_transition(Transition::new(
                            zero_end,
                            Vec::new(),
                            TransitionCondition::Node(NodeTransition::any()),
                            Vec::new(),
                            non_zero_end,
                            Vec::new(),
                        ));
                        self.core.current_state = non_zero_end;
                        return Ok(non_zero_end);
                    }
                }
            }
        }
        self.visit_children(arena, node_id)
    }

    fn visit_children(&mut self, arena: &TreeArena, node_id: NodeId) -> Result<usize, String> {
        let node = arena.node(node_id);
        if node.children.is_empty() {
            return Ok(self.core.visit_terminal(arena, node_id));
        }

        let mut children = node.children.clone();
        let (down, up) = Self::define_boundaries(arena, node_id);

        while children.len() > 1
            && Self::is_trailing_skippable_wildcard(arena, *children.last().unwrap())
        {
            children.pop();
        }

        if arena.is_stmt(node_id) {
            if !self.core.restrict_stmt {
                let q = self.core.current_state;
                self.core.pda.add_transition(Transition::new(
                    q,
                    Vec::new(),
                    TransitionCondition::Node(NodeTransition::any()),
                    vec![NavigationAlphabet::RightSibling],
                    q,
                    Vec::new(),
                ));
            } else {
                self.core.restrict_stmt = false;
            }
        }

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

        let count = children.len();
        for (i, &cid) in children.iter().enumerate() {
            if i == count - 1 {
                self.core.depth = saved_depth + 1;
                self.core.move_to_b = saved_move_to_b.clone();
                self.core.is_last_branch = saved_is_last;
            }
            self.visit_node(arena, cid)?;
        }

        Ok(next_state)
    }

    fn visit_multiple_wildcard(
        &mut self,
        arena: &TreeArena,
        node_id: NodeId,
    ) -> Result<usize, String> {
        let Some(parent_id) = arena.parent(node_id) else {
            return Ok(self.core.current_state);
        };
        let parent = arena.node(parent_id);
        if parent.kind == "block" {
            // If `?*` is the sole/last child of `block` (no `BlockEnd` after it), ascend from block.
            if parent.children.last() == Some(&node_id) {
                return Ok(self.core.add_up_transition(None));
            }
            return Ok(self.core.current_state);
        }
        if parent.kind == "module" {
            return Ok(self.core.current_state);
        }
        Ok(self.core.visit_list_wildcard())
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

    /// Compile `?:` and bounded `?:{m, n}` compound wildcards.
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
            .ok_or_else(|| "Missing block body in compound_wildcard".to_string())?;

        let bounds = node
            .children
            .iter()
            .copied()
            .find(|&cid| arena.node(cid).kind == "wildcard_number")
            .map(|cid| Self::parse_number_bounds(arena.text(cid)));

        let (min, max) = bounds.unwrap_or((1, DepthBound::Exact(1)));

        // General `?:` and bounded `?:{m, n}` path using `B` stack marker so variable depth
        // (including `elif`/`else`/`except`/`finally`/`case` clauses) ascends cleanly.
        if let DepthBound::Exact(m) = max {
            if min > m {
                return Err(format!("Invalid compound_wildcard bounds: {min} > {m}"));
            }
        }

        self.emit_skippable_stmt_loop_if_needed(arena, node_id);

        let dummy_state = self.core.add_body_transition(false);
        let block_entry = self.core.pda.new_state();
        let after_block_enter = self.core.pda.new_state();

        // From `block_entry`, enter the target `block` (`Node("block") + LC`).
        self.core.pda.add_transition(Transition::new(
            block_entry,
            Vec::new(),
            TransitionCondition::Node(NodeTransition::new("block", 1, DepthBound::Unbounded)),
            vec![NavigationAlphabet::LeftChild],
            after_block_enter,
            vec![StackAlphabet::Indent],
        ));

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
            self.core.pda.add_transition(Transition::new(
                lvl_state,
                Vec::new(),
                TransitionCondition::Node(NodeTransition::any()),
                vec![NavigationAlphabet::LeftChild],
                header_scan,
                vec![StackAlphabet::Indent],
            ));
            self.core.pda.add_transition(Transition::new(
                header_scan,
                Vec::new(),
                TransitionCondition::Node(NodeTransition::any()),
                vec![NavigationAlphabet::RightSibling],
                header_scan,
                Vec::new(),
            ));
            // Allow `?:` to enter `elif` / `else` / `except` / `finally` / `case` clauses at the same compound level.
            for clause in [
                "elif_clause",
                "else_clause",
                "except_clause",
                "finally_clause",
                "case_clause",
            ] {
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
                self.core.pda.add_transition(Transition::new(
                    header_scan,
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

            if level < finite_levels || max == DepthBound::Unbounded {
                let next_lvl = self.core.pda.new_state();
                self.core.pda.add_transition(Transition::new(
                    header_scan,
                    Vec::new(),
                    TransitionCondition::Node(NodeTransition::new(
                        "block",
                        1,
                        DepthBound::Unbounded,
                    )),
                    vec![NavigationAlphabet::LeftChild],
                    next_lvl,
                    vec![StackAlphabet::Indent],
                ));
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
            // Allow arbitrary additional nesting from `lvl_state` into `block_entry`.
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
            self.core.pda.add_transition(Transition::new(
                explore,
                Vec::new(),
                TransitionCondition::Node(NodeTransition::new("block", 1, DepthBound::Unbounded)),
                vec![NavigationAlphabet::LeftChild],
                after_block_enter,
                vec![StackAlphabet::Indent],
            ));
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

        let dummy_state = self.core.add_body_transition(true);
        let ret = self.visit_node(arena, block_id)?;

        self.core.pda.add_transition(Transition::new(
            dummy_state,
            vec![StackAlphabet::Body],
            TransitionCondition::Node(NodeTransition::any()),
            Vec::new(),
            ret,
            vec![StackAlphabet::Body],
        ));
        Ok(ret)
    }

    /// Visit the children of a `block` assuming we have already entered the `block` via `LC` (`'I'`).
    fn visit_block_children_only(
        &mut self,
        arena: &TreeArena,
        block_id: NodeId,
    ) -> Result<usize, String> {
        let mut children = arena.node(block_id).children.clone();
        while children.len() > 1
            && Self::is_trailing_skippable_wildcard(arena, *children.last().unwrap())
        {
            children.pop();
        }

        let saved_is_last = self.core.is_last_branch;
        self.core.is_last_branch = false;
        let saved_move_to_b = std::mem::take(&mut self.core.move_to_b);
        let saved_depth = self.core.depth;
        self.core.depth = 0;

        let count = children.len();
        for (i, &cid) in children.iter().enumerate() {
            if i == count - 1 {
                self.core.depth = saved_depth + 1;
                self.core.move_to_b = saved_move_to_b.clone();
                self.core.is_last_branch = saved_is_last;
            }
            self.visit_node(arena, cid)?;
        }
        Ok(self.core.current_state)
    }

    fn extract_subpattern_args(arena: &TreeArena, call_id: NodeId) -> Vec<String> {
        let mut args = Vec::new();
        if let Some(args_id) = arena
            .node(call_id)
            .children
            .iter()
            .copied()
            .find(|&cid| arena.node(cid).kind == "subpattern_args")
        {
            for &arg_id in &arena.node(args_id).children {
                if arena.node(arg_id).kind == "subpattern_arg" {
                    if let Some(&first_id) = arena.node(arg_id).children.first() {
                        let raw = arena.text(first_id).trim();
                        let cleaned = raw.strip_prefix('?').unwrap_or(raw).trim();
                        args.push(cleaned.to_string());
                    }
                }
            }
        }
        args
    }

    fn visit_call_wildcard(&mut self, arena: &TreeArena, node_id: NodeId) -> Result<usize, String> {
        let node = arena.node(node_id);
        let name_id = node
            .children
            .iter()
            .copied()
            .find(|&cid| arena.node(cid).field_name.as_deref() == Some("name"))
            .ok_or_else(|| "Missing subpattern name in call_wildcard".to_string())?;
        let name = arena.text(name_id).trim().to_string();

        let subpattern = self.catalog.get(&name).cloned().ok_or_else(|| {
            format!(
                "Calling {name} subpattern, but was not loaded. Available subpatterns: {:?}",
                self.catalog.names()
            )
        })?;

        let args_names = Self::extract_subpattern_args(arena, node_id);
        let body_stmts = if node.kind == "compound_call_wildcard" {
            let block_id = node
                .children
                .iter()
                .copied()
                .find(|&cid| arena.node(cid).kind == "block")
                .ok_or_else(|| "Missing block body in compound_call_wildcard".to_string())?;
            let stmts: Vec<TreeArena> = arena
                .node(block_id)
                .children
                .iter()
                .copied()
                .filter(|&cid| !arena.node(cid).is_block_end)
                .map(|cid| arena.extract_subtree_arena(cid))
                .collect();
            Some(stmts)
        } else {
            None
        };

        let is_statement_site = if node_id == arena.root {
            self.root_is_statement
        } else {
            arena.is_stmt(node_id)
        };
        let parent_kind = arena
            .parent(node_id)
            .map(|pid| arena.node(pid).kind.clone())
            .unwrap_or_else(|| {
                if self.root_is_statement {
                    "stmt".to_string()
                } else {
                    "expr".to_string()
                }
            });
        let is_parameter_site = parent_kind == "parameters";
        let ast_ctx_kind = if is_statement_site {
            "stmt".to_string()
        } else {
            parent_kind
        };

        let call_id = self.core.next_call_id();
        let context = SubPatternCallContext {
            ast_ctx_kind: ast_ctx_kind.clone(),
            is_statement_site,
            is_parameter_site,
            body_stmts,
            args: args_names.clone(),
            call_id: Some(call_id),
        };

        let processor = PythonProcessor::new(self.prune_type_annotations);
        let transformations = self.catalog.get_or_compile(&name, &context, &processor)?;
        for (k, v) in transformations {
            self.core.dict_pda.insert(k, v);
        }

        let new_state = subpattern.generate_pda_call(
            &mut self.core.pda,
            args_names,
            self.core.current_state,
            Some(ast_ctx_kind),
            Some(call_id),
        )?;
        self.core.current_state = new_state;

        if is_statement_site {
            self.core.restrict_stmt = true;
            Ok(self.core.current_state)
        } else {
            Ok(self.core.add_up_transition(None))
        }
    }
}
