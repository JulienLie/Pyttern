//! Java CST tree pruning visitor for simplifying `tree-sitter-jattern` trees.
//!
//! Mirrors `pyttern.pytternfsm.java.tree_pruner.TreePruner`:
//! - Unwraps transparent wildcard wrappers (`identifier`, `type_identifier`, `expression_statement`)
//!   when they wrap a single wildcard node.
//! - Strips `contains_wildcard` bracket delimiters (`#<`, `#<{`, `>`, `}>`).
//! - Appends a synthetic `<EOF>` marker to `program` (idempotently).

use crate::tree::{NodeId, TreeArena};

const IDENTIFIER_WILDCARD_KINDS: &[&str] = &["simple_wildcard", "var_wildcard"];
const STMT_WILDCARD_KINDS: &[&str] = &[
    "simple_wildcard",
    "var_wildcard",
    "multiple_wildcard",
    "number_wildcard",
    "contains_wildcard",
];

/// Prunes `tree-sitter-jattern` CSTs into canonical form for both pattern compilation and matching.
pub struct JavaTreePruner;

impl JavaTreePruner {
    /// Apply Java tree pruning and attach synthetic `<EOF>` marker in place.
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
                // Keep only the inner named expression child (drop `#<`, `#<{`, `>`, `}>`).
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
            "program" => {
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
            "identifier" | "type_identifier" => {
                Self::unwrap_if_single_wildcard(arena, node_id, IDENTIFIER_WILDCARD_KINDS);
            }
            "expression_statement" => {
                Self::unwrap_if_single_wildcard(arena, node_id, STMT_WILDCARD_KINDS);
            }
            "parenthesized_expression" => {
                Self::unwrap_single_child(arena, node_id);
            }
            _ => {}
        }
    }

    fn unwrap_single_child(arena: &mut TreeArena, node_id: NodeId) {
        if arena.nodes[node_id].children.len() != 1 {
            return;
        }
        let child_id = arena.nodes[node_id].children[0];
        Self::replace_in_parent(arena, node_id, child_id);
    }

    fn unwrap_if_single_wildcard(arena: &mut TreeArena, node_id: NodeId, allowed: &[&str]) {
        if arena.nodes[node_id].children.len() != 1 {
            return;
        }
        let child_id = arena.nodes[node_id].children[0];
        if !allowed.contains(&arena.nodes[child_id].kind.as_str()) {
            return;
        }
        Self::replace_in_parent(arena, node_id, child_id);
    }

    fn replace_in_parent(arena: &mut TreeArena, node_id: NodeId, child_id: NodeId) {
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
