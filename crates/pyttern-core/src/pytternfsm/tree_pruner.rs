//! Python CST tree pruning visitor for simplifying `tree-sitter-pyttern` trees.
//!
//! Mirrors `pyttern.pytternfsm.python.tree_pruner`:
//! - Unwraps transparent wildcard wrappers (`identifier`, `pattern`, `expression_statement`)
//!   when they wrap a single wildcard node.
//! - Strips `contains_wildcard` bracket delimiters (`?<`, `?<{`, `>`, `}>`).
//! - Appends synthetic `BlockEnd` markers to every `block` (unless its sole child is `?*`).
//! - Appends a synthetic `<EOF>` marker to `module`.

use crate::tree::{NodeId, TreeArena};

const WILDCARD_KINDS: &[&str] = &[
    "simple_wildcard",
    "multiple_wildcard",
    "number_wildcard",
    "var_wildcard",
    "contains_wildcard",
    "call_wildcard",
];

/// Prunes `tree-sitter-pyttern` CSTs into canonical form for both pattern compilation and matching.
pub struct TreePruner;

impl TreePruner {
    /// Return true if `kind` is a wildcard node that may sit inside an `identifier`,
    /// `pattern`, or `expression_statement` wrapper.
    pub fn is_unwrappable_wildcard(kind: &str) -> bool {
        WILDCARD_KINDS.contains(&kind)
    }

    /// Apply tree pruning and attach `BlockEnd` / `<EOF>` markers in place.
    pub fn prune(arena: &mut TreeArena) {
        Self::prune_node(arena, arena.root);
        arena.recompute_sibling_indices(arena.root);
    }

    fn prune_node(arena: &mut TreeArena, node_id: NodeId) {
        let children = arena.nodes[node_id].children.clone();
        for &cid in &children {
            Self::prune_node(arena, cid);
        }

        let kind = arena.nodes[node_id].kind.clone();
        match kind.as_str() {
            "contains_wildcard" => {
                // Keep only the inner named expression/assignment child (drop `?<`, `?<{`, `>`, `}>`).
                let inner: Vec<NodeId> = arena.nodes[node_id]
                    .children
                    .iter()
                    .copied()
                    .filter(|&cid| arena.nodes[cid].is_named)
                    .collect();
                if !inner.is_empty() {
                    arena.nodes[node_id].children = inner;
                }
            }
            "block" => {
                let kids = &arena.nodes[node_id].children;
                let has_block_end = kids
                    .last()
                    .is_some_and(|&cid| arena.nodes[cid].is_block_end);
                let sole_multiple =
                    kids.len() == 1 && Self::contains_sole_multiple_wildcard(arena, kids[0]);
                if !has_block_end && !sole_multiple {
                    let block_end = arena.alloc_synthetic("BlockEnd", "BlockEnd", true);
                    arena.nodes[block_end].parent = Some(node_id);
                    arena.nodes[node_id].children.push(block_end);
                }
            }
            "module" => {
                let has_eof = arena.nodes[node_id]
                    .children
                    .last()
                    .is_some_and(|&cid| arena.nodes[cid].kind == "<EOF>");
                if !has_eof {
                    let eof = arena.alloc_synthetic("<EOF>", "<EOF>", false);
                    arena.nodes[eof].parent = Some(node_id);
                    arena.nodes[node_id].children.push(eof);
                }
            }
            "class_definition" => {
                // Strip empty `()` superclass list (`argument_list` with 0 children), matching
                // ANTLR's `TreePruner` stripping `(` and `)` so `class Foo():` == `class Foo:`.
                let filtered: Vec<NodeId> = arena.nodes[node_id]
                    .children
                    .iter()
                    .copied()
                    .filter(|&cid| {
                        let c = &arena.nodes[cid];
                        !(c.kind == "argument_list" && c.children.is_empty())
                    })
                    .collect();
                arena.nodes[node_id].children = filtered;
            }
            "identifier" | "pattern" | "expression_statement" => {
                Self::unwrap_if_single_wildcard(arena, node_id);
            }
            _ => {}
        }
    }

    fn contains_sole_multiple_wildcard(arena: &TreeArena, node_id: NodeId) -> bool {
        let mut curr = node_id;
        loop {
            if arena.nodes[curr].kind == "multiple_wildcard" {
                return true;
            }
            let kids = &arena.nodes[curr].children;
            if kids.len() != 1 {
                return false;
            }
            curr = kids[0];
        }
    }

    /// Replace `node_id` in its parent's child list (or as `arena.root`) with its single wildcard child.
    fn unwrap_if_single_wildcard(arena: &mut TreeArena, node_id: NodeId) {
        if arena.nodes[node_id].children.len() != 1 {
            return;
        }
        let child_id = arena.nodes[node_id].children[0];
        if !Self::is_unwrappable_wildcard(&arena.nodes[child_id].kind) {
            return;
        }
        if node_id == arena.root {
            arena.nodes[child_id].parent = None;
            arena.nodes[child_id].field_name = None;
            arena.root = child_id;
            return;
        }
        let Some(parent_id) = arena.nodes[node_id].parent else {
            return;
        };
        let field_name = arena.nodes[node_id].field_name.clone();
        arena.nodes[child_id].field_name = field_name;
        arena.nodes[child_id].parent = Some(parent_id);
        for slot in &mut arena.nodes[parent_id].children {
            if *slot == node_id {
                *slot = child_id;
                break;
            }
        }
    }
}
