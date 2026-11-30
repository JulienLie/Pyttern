//! Subpattern definition parser for `.myt` files using `tree-sitter-pyttern`.
//!
//! Mirrors `pyttern.subpattern.subpattern_parser` and `subpattern_visitor`.

use std::collections::BTreeMap;
use std::fs;
use std::path::Path;

use crate::tree::{NodeId, TreeArena};

use super::subpattern::{SubPatternArg, SubPatternDef, SubPatternKind};

/// Parse all subpattern definitions from a `.myt` source string.
pub fn parse_subpatterns_from_str(code: &str) -> Result<Vec<SubPatternDef>, String> {
    let normalized = format!("{}\n", code.trim());
    let arena = TreeArena::parse(&normalized)?;
    let mut defs = Vec::new();

    for &child_id in &arena.node(arena.root).children {
        if arena.node(child_id).kind == "subpattern_statements" {
            defs.push(extract_subpattern(&arena, child_id)?);
        }
    }
    Ok(defs)
}

/// Parse all subpattern definitions from a `.myt` file.
pub fn parse_subpatterns_from_file(path: &Path) -> Result<Vec<SubPatternDef>, String> {
    let content = fs::read_to_string(path)
        .map_err(|e| format!("Failed to read subpattern file {}: {e}", path.display()))?;
    parse_subpatterns_from_str(&content)
}

fn extract_subpattern(arena: &TreeArena, stmts_id: NodeId) -> Result<SubPatternDef, String> {
    let stmts_node = arena.node(stmts_id);
    let def_id = stmts_node
        .children
        .iter()
        .copied()
        .find(|&cid| arena.node(cid).kind == "subpattern_definition")
        .ok_or_else(|| "Missing subpattern_definition inside subpattern_statements".to_string())?;

    let (name, kind, args, body_var) = extract_header(arena, def_id)?;
    let args_order: Vec<String> = args.iter().map(|a| a.name.clone()).collect();

    let mut transformations = BTreeMap::new();
    for &cid in &stmts_node.children {
        if arena.node(cid).kind == "transformation" {
            let (t_name, stmt_arena) = extract_transformation(arena, cid)?;
            transformations.insert(t_name, stmt_arena);
        }
    }

    Ok(SubPatternDef {
        name,
        kind,
        args,
        args_order,
        body_var,
        code: arena.text(stmts_id).trim().to_string(),
        transformations,
    })
}

fn extract_header(
    arena: &TreeArena,
    def_id: NodeId,
) -> Result<(String, SubPatternKind, Vec<SubPatternArg>, Option<String>), String> {
    let inner_id = arena
        .node(def_id)
        .children
        .iter()
        .copied()
        .find(|&cid| arena.node(cid).is_named)
        .ok_or_else(|| "Empty subpattern_definition".to_string())?;

    let inner = arena.node(inner_id);
    if inner.kind == "compound_subpattern" {
        let simple_id = inner
            .children
            .iter()
            .copied()
            .find(|&cid| arena.node(cid).kind == "simple_subpattern")
            .ok_or_else(|| "Missing simple_subpattern inside compound_subpattern".to_string())?;
        let (name, kind, args) = extract_simple_header(arena, simple_id)?;

        let body_id = inner
            .children
            .iter()
            .copied()
            .find(|&cid| arena.node(cid).kind == "block")
            .ok_or_else(|| "Missing body wildcard after ':' in compound_subpattern".to_string())?;
        let body_text = arena.text(body_id).trim();
        let body_var = body_text
            .strip_prefix('?')
            .unwrap_or(body_text)
            .trim()
            .to_string();
        Ok((name, kind, args, Some(body_var)))
    } else if inner.kind == "simple_subpattern" {
        let (name, kind, args) = extract_simple_header(arena, inner_id)?;
        Ok((name, kind, args, None))
    } else {
        Err(format!(
            "Unexpected subpattern header node '{}'",
            inner.kind
        ))
    }
}

fn extract_simple_header(
    arena: &TreeArena,
    simple_id: NodeId,
) -> Result<(String, SubPatternKind, Vec<SubPatternArg>), String> {
    let simple = arena.node(simple_id);

    let type_id = simple
        .children
        .iter()
        .copied()
        .find(|&cid| arena.node(cid).kind == "subpattern_type")
        .ok_or_else(|| "Missing subpattern_type".to_string())?;
    let kind = match arena.text(type_id).trim() {
        "&" => SubPatternKind::And,
        "|" => SubPatternKind::Or,
        "!" => SubPatternKind::Not,
        other => return Err(format!("Unknown subpattern operator: {other}")),
    };

    let name_id = simple
        .children
        .iter()
        .copied()
        .find(|&cid| arena.node(cid).field_name.as_deref() == Some("name"))
        .ok_or_else(|| "Missing subpattern name".to_string())?;
    let name = arena.text(name_id).trim().to_string();

    let mut args = Vec::new();
    if let Some(args_id) = simple
        .children
        .iter()
        .copied()
        .find(|&cid| arena.node(cid).kind == "subpattern_args")
    {
        for &arg_id in &arena.node(args_id).children {
            if arena.node(arg_id).kind == "subpattern_arg" {
                args.push(extract_arg(arena, arg_id)?);
            }
        }
    }

    Ok((name, kind, args))
}

fn extract_arg(arena: &TreeArena, arg_id: NodeId) -> Result<SubPatternArg, String> {
    let arg = arena.node(arg_id);
    let param_id = arg
        .children
        .iter()
        .copied()
        .find(|&cid| arena.node(cid).is_named)
        .ok_or_else(|| "Empty subpattern_arg".to_string())?;
    let raw = arena.text(param_id).trim();
    let name = raw.strip_prefix('?').unwrap_or(raw).trim().to_string();
    let has_default = arg
        .children
        .iter()
        .any(|&cid| !arena.node(cid).is_named && arena.text(cid).trim() == "=");
    Ok(SubPatternArg { name, has_default })
}

fn extract_transformation(
    arena: &TreeArena,
    trans_id: NodeId,
) -> Result<(String, TreeArena), String> {
    let trans = arena.node(trans_id);
    let name_id = trans
        .children
        .iter()
        .copied()
        .find(|&cid| arena.node(cid).field_name.as_deref() == Some("name"))
        .ok_or_else(|| "Missing transformation name".to_string())?;
    let name = arena.text(name_id).trim().to_string();

    let stmt_id = trans
        .children
        .iter()
        .copied()
        .find(|&cid| cid != name_id && arena.node(cid).is_named)
        .ok_or_else(|| format!("Missing statement body in transformation '{name}'"))?;

    let stmt_arena = arena.extract_subtree_arena(stmt_id);
    Ok((name, stmt_arena))
}
