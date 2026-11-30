//! Subpattern definitions (`.myt`), parser, body substitution, and catalog.

pub mod catalog;
pub mod parser;
#[allow(clippy::module_inception)]
pub mod subpattern;

pub use catalog::SubPatternCatalog;
pub use parser::parse_subpatterns_from_str;
pub use subpattern::{SubPatternCallContext, SubPatternDef, SubPatternKind};
