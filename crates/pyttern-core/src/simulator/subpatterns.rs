//! Subpattern simulation operators (`AND`, `OR`, `NOT`) and call evaluation.
//!
//! Mirrors `pyttern.simulator.subpatterns`.
//!
//! Key formalism invariants:
//! - `AND`: combines candidates across sibling index ranges without requiring identical
//!   starting offsets, enforcing disjoint bindings for distinct variables at the same index,
//!   and advancing past the last matched statement (`max_idx + 1` when `is_stmt`).
//! - `OR`: positive branches evaluate via `eval_base` across sibling offsets; branches
//!   invoking a `NOT` subpattern anchor at `siblings[0]`.
//! - `NOT`: zero-width negative lookahead bounded prior to the earliest forbidden match.

use std::collections::{BTreeMap, BTreeSet};

use crate::language_processors::PythonProcessor;
use crate::simulator::configuration::Environment;
use crate::simulator::matcher::Matcher;
use crate::simulator::pda::transition::TransitionCondition;
use crate::simulator::pda::Pda;
use crate::subpattern::catalog::SubPatternCatalog;
use crate::subpattern::subpattern::{SubPatternCallContext, SubPatternDef, SubPatternKind};
use crate::tree::{NodeId, TreeArena};

pub fn get_siblings(tree: &TreeArena, node_id: NodeId) -> Vec<NodeId> {
    tree.siblings_from(node_id)
}

pub fn search(
    tau: &Pda,
    siblings: &[NodeId],
    m_sub: &Environment,
    catalog: &SubPatternCatalog,
    tree: &TreeArena,
) -> BTreeSet<(Environment, usize)> {
    let mut results = BTreeSet::new();
    for (i, &node_id) in siblings.iter().enumerate() {
        let match_set = Matcher::match_pda(tau, tree, node_id, false, Some(m_sub), catalog);
        for m in match_set.matches {
            results.insert((m.environment, i));
        }
    }
    results
}

pub fn eval_base(
    tau: &Pda,
    siblings: &[NodeId],
    m_sub: &Environment,
    catalog: &SubPatternCatalog,
    tree: &TreeArena,
) -> BTreeSet<(Environment, usize)> {
    let mut results = BTreeSet::new();
    let p = siblings.len().saturating_sub(1);
    let is_stmt = !siblings.is_empty() && tree.is_stmt(siblings[0]);

    for (m_out, i) in search(tau, siblings, m_sub, catalog, tree) {
        let start_k = if is_stmt { i + 1 } else { i };
        let end_k = if is_stmt { p + 1 } else { p };
        for k in start_k..end_k {
            results.insert((m_out.clone(), k));
        }
    }
    results
}

pub fn not_operator(
    transformations: &BTreeMap<String, Pda>,
    siblings: &[NodeId],
    m_sub: &Environment,
    p: usize,
    catalog: &SubPatternCatalog,
    tree: &TreeArena,
) -> BTreeSet<(Environment, usize)> {
    let mut all_matches = BTreeSet::new();
    for tau in transformations.values() {
        all_matches.extend(search(tau, siblings, m_sub, catalog, tree));
    }

    let k_limit = all_matches.iter().map(|(_, i)| *i).min().unwrap_or(p + 1);

    let mut results = BTreeSet::new();
    for k in 0..k_limit {
        results.insert((m_sub.clone(), k));
    }
    results
}

pub fn tau_calls_not(tau: &Pda, catalog: &SubPatternCatalog) -> bool {
    for state in 0..tau.num_states {
        for tr in tau.get_transitions(state) {
            if let TransitionCondition::Call(call_tr) = &tr.condition {
                if let Some(called) = catalog.get(&call_tr.subpattern_name) {
                    if called.kind == SubPatternKind::Not {
                        return true;
                    }
                }
            }
        }
    }
    false
}

pub fn or_operator(
    transformations: &BTreeMap<String, Pda>,
    siblings: &[NodeId],
    m_sub: &Environment,
    p: usize,
    catalog: &SubPatternCatalog,
    tree: &TreeArena,
) -> BTreeSet<(Environment, usize)> {
    let mut results = BTreeSet::new();
    let is_stmt = !siblings.is_empty() && tree.is_stmt(siblings[0]);

    for tau in transformations.values() {
        if tau_calls_not(tau, catalog) {
            if let Some(&first) = siblings.first() {
                let match_set = Matcher::match_pda(tau, tree, first, false, Some(m_sub), catalog);
                let start_k = if is_stmt { 1 } else { 0 };
                let end_k = if is_stmt { p + 1 } else { p };
                for m in match_set.matches {
                    for k in start_k..end_k {
                        results.insert((m.environment.clone(), k));
                    }
                }
            }
        } else {
            results.extend(eval_base(tau, siblings, m_sub, catalog, tree));
        }
    }
    results
}

pub fn and_operator(
    transformations: &BTreeMap<String, Pda>,
    siblings: &[NodeId],
    m_sub: &Environment,
    p: usize,
    catalog: &SubPatternCatalog,
    tree: &TreeArena,
) -> BTreeSet<(Environment, usize)> {
    let mut results = BTreeSet::new();
    let is_stmt = !siblings.is_empty() && tree.is_stmt(siblings[0]);
    let all_matches: Vec<Vec<(Environment, usize)>> = transformations
        .values()
        .map(|tau| {
            search(tau, siblings, m_sub, catalog, tree)
                .into_iter()
                .collect()
        })
        .collect();

    if all_matches.is_empty() || all_matches.iter().any(|m| m.is_empty()) {
        return results;
    }

    let mut combo: Vec<&(Environment, usize)> = Vec::with_capacity(all_matches.len());
    cartesian_and(&all_matches, 0, &mut combo, p, is_stmt, tree, &mut results);
    results
}

fn cartesian_and<'a>(
    lists: &'a [Vec<(Environment, usize)>],
    depth: usize,
    combo: &mut Vec<&'a (Environment, usize)>,
    p: usize,
    is_stmt: bool,
    tree: &TreeArena,
    results: &mut BTreeSet<(Environment, usize)>,
) {
    if depth == lists.len() {
        // Check disjoint bindings for distinct variables matched at the same sibling index.
        for a in 0..combo.len() {
            for b in (a + 1)..combo.len() {
                if combo[a].1 == combo[b].1 {
                    let e1 = &combo[a].0.mapping;
                    let e2 = &combo[b].0.mapping;
                    for (k1, v1) in e1 {
                        let Some(id1) = v1 else { continue };
                        for (k2, v2) in e2 {
                            let Some(id2) = v2 else { continue };
                            if k1 != k2 && id1 == id2 {
                                return;
                            }
                        }
                    }
                }
            }
        }

        let mut merged = Environment::empty();
        for (env, _) in combo.iter() {
            match merged.merge(env, tree) {
                Some(next) => merged = next,
                None => return,
            }
        }

        let max_idx = combo.iter().map(|(_, idx)| *idx).max().unwrap_or(0);
        let start_k = if is_stmt { max_idx + 1 } else { max_idx };
        for k in start_k..=p {
            results.insert((merged.clone(), k));
        }
        return;
    }

    for item in &lists[depth] {
        combo.push(item);
        cartesian_and(lists, depth + 1, combo, p, is_stmt, tree, results);
        combo.pop();
    }
}

pub fn eval_operator(
    op: SubPatternKind,
    transformations: &BTreeMap<String, Pda>,
    tree: &TreeArena,
    node_id: NodeId,
    m_sub: &Environment,
    catalog: &SubPatternCatalog,
) -> BTreeSet<(Environment, usize)> {
    let siblings = get_siblings(tree, node_id);
    let p = siblings.len().saturating_sub(1);
    match op {
        SubPatternKind::Or => or_operator(transformations, &siblings, m_sub, p, catalog, tree),
        SubPatternKind::And => and_operator(transformations, &siblings, m_sub, p, catalog, tree),
        SubPatternKind::Not => not_operator(transformations, &siblings, m_sub, p, catalog, tree),
    }
}

#[allow(clippy::too_many_arguments)]
pub fn call_subpattern(
    subpattern: &SubPatternDef,
    tree: &TreeArena,
    current_node: NodeId,
    caller_env: &Environment,
    args: &[String],
    catalog: &SubPatternCatalog,
    context_type: Option<&str>,
    call_id: Option<usize>,
) -> Vec<(Environment, usize)> {
    let subpattern_name = &subpattern.name;
    let ctx_kind = context_type.unwrap_or_else(|| tree.node(current_node).kind.as_str());

    let owned_trans: BTreeMap<String, Pda>;
    let transformations =
        if let Some(cached) = catalog.get_compiled(subpattern_name, ctx_kind, call_id) {
            cached
        } else if let Some(cached) = catalog.get_compiled(
            subpattern_name,
            tree.node(current_node).kind.as_str(),
            call_id,
        ) {
            cached
        } else if let Some(any_cached) = catalog.find_any_compiled(subpattern_name) {
            any_cached
        } else {
            // Fallback compile on the fly (e.g., when a subpattern calls another subpattern without pre-cache)
            let mut local_cat = catalog.clone();
            let is_stmt = tree.is_stmt(current_node);
            let ctx = SubPatternCallContext {
                ast_ctx_kind: ctx_kind.to_string(),
                is_statement_site: is_stmt,
                is_parameter_site: tree
                    .parent(current_node)
                    .is_some_and(|p| tree.node(p).kind == "parameters"),
                body_stmts: None,
                args: args.to_vec(),
                call_id,
            };
            let processor = PythonProcessor::default();
            match local_cat.get_or_compile(subpattern_name, &ctx, &processor) {
                Ok(compiled) => {
                    owned_trans = compiled;
                    &owned_trans
                }
                Err(_) => return Vec::new(),
            }
        };

    let m_sub = if subpattern.body_var.is_some() {
        let mut map = caller_env.mapping.clone();
        for arg in args {
            map.entry(arg.clone()).or_insert(None);
        }
        Environment::from_map(map)
    } else {
        let mut map = BTreeMap::new();
        for u in &subpattern.args_order {
            map.insert(u.clone(), None);
        }
        for (formal, caller_arg) in subpattern.args_order.iter().zip(args.iter()) {
            if let Some(bound) = caller_env.get(caller_arg) {
                map.insert(formal.clone(), Some(bound));
            }
        }
        Environment::from_map(map)
    };

    let results = eval_operator(
        subpattern.kind,
        transformations,
        tree,
        current_node,
        &m_sub,
        catalog,
    );
    if results.is_empty() {
        return Vec::new();
    }

    let mut new_envs = Vec::with_capacity(results.len());
    for (new_env, k) in results {
        let merged = match subpattern.kind {
            SubPatternKind::Not => Some(caller_env.clone()),
            _ if subpattern.body_var.is_some() => {
                let filtered: BTreeMap<String, Option<NodeId>> = new_env
                    .mapping
                    .into_iter()
                    .filter(|(var, _)| !var.starts_with("__"))
                    .collect();
                caller_env.merge(&Environment::from_map(filtered), tree)
            }
            _ => {
                let mut exported = BTreeMap::new();
                for (caller_arg, formal) in args.iter().zip(subpattern.args_order.iter()) {
                    if let Some(val) = new_env.mapping.get(formal) {
                        exported.insert(caller_arg.clone(), *val);
                    }
                }
                for (var, val) in new_env.mapping {
                    if !subpattern.args_order.contains(&var) {
                        exported.insert(var, val);
                    }
                }
                caller_env.merge(&Environment::from_map(exported), tree)
            }
        };

        if let Some(final_env) = merged {
            new_envs.push((final_env, k));
        }
    }

    new_envs
}
