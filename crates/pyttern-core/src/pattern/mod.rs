//! High-level pattern compilation and matching API (`PatternCompiler`, `CompiledPattern`, `MatchResult`).

pub mod compiled;
pub mod compiler;
pub mod result;

pub use compiled::CompiledPattern;
pub use compiler::PatternCompiler;
pub use result::{Match, MatchResult, MatchSet, NodeSpan};
