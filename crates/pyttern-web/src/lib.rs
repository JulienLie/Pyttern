//! Pure Rust Axum web API server preserving `swagger_template.yml`.

pub mod routes;
pub mod schemas;

pub use routes::{build_router, AppState, SWAGGER_YAML};
