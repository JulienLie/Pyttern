"""
Editor support module for Pyttern.

Provides reusable auto-completion and syntax diagnostic services for
pattern files and subpattern definitions.
"""

from __future__ import annotations

import re
from typing import Any

import tree_sitter
from loguru import logger

from .language_processors.languages import Languages
from .language_processors.registry import get_language_spec, get_ts_parser

# Pyttern-specific wildcard completion items
PYTTERN_WILDCARDS: list[dict[str, str]] = [
    {
        "label": "?",
        "kind": "keyword",
        "detail": "simple wildcard",
        "documentation": "Matches exactly 1 element (variable, expression, statement, etc.).",
    },
    {
        "label": "?name",
        "kind": "keyword",
        "detail": "named wildcard",
        "documentation": "Matches 1 element and binds it to `name`.",
    },
    {
        "label": "?*",
        "kind": "keyword",
        "detail": "sequence wildcard",
        "documentation": "Matches zero or more elements.",
    },
    {
        "label": "?:",
        "kind": "keyword",
        "detail": "body wildcard",
        "documentation": "Matches a node that has a block/body (e.g., `if`, `for`).",
    },
    {
        "label": "?:*",
        "kind": "keyword",
        "detail": "deep body wildcard",
        "documentation": "Matches a body at any level of indentation.",
    },
    {
        "label": "?<...>",
        "kind": "keyword",
        "detail": "contains wildcard",
        "documentation": "Matches if the inner pattern is found anywhere within the node.",
    },
    {
        "label": "?$(...)",
        "kind": "keyword",
        "detail": "sub-pattern call",
        "documentation": "Calls a sub-pattern defined elsewhere.",
    },
    {
        "label": "?{n, m}",
        "kind": "keyword",
        "detail": "range wildcard",
        "documentation": "Matches between `n` and `m` elements in a sequence.",
    },
]

# Subpattern inline call structures for pattern code
PATTERN_SUBPATTERNS: list[dict[str, str]] = [
    {
        "label": "$&Name(args)",
        "kind": "keyword",
        "detail": "AND sub-pattern",
        "documentation": "AND operator. All internal transformations must match.",
    },
    {
        "label": "$|Name(args)",
        "kind": "keyword",
        "detail": "OR sub-pattern",
        "documentation": "OR operator. At least one internal transformation must match.",
    },
    {
        "label": "$#",
        "kind": "keyword",
        "detail": "transformation label",
        "documentation": "A label for a specific transformation branch/version of the pattern logic.",
    },
]

# Subpattern definition skeletons for subpattern files (.myt)
SUBPATTERN_SKELETONS: list[dict[str, str]] = [
    {
        "label": "$&SubPatternName(?arg)\n\n$# TransformationName\n?arg",
        "kind": "keyword",
        "detail": "default AND sub-pattern implementation",
        "documentation": "A default skeleton for an AND sub-pattern where all transformations must match.",
    },
    {
        "label": "$|SubPatternName(?arg)\n\n$# TransformationName\n?arg",
        "kind": "keyword",
        "detail": "default OR sub-pattern implementation",
        "documentation": "A default skeleton for an OR sub-pattern where at least one transformation must match.",
    },
    {
        "label": "$!SubPatternName(?arg)\n\n$# TransformationName\n?arg",
        "kind": "keyword",
        "detail": "default NOT sub-pattern implementation",
        "documentation": "A default skeleton for a NOT sub-pattern where no transformations should match.",
    },
    {
        "label": "$#",
        "kind": "keyword",
        "detail": "transformation label",
        "documentation": "A label for a specific transformation branch/version of the pattern logic.",
    },
]

# Pyttern API keywords
PYTTERN_API: list[dict[str, str]] = [
    {
        "label": "match_files",
        "kind": "function",
        "detail": "pyttern.match_files",
        "documentation": "Matches patterns against files.\n\n`match_files(pattern_file, code_file, lang='python')`",
    },
    {
        "label": "PytternMatcher",
        "kind": "class",
        "detail": "pyttern.PytternMatcher",
        "documentation": "Main matcher class for matching trees.\n\n`matcher = PytternMatcher(match_details=True)`",
    },
    {
        "label": "get_processor",
        "kind": "function",
        "detail": "pyttern.language_processors.get_processor",
        "documentation": "Retrieves the processor instance for a specific language (e.g. 'python', 'java').",
    },
    {
        "label": "parse_diagnostics",
        "kind": "function",
        "detail": "PythonProcessor.parse_diagnostics",
        "documentation": "Parses code and returns a list of diagnostic dictionaries for syntax errors.",
    },
    {
        "label": "generate_tree_from_code",
        "kind": "function",
        "detail": "PythonProcessor.generate_tree_from_code",
        "documentation": "Generates a pruned parse tree from Python/Pyttern code.",
    },
]

PYTHON_KEYWORDS_LIST: list[str] = [
    "False", "None", "True", "and", "as", "assert", "async", "await", "break",
    "class", "continue", "def", "del", "elif", "else", "except", "finally",
    "for", "from", "global", "if", "import", "in", "is", "lambda", "nonlocal",
    "not", "or", "pass", "raise", "return", "try", "while", "with", "yield"
]

PYTHON_KEYWORDS: list[dict[str, str]] = [
    {
        "label": kw,
        "kind": "keyword" if kw not in ("True", "False", "None") else "constant",
        "detail": "python keyword" if kw not in ("True", "False", "None") else "python constant",
        "documentation": f"Standard Python {'constant' if kw in ('True', 'False', 'None') else 'keyword'}.",
    }
    for kw in PYTHON_KEYWORDS_LIST
]


def extract_local_definitions(lines: list[str]) -> list[dict[str, str]]:
    """Extract local function and variable names from document lines."""
    local_functions: set[str] = set()
    local_variables: set[str] = set()

    for line_str in lines:
        func_match = re.search(r'\bdef\s+([a-zA-Z_]\w*)', line_str)
        if func_match:
            local_functions.add(func_match.group(1))
            continue

        class_match = re.search(r'\bclass\s+([a-zA-Z_]\w*)', line_str)
        if class_match:
            local_variables.add(class_match.group(1))
            continue

        var_matches = re.findall(r'\b([a-zA-Z_]\w*)\s*=(?!=)', line_str)
        for var in var_matches:
            if var not in PYTHON_KEYWORDS_LIST:
                local_variables.add(var)

    suggestions: list[dict[str, str]] = []
    for func in sorted(local_functions):
        suggestions.append({
            "label": func,
            "kind": "function",
            "detail": "local function",
            "documentation": f"Function `{func}` defined in the current document.",
        })
    for var in sorted(local_variables):
        suggestions.append({
            "label": var,
            "kind": "variable",
            "detail": "local variable/class",
            "documentation": f"Variable/class `{var}` defined in the current document.",
        })

    return suggestions


def get_editor_completions(
    code: str,
    line: int,
    character: int,
    mode: str = "pattern",
) -> list[dict[str, str]]:
    """
    Computes code completion items at a specific cursor position.

    :param code: Full text of document.
    :param line: 0-indexed line.
    :param character: 0-indexed character offset.
    :param mode: 'pattern' for pattern files or 'subpattern' for subpattern files.
    :return: Filtered list of completion items.
    """
    lines = code.split('\n')
    if line < 0 or line >= len(lines):
        return []

    current_line = lines[line]
    if character < 0 or character > len(current_line):
        return []

    prefix_line = current_line[:character]
    if mode == "subpattern":
        match = re.search(r'(\?[:*<{,a-zA-Z0-9$]*|\$[&|!#a-zA-Z0-9]*|[a-zA-Z_]\w*)$', prefix_line)
    else:
        match = re.search(r'(\?[:*<{,a-zA-Z0-9$]*|\$[&|#a-zA-Z0-9]*|[a-zA-Z_]\w*)$', prefix_line)
    prefix = match.group(1) if match else ""

    local_suggestions = extract_local_definitions(lines)

    if mode == "subpattern":
        candidates = PYTTERN_WILDCARDS + SUBPATTERN_SKELETONS + PYTHON_KEYWORDS + local_suggestions
    else:
        candidates = PYTTERN_WILDCARDS + PATTERN_SUBPATTERNS + PYTTERN_API + PYTHON_KEYWORDS + local_suggestions

    prefix_lower = prefix.lower()
    filtered: list[dict[str, str]] = []
    for item in candidates:
        label = item["label"]
        if label.startswith('?') or label.startswith('$'):
            if label.startswith(prefix):
                filtered.append(item)
        else:
            if prefix.startswith('?') or prefix.startswith('$'):
                continue
            if label.lower().startswith(prefix_lower):
                filtered.append(item)

    return filtered


def _collect_ts_errors(
    node: tree_sitter.Node,
    source_bytes: bytes,
    errors: list[dict[str, Any]],
) -> None:
    if node.is_missing:
        row, col = node.start_point
        errors.append(
            {
                "line": row + 1,
                "column": col,
                "end_line": row + 1,
                "end_column": col + 1,
                "severity": "error",
                "message": f"missing {node.type}",
                "msg": f"missing {node.type}",
            }
        )
        return
    if node.is_error:
        srow, scol = node.start_point
        erow, ecol = node.end_point
        snippet = source_bytes[node.start_byte : node.end_byte].decode("utf-8", errors="replace").strip()
        sym = snippet[:32] if snippet else "<EOF>"
        errors.append(
            {
                "line": srow + 1,
                "column": scol,
                "end_line": erow + 1,
                "end_column": max(ecol, scol + 1),
                "severity": "error",
                "message": f"unexpected syntax near '{sym}'",
                "msg": f"unexpected syntax near '{sym}'",
            }
        )
        return
    cursor = node.walk()
    if cursor.goto_first_child():
        while True:
            child = cursor.node
            if child is not None and child.has_error:
                _collect_ts_errors(child, source_bytes, errors)
            if not cursor.goto_next_sibling():
                break


def run_diagnostics(
    code: str,
    entry_rule: str = "file_input",
    language: str | Languages = Languages.PYTHON,
) -> list[dict[str, Any]]:
    """
    Runs Tree-sitter syntax diagnostics on the given code.

    :param code: Source code.
    :param entry_rule: Legacy entry rule name (kept for API compatibility).
    :param language: Target language name, alias, or ``Languages`` member.
    :return: List of diagnostic dictionaries.
    """
    spec = get_language_spec(language)
    code_normalized = spec.syntax.normalize_source(code)
    source_bytes = code_normalized.encode("utf-8")

    logger.debug(f"Parsing code for diagnostics (rule={entry_rule}, lang={spec.name})")
    parser = get_ts_parser(spec.name)
    tree = parser.parse(source_bytes)
    root = tree.root_node

    errors: list[dict[str, Any]] = []
    if root.has_error:
        _collect_ts_errors(root, source_bytes, errors)
        if not errors:
            errors.append(
                {
                    "line": 1,
                    "column": 0,
                    "end_line": 1,
                    "end_column": 1,
                    "severity": "error",
                    "message": "Syntax error",
                }
            )

    logger.debug(f"Diagnostics complete, errors found: {len(errors)}")
    return errors
