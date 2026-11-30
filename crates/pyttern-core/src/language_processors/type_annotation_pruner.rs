//! Type annotation pruner pass for `TreeArena`.
//!
//! Mirrors `pyttern.language_processors.type_annotation_pruner.TypeAnnotationPruner`:
//! - Strips function return type annotations (`-> expr`).
//! - Strips parameter type annotations (`x: int`, `*args: int`, `**kwargs: str`, `b: str = "def"`).
//! - Transforms initialized annotated assignments (`x: int = 42` -> `x = 42`).
//! - Transforms bare annotated declarations (`x: int` -> `x`).

use crate::tree::{NodeId, TreeArena};

/// Pruner transforming typed Python CST constructs into their unannotated equivalents.
pub struct TypeAnnotationPruner;

impl TypeAnnotationPruner {
    /// Prune all type annotations in `arena` in place.
    pub fn prune(arena: &mut TreeArena) {
        Self::visit(arena, arena.root);
        arena.recompute_sibling_indices(arena.root);
    }

    fn visit(arena: &mut TreeArena, node_id: NodeId) {
        let children = arena.nodes[node_id].children.clone();
        for &cid in &children {
            Self::visit(arena, cid);
        }

        let kind = arena.nodes[node_id].kind.clone();
        match kind.as_str() {
            "function_definition" => Self::prune_function_return_type(arena, node_id),
            "typed_default_parameter" => Self::prune_typed_default_parameter(arena, node_id),
            "typed_parameter" => Self::prune_typed_parameter(arena, node_id),
            "assignment" => Self::prune_annotated_assignment(arena, node_id),
            _ => {}
        }
    }

    /// Remove `->` and `return_type` from `function_definition`.
    fn prune_function_return_type(arena: &mut TreeArena, node_id: NodeId) {
        let children = &arena.nodes[node_id].children;
        let has_ret = children.iter().any(|&cid| {
            let c = &arena.nodes[cid];
            c.field_name.as_deref() == Some("return_type") || (!c.is_named && c.text.trim() == "->")
        });
        if !has_ret {
            return;
        }
        let filtered: Vec<NodeId> = arena.nodes[node_id]
            .children
            .iter()
            .copied()
            .filter(|&cid| {
                let c = &arena.nodes[cid];
                c.field_name.as_deref() != Some("return_type")
                    && (c.is_named || c.text.trim() != "->")
            })
            .collect();
        arena.nodes[node_id].children = filtered;
    }

    /// Convert `typed_default_parameter` (`b: str = 'def'`) into `default_parameter` (`b = 'def'`).
    fn prune_typed_default_parameter(arena: &mut TreeArena, node_id: NodeId) {
        let filtered: Vec<NodeId> = arena.nodes[node_id]
            .children
            .iter()
            .copied()
            .filter(|&cid| {
                let c = &arena.nodes[cid];
                c.field_name.as_deref() != Some("type") && c.kind != "type"
            })
            .collect();
        arena.nodes[node_id].kind = "default_parameter".to_string();
        arena.nodes[node_id].children = filtered;
    }

    /// Replace `typed_parameter` in its parent (`parameters`) with its unannotated child
    /// (`identifier`, `list_splat_pattern`, or `dictionary_splat_pattern`).
    fn prune_typed_parameter(arena: &mut TreeArena, node_id: NodeId) {
        let Some(replacement_id) = arena.nodes[node_id].children.iter().copied().find(|&cid| {
            let c = &arena.nodes[cid];
            c.field_name.as_deref() != Some("type") && c.kind != "type"
        }) else {
            return;
        };

        if let Some(parent_id) = arena.nodes[node_id].parent {
            let field_name = arena.nodes[node_id].field_name.clone();
            arena.nodes[replacement_id].field_name = field_name;
            arena.nodes[replacement_id].parent = Some(parent_id);
            for slot in &mut arena.nodes[parent_id].children {
                if *slot == node_id {
                    *slot = replacement_id;
                    break;
                }
            }
        }
    }

    /// Handle `x: int = 42` -> `x = 42` and bare `x: int` -> `x`.
    fn prune_annotated_assignment(arena: &mut TreeArena, node_id: NodeId) {
        let has_type = arena.nodes[node_id]
            .children
            .iter()
            .any(|&cid| arena.nodes[cid].field_name.as_deref() == Some("type"));
        if !has_type {
            return;
        }

        let has_assign_or_right = arena.nodes[node_id].children.iter().any(|&cid| {
            let c = &arena.nodes[cid];
            c.field_name.as_deref() == Some("right") || (!c.is_named && c.text.trim() == "=")
        });

        if has_assign_or_right {
            let filtered: Vec<NodeId> = arena.nodes[node_id]
                .children
                .iter()
                .copied()
                .filter(|&cid| {
                    let c = &arena.nodes[cid];
                    c.field_name.as_deref() != Some("type") && c.kind != "type"
                })
                .collect();
            arena.nodes[node_id].children = filtered;
        } else if let Some(left_id) = arena.nodes[node_id]
            .children
            .iter()
            .copied()
            .find(|&cid| arena.nodes[cid].field_name.as_deref() == Some("left"))
        {
            if let Some(parent_id) = arena.nodes[node_id].parent {
                arena.nodes[left_id].field_name = arena.nodes[node_id].field_name.clone();
                arena.nodes[left_id].parent = Some(parent_id);
                for slot in &mut arena.nodes[parent_id].children {
                    if *slot == node_id {
                        *slot = left_id;
                        break;
                    }
                }
            }
        }
    }
}
