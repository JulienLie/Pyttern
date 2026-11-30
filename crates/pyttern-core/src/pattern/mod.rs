//! High-level pattern compilation and matching API (`PatternCompiler`, `CompiledPattern`, `CompositePattern`, `PytternMatcher`, `MatchResult`).

pub mod compiled;
pub mod compiler;
pub mod composite;
pub mod matcher;
pub mod result;

pub use compiled::CompiledPattern;
pub use compiler::PatternCompiler;
pub use composite::{CompositeOp, CompositePattern, PatternNode};
pub use matcher::PytternMatcher;
pub use result::{Match, MatchResult, MatchSet, NodeSpan, ResolvedMatch};
