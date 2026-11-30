//! Language processors for parsing and preprocessing Python source and Pyttern patterns.

pub mod python_processor;
pub mod type_annotation_pruner;

pub use python_processor::PythonProcessor;
pub use type_annotation_pruner::TypeAnnotationPruner;
