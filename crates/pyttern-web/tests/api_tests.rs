use std::path::PathBuf;

use axum::body::Body;
use axum::http::{Request, StatusCode};
use http_body_util::BodyExt;
use pyttern_web::{build_router, AppState};
use serde_json::{json, Value};
use tower::ServiceExt;

async fn post_json(app: axum::Router, uri: &str, payload: Value) -> (StatusCode, Value) {
    let req = Request::builder()
        .method("POST")
        .uri(uri)
        .header("content-type", "application/json")
        .body(Body::from(payload.to_string()))
        .unwrap();
    let resp = app.oneshot(req).await.unwrap();
    let status = resp.status();
    let bytes = resp.into_body().collect().await.unwrap().to_bytes();
    let parsed = serde_json::from_slice(&bytes)
        .unwrap_or(Value::String(String::from_utf8_lossy(&bytes).to_string()));
    (status, parsed)
}

#[tokio::test]
async fn test_openapi_endpoints() {
    let app = build_router(AppState::default());

    let req_yaml = Request::builder()
        .uri("/openapi.yaml")
        .body(Body::empty())
        .unwrap();
    let resp_yaml = app.clone().oneshot(req_yaml).await.unwrap();
    assert_eq!(resp_yaml.status(), StatusCode::OK);

    let req_json = Request::builder()
        .uri("/apispec_1.json")
        .body(Body::empty())
        .unwrap();
    let resp_json = app.clone().oneshot(req_json).await.unwrap();
    assert_eq!(resp_json.status(), StatusCode::OK);
    let body = resp_json.into_body().collect().await.unwrap().to_bytes();
    let spec: Value = serde_json::from_slice(&body).unwrap();
    assert_eq!(spec["openapi"], "3.0.2");
    assert_eq!(spec["info"]["title"], "Pyttern API");
}

#[tokio::test]
async fn test_batch_match_success() {
    let app = build_router(AppState::default());
    let data_path = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join("..")
        .join("..")
        .join("tests")
        .join("api")
        .join("data.json");
    let data: Value = serde_json::from_str(&std::fs::read_to_string(data_path).unwrap()).unwrap();

    let (status, result) = post_json(app, "/api/batch_match", data).await;
    assert_eq!(status, StatusCode::OK);
    let arr = result.as_array().unwrap();
    assert_eq!(arr.len(), 2);

    for r in arr {
        let pmr = r["patternsMatchResults"].as_object().unwrap();
        assert_eq!(pmr.len(), 2);
        let ok_ret = pmr["okreturn.pyt"].as_bool().unwrap();
        let early_ret = pmr["earlyreturn.pyt"].as_bool().unwrap();
        assert_eq!(r["match"].as_bool().unwrap(), (!ok_ret) && early_ret);
    }
}

#[tokio::test]
async fn test_validate_python_and_java() {
    let app = build_router(AppState::default());

    let (status, ok_py) = post_json(
        app.clone(),
        "/api/validate",
        json!({"code": "def foo(): pass", "lang": "python"}),
    )
    .await;
    assert_eq!(status, StatusCode::OK);
    assert_eq!(ok_py["status"], "ok");

    let (status, err_py) = post_json(
        app.clone(),
        "/api/validate",
        json!({"code": "def foo(", "lang": "python"}),
    )
    .await;
    assert_eq!(status, StatusCode::OK);
    assert_eq!(err_py["status"], "error");
    assert!(err_py["message"]["line"].is_u64());
    assert!(err_py["message"]["column"].is_u64());
    assert!(err_py["message"]["symbol"].is_string());
    assert!(!err_py["message"]["msg"].as_str().unwrap().is_empty());

    let (status, ok_java) = post_json(
        app,
        "/api/validate",
        json!({"code": "class Main { void f() {} }", "lang": "java"}),
    )
    .await;
    assert_eq!(status, StatusCode::OK);
    assert_eq!(ok_java["status"], "ok");
}

#[tokio::test]
async fn test_pattern_code_match_and_step() {
    let app = build_router(AppState::default());

    let (status, pat_res) = post_json(
        app.clone(),
        "/api/pattern",
        json!({"code": "a = ?", "lang": "python"}),
    )
    .await;
    assert_eq!(status, StatusCode::OK);
    assert_eq!(pat_res["status"], "ok");
    assert!(pat_res["graph"]["GRAPH"]["__main__"].is_object());
    assert!(pat_res["graph"]["TREE"]["children"].is_array());

    let (status, code_res) = post_json(
        app.clone(),
        "/api/code",
        json!({"code": "x = 42", "lang": "python"}),
    )
    .await;
    assert_eq!(status, StatusCode::OK);
    assert_eq!(code_res["status"], "ok");
    assert!(code_res["graph"]["TREE"].is_object());

    let (status, match_res) = post_json(
        app.clone(),
        "/api/match",
        json!({"code": "x = 42", "pattern": "? = ?", "lang": "python"}),
    )
    .await;
    assert_eq!(status, StatusCode::OK);
    assert_eq!(match_res["status"], "ok");
    assert!(match_res["n_steps"].as_u64().unwrap() > 0);
    assert!(!match_res["match_states"].as_array().unwrap().is_empty());

    let (status, step_res) = post_json(app, "/api/step", json!({"step": 0})).await;
    assert_eq!(status, StatusCode::OK);
    assert_eq!(step_res["status"], "ok");
    assert!(step_res["current_matchings"].is_array());
    assert!(step_res["code_pos"].is_array());
}

#[tokio::test]
async fn test_batch_validate_and_subpattern_lifecycle() {
    let app = build_router(AppState::default());

    let (status, bv_res) = post_json(
        app.clone(),
        "/api/batch_validate",
        json!({
            "codes": [
                {"filename": "ok.py", "code": "x = 1"},
                {"filename": "bad.py", "code": "def broken("}
            ],
            "lang": "python"
        }),
    )
    .await;
    assert_eq!(status, StatusCode::OK);
    assert_eq!(bv_res["ok.py"]["status"], "ok");
    assert_eq!(bv_res["bad.py"]["status"], "error");

    let (status, create_res) = post_json(
        app.clone(),
        "/api/subpattern",
        json!({"code": "$|Incr(?x)\n$# aug\n?x += 1\n"}),
    )
    .await;
    assert_eq!(status, StatusCode::OK);
    assert_eq!(create_res["status"], "ok");
    assert!(create_res["names"]
        .as_array()
        .unwrap()
        .contains(&json!("Incr")));

    let req_get = Request::builder()
        .uri("/api/subpattern")
        .body(Body::empty())
        .unwrap();
    let resp_get = app.clone().oneshot(req_get).await.unwrap();
    let list_val: Value =
        serde_json::from_slice(&resp_get.into_body().collect().await.unwrap().to_bytes()).unwrap();
    assert!(list_val["subpatterns"]
        .as_array()
        .unwrap()
        .iter()
        .any(|s| s["name"] == "Incr"));

    let req_del = Request::builder()
        .method("DELETE")
        .uri("/api/subpattern")
        .header("content-type", "application/json")
        .body(Body::from(json!({"name": "Incr"}).to_string()))
        .unwrap();
    let resp_del = app.clone().oneshot(req_del).await.unwrap();
    assert_eq!(resp_del.status(), StatusCode::OK);

    let req_get2 = Request::builder()
        .uri("/api/subpattern")
        .body(Body::empty())
        .unwrap();
    let resp_get2 = app.clone().oneshot(req_get2).await.unwrap();
    let list_val2: Value =
        serde_json::from_slice(&resp_get2.into_body().collect().await.unwrap().to_bytes()).unwrap();
    assert!(!list_val2["subpatterns"]
        .as_array()
        .unwrap()
        .iter()
        .any(|s| s["name"] == "Incr"));

    for uri in ["/", "/macros", "/subpatterns", "/apidocs/", "/api/macro"] {
        let req = Request::builder().uri(uri).body(Body::empty()).unwrap();
        let resp = app.clone().oneshot(req).await.unwrap();
        assert_eq!(resp.status(), StatusCode::OK, "Expected 200 for {uri}");
    }
}
