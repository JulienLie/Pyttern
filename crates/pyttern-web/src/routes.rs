//! Axum route handlers implementing the Pyttern OpenAPI 3.0.2 specification.

use std::collections::BTreeMap;
use std::path::PathBuf;
use std::sync::{Arc, RwLock};

use axum::extract::State;
use axum::http::{header, StatusCode};
use axum::response::{Html, IntoResponse, Response};
use axum::routing::{get, post};
use axum::{Json, Router};
use pyttern_core::language_processors::{Languages, Processor};
use pyttern_core::simulator::matcher::{Matcher, TraceStep};
use pyttern_core::simulator::pda::Pda;
use pyttern_core::{
    try_detect_language, validate_syntax, PatternCompiler, PatternNode, SubPatternCatalog,
};
use rayon::prelude::*;
use serde_json::{json, Value};
use tower_http::cors::CorsLayer;
use tower_http::services::ServeDir;

use crate::schemas::{
    BatchMatchRequest, BatchValidateRequest, MatchRequest, PatternOrCodeRequest, StepRequest,
    SubpatternCreateRequest, SubpatternDeleteRequest, SubpatternSummary, ValidateRequest,
};

/// Embedded copy of `swagger_template.yml` kept verbatim as the API contract.
pub const SWAGGER_YAML: &str = include_str!("../../../pyttern/visualizer/web/swagger_template.yml");

/// Shared thread-safe server state.
#[derive(Clone, Default)]
pub struct AppState {
    pub catalog: Arc<RwLock<SubPatternCatalog>>,
    pub last_trace: Arc<RwLock<Option<Vec<TraceStep>>>>,
    pub dist_dir: Option<PathBuf>,
}

impl AppState {
    pub fn with_dist_dir(dist_dir: PathBuf) -> Self {
        Self {
            catalog: Arc::new(RwLock::new(SubPatternCatalog::new())),
            last_trace: Arc::new(RwLock::new(None)),
            dist_dir: Some(dist_dir),
        }
    }
}

/// Build the complete Axum router with CORS, OpenAPI docs, `/api/*` endpoints, and `dist/` serving.
pub fn build_router(state: AppState) -> Router {
    let api_router = Router::new()
        .route("/", get(serve_index))
        .route("/macros", get(serve_index))
        .route("/subpatterns", get(serve_index))
        .route("/openapi.yaml", get(serve_openapi_yaml))
        .route("/apispec_1.json", get(serve_openapi_json))
        .route("/apidocs", get(serve_swagger_ui))
        .route("/apidocs/", get(serve_swagger_ui))
        .route("/api/validate", post(validate))
        .route("/api/pattern", post(pattern))
        .route("/api/code", post(code))
        .route("/api/match", post(match_code))
        .route("/api/batch_match", post(batch_match))
        .route("/api/batch_validate", post(batch_validate))
        .route("/api/step", post(step))
        .route(
            "/api/subpattern",
            get(list_subpatterns)
                .post(create_subpattern)
                .delete(delete_subpattern),
        )
        .route(
            "/api/macro",
            get(list_subpatterns)
                .post(create_subpattern)
                .delete(delete_subpattern),
        );

    let router = if let Some(ref dist) = state.dist_dir {
        if dist.is_dir() {
            api_router.fallback_service(ServeDir::new(dist))
        } else {
            api_router
        }
    } else {
        api_router
    };

    router.layer(CorsLayer::permissive()).with_state(state)
}

fn resolve_language(raw: Option<&str>, sample_code: &str) -> Result<Languages, String> {
    match raw.map(str::trim).filter(|s| !s.is_empty()) {
        Some(l) => Languages::parse_loose(l),
        None => try_detect_language(sample_code),
    }
}

async fn serve_index(State(state): State<AppState>) -> Response {
    if let Some(ref dist) = state.dist_dir {
        let idx = dist.join("index.html");
        if let Ok(html) = std::fs::read_to_string(&idx) {
            return Html(html).into_response();
        }
    }
    (
        StatusCode::OK,
        Html("<h1>Pyttern Web API</h1><p>OpenAPI docs at <a href=\"/apidocs/\">/apidocs/</a>.</p>"),
    )
        .into_response()
}

async fn serve_openapi_yaml() -> Response {
    (
        [(header::CONTENT_TYPE, "text/yaml; charset=utf-8")],
        SWAGGER_YAML,
    )
        .into_response()
}

async fn serve_openapi_json() -> Response {
    match serde_yaml::from_str::<Value>(SWAGGER_YAML) {
        Ok(val) => (StatusCode::OK, Json(val)).into_response(),
        Err(e) => (
            StatusCode::INTERNAL_SERVER_ERROR,
            format!("Failed to parse swagger_template.yml: {e}"),
        )
            .into_response(),
    }
}

async fn serve_swagger_ui() -> Html<&'static str> {
    Html(
        r#"<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8" />
  <title>Pyttern API Docs</title>
  <link rel="stylesheet" href="https://unpkg.com/swagger-ui-dist@5/swagger-ui.css" />
</head>
<body>
  <div id="swagger-ui"></div>
  <script src="https://unpkg.com/swagger-ui-dist@5/swagger-ui-bundle.js"></script>
  <script>
    window.onload = () => {
      SwaggerUIBundle({ url: '/apispec_1.json', dom_id: '#swagger-ui' });
    };
  </script>
</body>
</html>"#,
    )
}

async fn validate(Json(req): Json<ValidateRequest>) -> Json<Value> {
    if req.lang.trim().is_empty() {
        return match try_detect_language(&req.code) {
            Ok(_) => Json(json!({ "status": "ok" })),
            Err(msg) => Json(json!({ "status": "error", "message": msg })),
        };
    }

    let lang = match Languages::parse_loose(&req.lang) {
        Ok(l) => l,
        Err(e) => return Json(json!({ "status": "error", "message": e })),
    };

    match validate_syntax(&req.code, lang) {
        Ok(()) => Json(json!({ "status": "ok" })),
        Err(err) => Json(json!({ "status": "error", "message": err })),
    }
}

async fn pattern(
    State(state): State<AppState>,
    Json(req): Json<PatternOrCodeRequest>,
) -> Json<Value> {
    let lang = match resolve_language(req.lang.as_deref(), &req.code) {
        Ok(l) => l,
        Err(e) => return Json(json!({ "status": "error", "message": e })),
    };

    let proc = Processor::for_language(lang, true);
    let tree = match proc.generate_tree_from_code(&req.code) {
        Ok(t) => t,
        Err(e) => return Json(json!({ "status": "error", "message": e })),
    };

    let mut cat = state.catalog.read().unwrap().clone();
    let pdas = match proc.create_pda(&tree, &mut cat) {
        Ok(p) => p,
        Err(e) => return Json(json!({ "status": "error", "message": e })),
    };

    Json(json!({
        "status": "ok",
        "graph": {
            "GRAPH": Pda::map_to_swagger_json_value(&pdas),
            "TREE": tree.to_json_value(),
        }
    }))
}

async fn code(Json(req): Json<PatternOrCodeRequest>) -> Json<Value> {
    let lang = match resolve_language(req.lang.as_deref(), &req.code) {
        Ok(l) => l,
        Err(e) => return Json(json!({ "status": "error", "message": e })),
    };

    let proc = Processor::for_language(lang, true);
    match proc.generate_tree_from_code(&req.code) {
        Ok(tree) => Json(json!({
            "status": "ok",
            "graph": {
                "TREE": tree.to_json_value(),
            }
        })),
        Err(e) => Json(json!({ "status": "error", "message": e })),
    }
}

async fn match_code(State(state): State<AppState>, Json(req): Json<MatchRequest>) -> Json<Value> {
    let lang = match resolve_language(req.lang.as_deref(), &req.code) {
        Ok(l) => l,
        Err(e) => return Json(json!({ "status": "error", "message": e })),
    };

    let proc = Processor::for_language(lang, true);
    let pat_tree = match proc.generate_tree_from_code(&req.pattern) {
        Ok(t) => t,
        Err(e) => return Json(json!({ "status": "error", "message": e })),
    };
    let mut cat = state.catalog.read().unwrap().clone();
    let pdas = match proc.create_pda(&pat_tree, &mut cat) {
        Ok(p) => p,
        Err(e) => return Json(json!({ "status": "error", "message": e })),
    };
    let Some(main_pda) = pdas.get("__main__") else {
        return Json(json!({ "status": "error", "message": "Missing '__main__' PDA" }));
    };
    let code_tree = match proc.generate_tree_from_code(&req.code) {
        Ok(t) => t,
        Err(e) => return Json(json!({ "status": "error", "message": e })),
    };

    let (_, init_state, steps, n_steps) =
        Matcher::match_pda_with_trace(main_pda, &code_tree, code_tree.root, &cat);
    let match_states: Vec<usize> = steps
        .iter()
        .enumerate()
        .filter_map(|(i, s)| if s.matched { Some(i) } else { None })
        .collect();

    *state.last_trace.write().unwrap() = Some(steps);

    Json(json!({
        "status": "ok",
        "n_steps": n_steps,
        "state": init_state,
        "match_states": match_states,
    }))
}

async fn step(State(state): State<AppState>, Json(req): Json<StepRequest>) -> Response {
    let guard = state.last_trace.read().unwrap();
    let Some(ref trace) = *guard else {
        return (StatusCode::BAD_REQUEST, "Missing match data").into_response();
    };
    if req.step >= trace.len() {
        return (
            StatusCode::BAD_REQUEST,
            format!(
                "Step index {} out of bounds (len={})",
                req.step,
                trace.len()
            ),
        )
            .into_response();
    }

    let current = &trace[req.step];
    let prev = if req.step > 0 {
        Some(&trace[req.step - 1])
    } else {
        None
    };

    let prev_matches = prev.map(|p| p.matches.clone()).unwrap_or_default();
    let prev_stack = prev.map(|p| p.stack.as_str()).unwrap_or("");
    let messages: Vec<&'static str> = if current.matched {
        vec!["New match found"]
    } else {
        Vec::new()
    };
    let vars_json = serde_json::to_string(&current.variables).unwrap_or_else(|_| "[]".to_string());

    Json(json!({
        "status": "ok",
        "state": current.state,
        "current_matchings": current.matches,
        "previous_matchings": prev_matches,
        "messages": messages,
        "match": current.matched,
        "variables": vars_json,
        "current_stack": current.stack,
        "previous_stack": prev_stack,
        "code_pos": current.code_pos,
    }))
    .into_response()
}

async fn batch_match(
    State(state): State<AppState>,
    Json(req): Json<BatchMatchRequest>,
) -> Response {
    let items = req.codes.into_items();
    if items.is_empty() && req.lang.as_deref().unwrap_or("").trim().is_empty() {
        return Json(json!({})).into_response();
    }

    let sample = items.first().map(|c| c.code.as_str()).unwrap_or("");
    let lang = match resolve_language(req.lang.as_deref(), sample) {
        Ok(l) => l,
        Err(e) => return (StatusCode::BAD_REQUEST, format!("Error: {e}")).into_response(),
    };

    let cat = state.catalog.read().unwrap().clone();
    let mut compiler = PatternCompiler::with_language(lang, true, cat);
    let compiled: PatternNode = match compiler.compile_json(&req.compound_pattern) {
        Ok(p) => p,
        Err(e) => return (StatusCode::BAD_REQUEST, format!("Error: {e}")).into_response(),
    };

    let results: Vec<Value> = items
        .par_iter()
        .map(
            |item| match compiled.matches_code(&item.code, Some(false)) {
                Ok(match_res) => {
                    let mut leaf_map = BTreeMap::new();
                    for leaf in match_res.leaf_results() {
                        leaf_map.insert(leaf.name.clone(), leaf.matched);
                    }
                    json!({
                        "name": item.filename,
                        "match": match_res.matched,
                        "patternsMatchResults": leaf_map,
                    })
                }
                Err(e) => json!({
                    "name": item.filename,
                    "match": false,
                    "patternsMatchResults": {},
                    "error": e,
                }),
            },
        )
        .collect();

    Json(Value::Array(results)).into_response()
}

async fn batch_validate(Json(req): Json<BatchValidateRequest>) -> Response {
    if req.lang.trim().is_empty() {
        let Some(first) = req.codes.first() else {
            return Json(json!({ "status": "ok" })).into_response();
        };
        return match try_detect_language(&first.code) {
            Ok(_) => Json(json!({ "status": "ok" })).into_response(),
            Err(msg) => Json(json!({ "status": "error", "message": msg })).into_response(),
        };
    }

    let lang = match Languages::parse_loose(&req.lang) {
        Ok(l) => l,
        Err(e) => return (StatusCode::BAD_REQUEST, format!("Error: {e}")).into_response(),
    };

    let mut out = serde_json::Map::new();
    for item in &req.codes {
        match validate_syntax(&item.code, lang) {
            Ok(()) => {
                out.insert(
                    item.filename.clone(),
                    json!({ "status": "ok", "message": null }),
                );
            }
            Err(err) => {
                out.insert(
                    item.filename.clone(),
                    json!({ "status": "error", "message": err }),
                );
            }
        }
    }
    Json(Value::Object(out)).into_response()
}

async fn create_subpattern(
    State(state): State<AppState>,
    Json(req): Json<SubpatternCreateRequest>,
) -> Json<Value> {
    let mut cat = state.catalog.write().unwrap();
    match cat.load_string(&req.code, true) {
        Ok(names) if names.is_empty() => Json(json!({
            "status": "error",
            "message": "No subpattern found",
        })),
        Ok(names) => Json(json!({
            "status": "ok",
            "names": names,
        })),
        Err(e) => Json(json!({
            "status": "error",
            "message": e,
        })),
    }
}

async fn delete_subpattern(
    State(state): State<AppState>,
    Json(req): Json<SubpatternDeleteRequest>,
) -> Json<Value> {
    let mut cat = state.catalog.write().unwrap();
    if cat.remove(&req.name) {
        Json(json!({ "status": "ok" }))
    } else {
        Json(json!({
            "status": "error",
            "message": format!("No sub pattern called {}", req.name),
        }))
    }
}

async fn list_subpatterns(State(state): State<AppState>) -> Json<Value> {
    let cat = state.catalog.read().unwrap();
    let list: Vec<SubpatternSummary> = cat
        .definitions()
        .map(|d| SubpatternSummary {
            name: d.name.clone(),
            code: d.code.clone(),
        })
        .collect();
    Json(json!({
        "status": "ok",
        "subpatterns": list,
        "macros": list,
    }))
}
