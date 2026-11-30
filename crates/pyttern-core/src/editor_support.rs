//! Syntax validation, diagnostics, and language detection backed by Tree-sitter.
//!
//! Replaces `pyttern.pyttern_error_listener`, `pyttern.editor_support.run_diagnostics`,
//! and `pyttern.language_processors.language_utils`.

use std::path::Path;

use serde::{Deserialize, Serialize};
use tree_sitter::{Node, Parser};

use crate::language_processors::{Languages, Processor};

/// Detailed syntax error payload matching `/api/validate` and `/api/batch_validate` schemas.
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct SyntaxErrorDetail {
    pub line: usize,
    pub column: usize,
    pub symbol: String,
    pub msg: String,
}

impl std::fmt::Display for SyntaxErrorDetail {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(
            f,
            "line {}:{} at '{}': {}",
            self.line, self.column, self.symbol, self.msg
        )
    }
}

/// Validate `code` for syntax errors under `language`.
pub fn validate_syntax(code: &str, language: Languages) -> Result<(), SyntaxErrorDetail> {
    let normalized = match language {
        Languages::Python => format!("{}\n", code.trim()),
        Languages::Java => code.to_string(),
    };

    let mut parser = Parser::new();
    let ts_lang = match language {
        Languages::Python => tree_sitter_pyttern::LANGUAGE.into(),
        Languages::Java => tree_sitter_jattern::LANGUAGE.into(),
    };
    parser
        .set_language(&ts_lang)
        .map_err(|e| SyntaxErrorDetail {
            line: 1,
            column: 0,
            symbol: String::new(),
            msg: format!("Failed to load parser: {e}"),
        })?;

    let tree = parser
        .parse(&normalized, None)
        .ok_or_else(|| SyntaxErrorDetail {
            line: 1,
            column: 0,
            symbol: String::new(),
            msg: "Parser returned no parse tree".to_string(),
        })?;

    let root = tree.root_node();
    if !root.has_error() {
        return Ok(());
    }

    if let Some(err) = find_first_error(root, &normalized) {
        Err(err)
    } else {
        Err(SyntaxErrorDetail {
            line: 1,
            column: 0,
            symbol: "<EOF>".to_string(),
            msg: "Syntax error".to_string(),
        })
    }
}

fn find_first_error(node: Node<'_>, source: &str) -> Option<SyntaxErrorDetail> {
    if node.is_missing() {
        let pos = node.start_position();
        return Some(SyntaxErrorDetail {
            line: pos.row + 1,
            column: pos.column,
            symbol: "<EOF>".to_string(),
            msg: format!("missing {}", node.kind()),
        });
    }
    if node.is_error() {
        let pos = node.start_position();
        let text = source[node.start_byte()..node.end_byte()].trim();
        let symbol = if text.is_empty() {
            "<EOF>".to_string()
        } else {
            text.chars().take(32).collect()
        };
        return Some(SyntaxErrorDetail {
            line: pos.row + 1,
            column: pos.column,
            symbol: symbol.clone(),
            msg: format!("unexpected syntax near '{symbol}'"),
        });
    }
    let mut cursor = node.walk();
    if cursor.goto_first_child() {
        loop {
            if let Some(found) = find_first_error(cursor.node(), source) {
                return Some(found);
            }
            if !cursor.goto_next_sibling() {
                break;
            }
        }
    }
    None
}

/// Attempt to detect the language (`Python` or `Java`) by parsing `code` with each grammar.
pub fn try_detect_language(code: &str) -> Result<Languages, String> {
    for lang in [Languages::Python, Languages::Java] {
        let proc = Processor::for_language(lang, true);
        if proc.generate_tree_from_code(code).is_ok() {
            return Ok(lang);
        }
    }
    Err("Cannot recognize the language".to_string())
}

/// Infer the language from a file extension (`.py`, `.pyt`, `.java`, `.jav`, `.jat`).
pub fn determine_language_from_path(path: &Path) -> Option<Languages> {
    let ext = path.extension()?.to_str()?.to_ascii_lowercase();
    match ext.as_str() {
        "py" | "pyt" => Some(Languages::Python),
        "java" | "jav" | "jat" => Some(Languages::Java),
        _ => None,
    }
}
