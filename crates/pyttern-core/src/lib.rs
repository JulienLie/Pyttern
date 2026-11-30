//! Core compiled-PDA pattern matching engine for Pyttern.
//!
//! This crate mirrors the architecture of the Python `pyttern` package:
//! - [`tree`]: Flat arena representation of `tree-sitter-pyttern` CSTs with O(1) PDA navigation.
//! - [`language_processors`]: Parsing and AST/CST preprocessing (e.g. type annotation pruning).
//! - [`pytternfsm`]: Tree pruning and CST-to-PDA compilation (`GenericToPda` / `PythonToPda`).
//! - [`simulator`]: Formal Pushdown Automaton `(Q, T, Γ, δ, q0, qf)` model, configurations,
//!   environments, subpattern operators (`AND`, `OR`, `NOT`), and `Matcher`.
//! - [`subpattern`]: Subpattern definitions (`.myt`), parser, body substitution, and catalog.
//! - [`pattern`]: High-level `PatternCompiler`, `CompiledPattern`, and `MatchResult` APIs.

pub mod editor_support;
pub mod language_processors;
pub mod pattern;
pub mod pytternfsm;
pub mod simulator;
pub mod subpattern;
pub mod tree;

pub use editor_support::{
    determine_language_from_path, try_detect_language, validate_syntax, SyntaxErrorDetail,
};
pub use language_processors::{JavaProcessor, Languages, Processor, PythonProcessor};
pub use pattern::compiled::CompiledPattern;
pub use pattern::compiler::PatternCompiler;
pub use pattern::composite::{CompositeOp, CompositePattern, PatternNode};
pub use pattern::matcher::PytternMatcher;
pub use pattern::result::{Match, MatchResult, MatchSet, NodeSpan, ResolvedMatch};
pub use simulator::matcher::TraceStep;
pub use subpattern::catalog::SubPatternCatalog;
