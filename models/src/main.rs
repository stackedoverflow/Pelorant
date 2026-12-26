use std::collections::HashMap;
use std::io::{IsTerminal, Read, Write};

use pelorant_models::{http, service::App};
use tracing_subscriber::EnvFilter;

#[tokio::main]
async fn main() -> std::process::ExitCode {
    let env: HashMap<String, String> = std::env::vars_os()
        .filter_map(|(k, v)| Some((k.into_string().ok()?, v.into_string().ok()?)))
        .collect();
    let addr = env
        .get("PELORANT_MODELS_ADDR")
        .cloned()
        .unwrap_or_else(|| "0.0.0.0:8090".into());
    if std::env::args().nth(1).as_deref() == Some("healthcheck") {
        return healthcheck(&addr);
    }
    let filter = EnvFilter::try_from_default_env().unwrap_or_else(|_| EnvFilter::new("info"));
    tracing_subscriber::fmt()
        .with_env_filter(filter)
        .with_ansi(std::io::stdout().is_terminal())
        .init();
    match run(env, &addr).await {
        Ok(()) => std::process::ExitCode::SUCCESS,
        Err(message) => {
            tracing::error!("{message}");
            std::process::ExitCode::FAILURE
        }
    }
}

async fn run(env: HashMap<String, String>, addr: &str) -> Result<(), String> {
    let path = env
        .get("PELORANT_MODELS_CONFIG")
        .map_or("config/models.toml", String::as_str);
    let text = std::fs::read_to_string(path)
        .map_err(|e| format!("cannot read settings {path}: {}", e.kind()))?;
    let app = App::new(&text, env)?;
    let listener = tokio::net::TcpListener::bind(addr)
        .await
        .map_err(|e| format!("cannot listen on {addr}: {}", e.kind()))?;
    let local = listener.local_addr().map_err(|e| e.to_string())?;
    tracing::info!(address = %local, "listening");
    app.batches.clone().spawn_poller(app.clone());
    // In-flight calls are dropped after a short wait. Their reservations settle at the full amount.
    let router = http::router(app);
    let server = axum::serve(listener, router).with_graceful_shutdown(stop_signal());
    tokio::select! {
        result = server => result.map_err(|e| e.to_string()),
        () = async { stop_signal().await; tokio::time::sleep(std::time::Duration::from_secs(10)).await } => Ok(()),
    }
}

async fn stop_signal() {
    use tokio::signal::unix::{SignalKind, signal};
    match signal(SignalKind::terminate()) {
        Ok(mut term) => tokio::select! {
            _ = term.recv() => {}
            _ = tokio::signal::ctrl_c() => {}
        },
        Err(_) => {
            let _ = tokio::signal::ctrl_c().await;
        }
    }
}

/// For container health checks, since the image has no shell or curl.
fn healthcheck(addr: &str) -> std::process::ExitCode {
    let port = addr.rsplit(':').next().unwrap_or("8090");
    let ok = || -> std::io::Result<bool> {
        let mut stream = std::net::TcpStream::connect(format!("127.0.0.1:{port}"))?;
        stream.set_read_timeout(Some(std::time::Duration::from_secs(3)))?;
        stream.write_all(b"GET /healthz HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n")?;
        let mut head = [0u8; 12];
        stream.read_exact(&mut head)?;
        Ok(&head == b"HTTP/1.1 200")
    };
    if matches!(ok(), Ok(true)) {
        std::process::ExitCode::SUCCESS
    } else {
        std::process::ExitCode::FAILURE
    }
}
