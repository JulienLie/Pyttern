//! Flat arena Concrete Syntax Tree (CST) built from `tree-sitter-pyttern`.
//!
//! Every node is stored in a contiguous `Vec<NodeData>` indexed by `NodeId` (`usize`),
//! providing O(1) parent, left-child, and right-sibling navigation for the PDA simulator
//! as well as lightweight cloning/mutation for subpattern body substitution.

use std::collections::HashSet;
use tree_sitter::{Node, Parser};

use crate::language_processors::languages::Languages;

/// Unique node identifier within a [`TreeArena`].
pub type NodeId = usize;

/// Delimiters removed by [`crate::pytternfsm::tree_pruner::TreePruner`], matching
/// Python's `TreePruner` (`TO_REMOVE = "():,."`) plus semicolon/empty tokens.
const DELIMITERS: &[&str] = &["(", ")", "[", "]", "{", "}", ",", ":", ";", "."];

/// A single node stored inside a [`TreeArena`].
#[derive(Clone, Debug)]
pub struct NodeData {
    pub id: NodeId,
    /// Tree-sitter node kind (or synthetic `"BlockEnd"` / `"<EOF>"`).
    pub kind: String,
    /// True for named grammar rules; false for anonymous operators/keywords/terminals.
    pub is_named: bool,
    /// True for leaf/terminal tokens (used when matching literal token text).
    pub is_terminal: bool,
    /// Literal text for terminals or synthetic markers (`"<EOF>"`, `"BlockEnd"`).
    pub text: String,
    pub start_byte: usize,
    pub end_byte: usize,
    /// 1-based start line number.
    pub start_line: usize,
    /// 0-based start column offset.
    pub start_col: usize,
    /// 1-based end line number.
    pub end_line: usize,
    /// 0-based end column offset.
    pub end_col: usize,
    pub parent: Option<NodeId>,
    pub children: Vec<NodeId>,
    /// Index of this node inside its parent's `children` vector.
    pub sibling_index: usize,
    /// Field name in parent (e.g. `"body"`, `"name"`, `"left"`, `"right"`), if any.
    pub field_name: Option<String>,
    /// True if this node is a synthetic `BlockEnd` marker.
    pub is_block_end: bool,
}

/// Arena-allocated CST representation supporting O(1) PDA navigation and structural comparison.
#[derive(Clone, Debug)]
pub struct TreeArena {
    pub source: String,
    pub language: Languages,
    pub nodes: Vec<NodeData>,
    pub root: NodeId,
}

impl TreeArena {
    /// Parse Python source code or a Pyttern pattern string using `tree-sitter-pyttern`.
    pub fn parse(source: &str) -> Result<Self, String> {
        Self::parse_for_language(source, Languages::Python)
    }

    /// Parse source or pattern code for the given language (`Python` or `Java`).
    pub fn parse_for_language(source: &str, language: Languages) -> Result<Self, String> {
        let mut parser = Parser::new();
        let (ts_lang, lang_label, keep_block_semicolon) = match language {
            Languages::Python => (
                tree_sitter_pyttern::LANGUAGE.into(),
                "tree-sitter-pyttern",
                false,
            ),
            Languages::Java => (
                tree_sitter_jattern::LANGUAGE.into(),
                "tree-sitter-jattern",
                true,
            ),
        };
        parser
            .set_language(&ts_lang)
            .map_err(|e| format!("Failed to load {lang_label} language: {e}"))?;

        let tree = parser
            .parse(source, None)
            .ok_or_else(|| "tree-sitter returned no parse tree".to_string())?;

        let root_node = tree.root_node();
        if root_node.has_error() {
            return Err(format!(
                "Syntax error while parsing with {lang_label}: {}",
                root_node.to_sexp()
            ));
        }

        let mut nodes = Vec::new();
        let root = Self::flatten_ts(
            root_node,
            source,
            None,
            None,
            &mut nodes,
            keep_block_semicolon,
        );
        let mut arena = Self {
            source: source.to_string(),
            language,
            nodes,
            root,
        };
        arena.recompute_sibling_indices(arena.root);
        Ok(arena)
    }

    fn flatten_ts(
        ts_node: Node<'_>,
        source: &str,
        parent: Option<NodeId>,
        field_name: Option<String>,
        nodes: &mut Vec<NodeData>,
        keep_block_semicolon: bool,
    ) -> NodeId {
        let idx = nodes.len();
        let start = ts_node.start_position();
        let end = ts_node.end_position();
        let raw_text = &source[ts_node.start_byte()..ts_node.end_byte()];
        let is_named = ts_node.is_named();
        let parent_kind = ts_node.kind();

        nodes.push(NodeData {
            id: idx,
            kind: parent_kind.to_string(),
            is_named,
            is_terminal: ts_node.child_count() == 0,
            text: raw_text.to_string(),
            start_byte: ts_node.start_byte(),
            end_byte: ts_node.end_byte(),
            start_line: start.row + 1,
            start_col: start.column,
            end_line: end.row + 1,
            end_col: end.column,
            parent,
            children: Vec::new(),
            sibling_index: 0,
            field_name,
            is_block_end: false,
        });

        let mut children = Vec::new();
        let mut cursor = ts_node.walk();
        if cursor.goto_first_child() {
            loop {
                let child = cursor.node();
                let child_field = cursor.field_name().map(|s| s.to_string());
                let kind = child.kind();

                // Skip comments and formatting/delimiter tokens during initial CST flattening.
                // For Java, keep a direct `;` child of `block` so empty statements (`;`) stay distinguishable.
                let skip = matches!(kind, "comment" | "line_comment" | "block_comment")
                    || (!child.is_named() && {
                        let trimmed = source[child.start_byte()..child.end_byte()].trim();
                        trimmed.is_empty()
                            || (DELIMITERS.contains(&trimmed)
                                && !(keep_block_semicolon
                                    && trimmed == ";"
                                    && parent_kind == "block"))
                    });

                if !skip {
                    let child_idx = Self::flatten_ts(
                        child,
                        source,
                        Some(idx),
                        child_field,
                        nodes,
                        keep_block_semicolon,
                    );
                    children.push(child_idx);
                }

                if !cursor.goto_next_sibling() {
                    break;
                }
            }
        }

        // If all raw children were pruned (e.g. a keyword-only node like `pass` / `true` / `...`),
        // treat this node as terminal when it has no surviving children.
        if children.is_empty() {
            nodes[idx].is_terminal = true;
        }
        nodes[idx].children = children;
        idx
    }

    /// Recompute `parent` and `sibling_index` recursively from `node_id`.
    pub fn recompute_sibling_indices(&mut self, node_id: NodeId) {
        let children = self.nodes[node_id].children.clone();
        for (i, &cid) in children.iter().enumerate() {
            self.nodes[cid].parent = Some(node_id);
            self.nodes[cid].sibling_index = i;
            self.recompute_sibling_indices(cid);
        }
    }

    /// Allocate a synthetic node (such as `"BlockEnd"` or `"<EOF>"`) into the arena.
    pub fn alloc_synthetic(&mut self, kind: &str, text: &str, is_block_end: bool) -> NodeId {
        let id = self.nodes.len();
        self.nodes.push(NodeData {
            id,
            kind: kind.to_string(),
            is_named: !is_block_end && kind != "<EOF>",
            is_terminal: true,
            text: text.to_string(),
            start_byte: 0,
            end_byte: 0,
            start_line: 0,
            start_col: 0,
            end_line: 0,
            end_col: 0,
            parent: None,
            children: Vec::new(),
            sibling_index: 0,
            field_name: None,
            is_block_end,
        });
        id
    }

    /// Clone a subtree into this arena (or from `src_arena` into `self`), returning the new root `NodeId`.
    pub fn clone_subtree_from(&mut self, src_arena: &TreeArena, src_id: NodeId) -> NodeId {
        let src_node = src_arena.nodes[src_id].clone();
        let new_id = self.nodes.len();
        self.nodes.push(NodeData {
            id: new_id,
            children: Vec::new(),
            parent: None,
            sibling_index: 0,
            ..src_node
        });

        let mut new_children = Vec::with_capacity(src_arena.nodes[src_id].children.len());
        for &cid in &src_arena.nodes[src_id].children {
            let new_cid = self.clone_subtree_from(src_arena, cid);
            self.nodes[new_cid].parent = Some(new_id);
            new_children.push(new_cid);
        }
        self.nodes[new_id].children = new_children;
        self.recompute_sibling_indices(new_id);
        new_id
    }

    /// Extract a detached [`TreeArena`] rooted at a clone of `subtree_id`.
    pub fn extract_subtree_arena(&self, subtree_id: NodeId) -> TreeArena {
        let mut new_arena = TreeArena {
            source: self.source.clone(),
            language: self.language,
            nodes: Vec::new(),
            root: 0,
        };
        let root = new_arena.clone_subtree_from(self, subtree_id);
        new_arena.root = root;
        new_arena.recompute_sibling_indices(root);
        new_arena
    }

    #[inline]
    pub fn node(&self, id: NodeId) -> &NodeData {
        &self.nodes[id]
    }

    #[inline]
    pub fn parent(&self, id: NodeId) -> Option<NodeId> {
        if id == self.root {
            None
        } else {
            self.nodes[id].parent
        }
    }

    #[inline]
    pub fn left_child(&self, id: NodeId) -> Option<NodeId> {
        self.nodes[id].children.first().copied()
    }

    #[inline]
    pub fn right_sibling(&self, id: NodeId) -> Option<NodeId> {
        let parent_id = self.parent(id)?;
        let idx = self.nodes[id].sibling_index;
        self.nodes[parent_id].children.get(idx + 1).copied()
    }

    /// Advance forward `skip` siblings in the parent's child list.
    pub fn skip_siblings(&self, id: NodeId, skip: usize) -> Option<NodeId> {
        if skip == 0 {
            return Some(id);
        }
        let parent_id = self.parent(id)?;
        let idx = self.nodes[id].sibling_index;
        self.nodes[parent_id].children.get(idx + skip).copied()
    }

    /// Return the sibling slice starting at `id` up to the end of its parent's children.
    pub fn siblings_from(&self, id: NodeId) -> Vec<NodeId> {
        if let Some(parent_id) = self.parent(id) {
            let idx = self.nodes[id].sibling_index;
            self.nodes[parent_id].children[idx..].to_vec()
        } else {
            vec![id]
        }
    }

    /// Return true when `id` is a skippable statement/declaration inside its enclosing scope.
    pub fn is_stmt(&self, id: NodeId) -> bool {
        let n = &self.nodes[id];
        if n.is_block_end || n.kind == "<EOF>" {
            return false;
        }
        let parent_kind = n.parent.map(|p| self.nodes[p].kind.as_str());
        match self.language {
            Languages::Python => matches!(parent_kind, Some("module" | "block")),
            Languages::Java => {
                if n.kind == "switch_label" || n.kind == "package_declaration" {
                    return false;
                }
                matches!(
                    parent_kind,
                    Some(
                        "program"
                            | "block"
                            | "constructor_body"
                            | "class_body"
                            | "interface_body"
                            | "enum_body"
                            | "switch_block_statement_group"
                    )
                )
            }
        }
    }

    /// Return true when `kind` represents a compound statement or clause in Python.
    pub fn is_compound_kind(kind: &str) -> bool {
        matches!(
            kind,
            "if_statement"
                | "for_statement"
                | "while_statement"
                | "with_statement"
                | "try_statement"
                | "function_definition"
                | "class_definition"
                | "match_statement"
                | "decorated_definition"
                | "elif_clause"
                | "else_clause"
                | "except_clause"
                | "finally_clause"
                | "case_clause"
        )
    }

    /// Return the node's literal text captured at parse time (safe across cloned/substituted arenas).
    pub fn text(&self, id: NodeId) -> &str {
        &self.nodes[id].text
    }

    /// Structural and value equivalence between two nodes in the same arena,
    /// mirroring `Matcher._match_tree` (including unwrapping single-child wrapper expressions).
    pub fn structurally_equal(&self, a: NodeId, b: NodeId) -> bool {
        if a == b {
            return true;
        }
        let na = &self.nodes[a];
        let nb = &self.nodes[b];
        if na.kind != nb.kind || na.children.len() != nb.children.len() {
            return false;
        }
        if na.children.is_empty() {
            return na.text.trim() == nb.text.trim();
        }
        na.children
            .iter()
            .zip(&nb.children)
            .all(|(&ca, &cb)| self.structurally_equal(ca, cb))
    }

    /// Rename `var_wildcard` nodes inside a subtree according to `var_map`.
    pub fn rename_vars(&mut self, root_id: NodeId, var_map: &[(String, String)]) {
        if var_map.is_empty() {
            return;
        }
        if self.nodes[root_id].kind == "var_wildcard" {
            let old_name = self.nodes[root_id]
                .text
                .trim()
                .strip_prefix('?')
                .unwrap_or(self.nodes[root_id].text.trim())
                .trim()
                .to_string();
            if let Some((_, new_name)) = var_map.iter().find(|(k, _)| k == &old_name) {
                self.nodes[root_id].text = format!("?{new_name}");
                // Also update inner `identifier` child if present
                let children = self.nodes[root_id].children.clone();
                if let Some(&cid) = children.first() {
                    self.nodes[cid].text = new_name.clone();
                }
            }
        }
        let children = self.nodes[root_id].children.clone();
        for cid in children {
            self.rename_vars(cid, var_map);
        }
    }

    /// Isolate internal `var_wildcard` nodes not in `formal_params` or `body_var`
    /// by prefixing with `__{var}_{call_id}`, mirroring `isolate_internal_wildcards`.
    pub fn isolate_internal_wildcards(
        &mut self,
        root_id: NodeId,
        formal_params: &HashSet<String>,
        body_var: Option<&str>,
        call_id: usize,
    ) {
        if self.nodes[root_id].kind == "var_wildcard" {
            let var_name = self.nodes[root_id]
                .text
                .trim()
                .strip_prefix('?')
                .unwrap_or(self.nodes[root_id].text.trim())
                .trim()
                .to_string();
            let is_formal = formal_params.contains(&var_name);
            let is_body = body_var == Some(var_name.as_str());
            if !is_formal && !is_body && !var_name.starts_with("__") {
                let isolated = format!("__{var_name}_{call_id}");
                self.nodes[root_id].text = format!("?{isolated}");
                let children = self.nodes[root_id].children.clone();
                if let Some(&cid) = children.first() {
                    self.nodes[cid].text = isolated;
                }
            }
        }
        let children = self.nodes[root_id].children.clone();
        for cid in children {
            self.isolate_internal_wildcards(cid, formal_params, body_var, call_id);
        }
    }

    /// Serialize the full tree (or a subtree) into the OpenAPI `ParseTree` JSON format.
    pub fn to_json_value(&self) -> serde_json::Value {
        self.node_to_json_value(self.root)
    }

    /// Serialize `node_id` and its descendants into the OpenAPI `ParseTree` JSON format.
    pub fn node_to_json_value(&self, node_id: NodeId) -> serde_json::Value {
        let node = &self.nodes[node_id];
        if node.children.is_empty() {
            let mut obj = serde_json::Map::new();
            obj.insert("name".into(), serde_json::json!(node.kind));
            obj.insert("symbol".into(), serde_json::json!(node.text));
            obj.insert("children".into(), serde_json::json!([]));
            obj.insert("id".into(), serde_json::json!(node.id));
            if node.start_line > 0 {
                obj.insert(
                    "start".into(),
                    serde_json::json!([node.start_line, node.start_col]),
                );
                obj.insert(
                    "end".into(),
                    serde_json::json!([node.end_line, node.end_col]),
                );
            }
            serde_json::Value::Object(obj)
        } else {
            let children: Vec<serde_json::Value> = node
                .children
                .iter()
                .map(|&cid| self.node_to_json_value(cid))
                .collect();
            let mut obj = serde_json::Map::new();
            obj.insert("name".into(), serde_json::json!(node.kind));
            obj.insert("children".into(), serde_json::Value::Array(children));
            obj.insert("id".into(), serde_json::json!(node.id));
            if node.start_line > 0 {
                obj.insert(
                    "start".into(),
                    serde_json::json!([node.start_line, node.start_col]),
                );
                obj.insert(
                    "end".into(),
                    serde_json::json!([node.end_line, node.end_col]),
                );
            }
            serde_json::Value::Object(obj)
        }
    }
}
