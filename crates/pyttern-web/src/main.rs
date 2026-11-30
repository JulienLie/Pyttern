//! CLI entrypoint for the Pyttern Axum web server (`pyttern-web`).

use std::net::SocketAddr;
use std::path::PathBuf;

use pyttern_web::{build_router, AppState};

#[tokio::main]
async fn main() {
    let args: Vec<String> = std::env::args().collect();
    let mut host = std::env::var("PYTTERN_HOST").unwrap_or_else(|_| "0.0.0.0".to_string());
    let mut port = std::env::var("PYTTERN_PORT").unwrap_or_else(|_| "5000".to_string());
    let mut dist = std::env::var("PYTTERN_DIST_DIR")
        .ok()
        .map(PathBuf::from)
        .unwrap_or_else(|| PathBuf::from("pyttern/visualizer/web/dist"));

    let mut i = 1;
    while i < args.len() {
        match args[i].as_str() {
            "--host" if i + 1 < args.len() => {
                host = args[i + 1].clone();
                i += 2;
            }
            "--port" | "-p" if i + 1 < args.len() => {
                port = args[i + 1].clone();
                i += 2;
            }
            "--dist" if i + 1 < args.len() => {
                dist = PathBuf::from(&args[i + 1]);
                i += 2;
            }
            _ => i += 1,
        }
    }

    let addr: SocketAddr = format!("{host}:{port}")
        .parse()
        .expect("Invalid host:port address");
    let app = build_router(AppState::with_dist_dir(dist));
    let listener = tokio::net::TcpListener::bind(addr)
        .await
        .expect("Failed to bind pyttern-web listener");
    println!("Pyttern web API listening on http://{addr} (Swagger UI at /apidocs/)");
    axum::serve(listener, app)
        .await
        .expect("pyttern-web server error");
}
