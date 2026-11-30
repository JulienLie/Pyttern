//! Subpattern definitions, call contexts, and CST body/variable transformation helpers.
//!
//! Mirrors `pyttern.subpattern.SubPattern`.

use std::collections::{BTreeMap, HashSet};

use crate::simulator::pda::transition::{CallTransition, Transition, TransitionCondition};
use crate::simulator::pda::Pda;
use crate::tree::{NodeId, TreeArena};

/// Logical combination operator for a subpattern definition.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash)]
pub enum SubPatternKind {
    And,
    Or,
    Not,
}

impl SubPatternKind {
    pub fn as_str(self) -> &'static str {
        match self {
            SubPatternKind::And => "AND",
            SubPatternKind::Or => "OR",
            SubPatternKind::Not => "NOT",
        }
    }
}

/// Formal argument declaration in a subpattern header (`?arg` or `?arg = default`).
#[derive(Clone, Debug)]
pub struct SubPatternArg {
    pub name: String,
    pub has_default: bool,
}

/// A parsed subpattern definition (from a `.myt` file or string).
#[derive(Clone, Debug)]
pub struct SubPatternDef {
    pub name: String,
    pub kind: SubPatternKind,
    /// Ordered formal argument definitions.
    pub args: Vec<SubPatternArg>,
    pub args_order: Vec<String>,
    /// Optional body wildcard parameter name (from `:?body`).
    pub body_var: Option<String>,
    /// Raw source text of the subpattern definition.
    pub code: String,
    /// Named transformation branches (`$# branch_name`) as detached [`TreeArena`]s.
    pub transformations: BTreeMap<String, TreeArena>,
}

impl SubPatternDef {
    /// Validate that the required number of non-optional arguments are supplied.
    pub fn check_args_count(&self, provided_args: &[String]) -> Result<(), String> {
        let required = self.args.iter().filter(|a| !a.has_default).count();
        if provided_args.len() < required {
            return Err(format!(
                "Subpattern {} requires at least {} arguments, but got {}",
                self.name,
                required,
                provided_args.len()
            ));
        }
        Ok(())
    }

    /// Emit a [`CallTransition`] in `pda` from `starting_state` and return the new target state.
    pub fn generate_pda_call(
        &self,
        pda: &mut Pda,
        args: Vec<String>,
        starting_state: usize,
        context_type: Option<String>,
        call_id: Option<usize>,
    ) -> Result<usize, String> {
        self.check_args_count(&args)?;
        let next_state = pda.new_state();
        pda.add_transition(Transition::new(
            starting_state,
            Vec::new(),
            TransitionCondition::Call(CallTransition {
                subpattern_name: self.name.clone(),
                args,
                context_type,
                call_id,
            }),
            Vec::new(),
            next_state,
            Vec::new(),
        ));
        Ok(next_state)
    }
}

/// Context passed when compiling a subpattern at a call site.
#[derive(Clone, Debug)]
pub struct SubPatternCallContext {
    /// CST kind at the call site (e.g. `"block"`, `"while_statement"`, `"parameters"`).
    pub ast_ctx_kind: String,
    /// True when the call site sits at statement position (`module` or `block` child).
    pub is_statement_site: bool,
    /// True when the call site sits inside `parameters`.
    pub is_parameter_site: bool,
    /// Detached statements from the caller's `compound_call_wildcard` body, if any.
    pub body_stmts: Option<Vec<TreeArena>>,
    /// Argument variable names passed at the call site.
    pub args: Vec<String>,
    /// Unique call site identifier for internal wildcard isolation.
    pub call_id: Option<usize>,
}

/// Return true if `stmt_id` in `arena` represents a placeholder `?body_var` statement.
pub fn is_body_var_stmt(arena: &TreeArena, stmt_id: NodeId, body_var: &str) -> bool {
    let mut curr = stmt_id;
    loop {
        let n = arena.node(curr);
        if n.kind == "var_wildcard" {
            let name = n
                .text
                .trim()
                .strip_prefix('?')
                .unwrap_or(n.text.trim())
                .trim();
            return name == body_var;
        }
        if n.children.len() == 1 {
            curr = n.children[0];
        } else {
            return false;
        }
    }
}

/// Substitute `?body_var` statements inside `arena` with clones of `body_stmts`.
///
/// Mirrors `pyttern.subpattern.SubPattern.substitute_body`.
pub fn substitute_body(
    arena: &mut TreeArena,
    node_id: NodeId,
    body_stmts: &[TreeArena],
    body_var: &str,
) -> bool {
    let mut substituted = false;

    if arena.node(node_id).kind == "block" {
        let old_children = arena.nodes[node_id].children.clone();
        let mut new_children = Vec::with_capacity(old_children.len() + body_stmts.len());
        for child_id in old_children {
            if is_body_var_stmt(arena, child_id, body_var) {
                substituted = true;
                for stmt_arena in body_stmts {
                    let cloned_id = arena.clone_subtree_from(stmt_arena, stmt_arena.root);
                    arena.nodes[cloned_id].parent = Some(node_id);
                    new_children.push(cloned_id);
                }
            } else {
                new_children.push(child_id);
            }
        }
        arena.nodes[node_id].children = new_children;
    }

    let children = arena.nodes[node_id].children.clone();
    for cid in children {
        if substitute_body(arena, cid, body_stmts, body_var) {
            substituted = true;
        }
    }
    substituted
}

/// Prepare a transformation branch CST for a specific call site:
/// isolate internal wildcards, rename parameters, substitute body statements, and prune/adapt to site.
pub fn prepare_transformation_tree(
    subpattern: &SubPatternDef,
    trans_arena: &TreeArena,
    context: &SubPatternCallContext,
) -> Result<TreeArena, String> {
    let mut arena = trans_arena.clone();

    if let Some(body_var) = &subpattern.body_var {
        let Some(body_stmts) = &context.body_stmts else {
            return Err(format!(
                "Subpattern '{}' requires a body wildcard '(?{body_var})', but no body was provided at call site.",
                subpattern.name
            ));
        };

        let formal_params: HashSet<String> = subpattern.args_order.iter().cloned().collect();
        let call_id = context.call_id.unwrap_or(0);
        let root = arena.root;
        arena.isolate_internal_wildcards(root, &formal_params, Some(body_var), call_id);

        let mut param_to_arg = Vec::new();
        for (caller_arg, formal_param) in context.args.iter().zip(subpattern.args_order.iter()) {
            if caller_arg != formal_param {
                param_to_arg.push((formal_param.clone(), caller_arg.clone()));
            }
        }
        arena.rename_vars(root, &param_to_arg);

        if !body_stmts.is_empty() {
            if is_body_var_stmt(&arena, root, body_var) && body_stmts.len() == 1 {
                arena = body_stmts[0].clone();
            } else {
                substitute_body(&mut arena, root, body_stmts, body_var);
            }
        }
    } else if context.body_stmts.is_some() {
        return Err(format!(
            "Subpattern '{}' does not accept a body, but a body was provided.",
            subpattern.name
        ));
    }

    // Adapt the transformation root to match the call site's CST context:
    // - At parameter sites (e.g. `def ?a(?$IntAndStr(?int, ?str)):`), adapt `?int: int`
    //   (`expression_statement -> assignment(left, ':', type)`) to `typed_parameter(left, type)`,
    //   or bare `?int` to `identifier`/`var_wildcard`.
    // - At expression sites (e.g. `while ?$Comp(?i, ?n):`), unwrap `expression_statement` to its
    //   inner expression (`comparison_operator`, `binary_operator`, etc.).
    // - At statement sites, keep statement-level nodes (`expression_statement`, `for_statement`, etc.).
    if context.is_parameter_site {
        if arena.node(arena.root).kind == "expression_statement"
            && arena.node(arena.root).children.len() == 1
        {
            let inner = arena.node(arena.root).children[0];
            arena = arena.extract_subtree_arena(inner);
        }
        if arena.node(arena.root).kind == "assignment" {
            let root = arena.root;
            let has_type = arena.node(root).children.iter().any(|&cid| {
                arena.node(cid).field_name.as_deref() == Some("type")
                    || arena.node(cid).kind == "type"
            });
            if has_type {
                let filtered: Vec<NodeId> = arena
                    .node(root)
                    .children
                    .iter()
                    .copied()
                    .filter(|&cid| {
                        let c = arena.node(cid);
                        c.field_name.as_deref() == Some("left")
                            || c.field_name.as_deref() == Some("type")
                            || c.kind == "type"
                    })
                    .collect();
                arena.nodes[root].kind = "typed_parameter".to_string();
                arena.nodes[root].children = filtered;
            } else if let Some(&left) = arena.node(root).children.first() {
                arena = arena.extract_subtree_arena(left);
            }
        }
    } else if !context.is_statement_site
        && arena.node(arena.root).kind == "expression_statement"
        && arena.node(arena.root).children.len() == 1
    {
        let inner = arena.node(arena.root).children[0];
        arena = arena.extract_subtree_arena(inner);
    }

    arena.recompute_sibling_indices(arena.root);
    Ok(arena)
}
