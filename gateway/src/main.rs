use std::sync::Arc;
use std::time::Duration;

use pelorant_gateway::app::{App, Budgets, Settings};
use pelorant_gateway::canonical::unhex;
use pelorant_gateway::http;
use tracing_subscriber::EnvFilter;

#[tokio::main]
async fn main() -> std::process::ExitCode {
    let addr = var("PELORANT_GATEWAY_ADDR").unwrap_or_else(|_| "0.0.0.0:8080".to_owned());
    if std::env::args().nth(1).as_deref() == Some("healthcheck") {
        return healthcheck(&addr);
    }
    let filter = EnvFilter::try_from_default_env().unwrap_or_else(|_| EnvFilter::new("info"));
    tracing_subscriber::fmt()
        .json()
        .with_env_filter(filter)
        .init();
    match run(&addr).await {
        Ok(()) => std::process::ExitCode::SUCCESS,
        Err(message) => {
            tracing::error!("{message}");
            std::process::ExitCode::FAILURE
        }
    }
}

fn var(name: &str) -> Result<String, String> {
    std::env::var(name).map_err(|_| format!("set {name}"))
}

/// A secret from the file a variable names. Errors never show the path's content.
fn file(name: &str) -> Result<String, String> {
    let path = var(name)?;
    std::fs::read_to_string(&path)
        .map(|s| s.trim().to_owned())
        .map_err(|e| format!("cannot read the file named by {name}: {}", e.kind()))
}

fn key(name: &str) -> Result<Vec<u8>, String> {
    unhex(&file(name)?).ok_or_else(|| format!("the file named by {name} must hold hex"))
}

/// A whole number from the environment, or `default` when the variable is not set.
fn number<T: std::str::FromStr>(name: &str, default: T) -> Result<T, String> {
    match var(name) {
        Ok(v) => v
            .parse()
            .map_err(|_| format!("{name} must be a whole number")),
        Err(_) => Ok(default),
    }
}

fn settings() -> Result<Settings, String> {
    Ok(Settings {
        database_url: var("PELORANT_DATABASE_URL")?,
        database_password: file("PELORANT_DATABASE_PASSWORD_FILE")?,
        database_connections: number("PELORANT_DATABASE_CONNECTIONS", 16)?,
        qdrant_url: var("PELORANT_QDRANT_URL")?,
        qdrant_key: file("PELORANT_QDRANT_KEY_FILE")?,
        files_url: var("PELORANT_S3_URL")?,
        files_bucket: var("PELORANT_S3_BUCKET").unwrap_or_else(|_| "pelorant".to_owned()),
        files_access: file("PELORANT_S3_ACCESS_FILE")?,
        files_secret: file("PELORANT_S3_SECRET_FILE")?,
        master_key: key("PELORANT_OBJECT_MASTER_KEY_FILE")?,
        models_url: var("PELORANT_MODELS_URL")?,
        models_token: file("MODELS_TOKEN_FILE")?,
        token_public: key("PELORANT_TOKEN_PUBLIC_KEY_FILE")?,
        deadline: Duration::from_millis(number("PELORANT_DEADLINE_MS", 30_000)?),
        budgets: Budgets::default(),
        budget: var("PELORANT_LIVE_BUDGET").unwrap_or_else(|_| "other".to_owned()),
        // With no such budget in the model layer's settings, a paid call for an eval is refused.
        eval_budget: var("PELORANT_EVAL_BUDGET").unwrap_or_else(|_| "eval".to_owned()),
        cache_bytes: number("PELORANT_CACHE_BYTES", 64 * 1024 * 1024)?,
        cache_keep: Duration::from_secs(number("PELORANT_CACHE_SECONDS", 300)?),
        user_requests_per_minute: number("PELORANT_USER_REQUESTS_PER_MINUTE", 120)?,
        org_requests_per_minute: number("PELORANT_ORG_REQUESTS_PER_MINUTE", 1_200)?,
        telemetry_url: var("PELORANT_OTLP_URL").ok().filter(|v| !v.is_empty()),
    })
}

async fn run(addr: &str) -> Result<(), String> {
    let app: Arc<App> = App::start(settings()?).await?;
    let listener = tokio::net::TcpListener::bind(addr)
        .await
        .map_err(|e| format!("cannot listen on {addr}: {}", e.kind()))?;
    tracing::info!(address = addr, "listening");
    let router = http::router(app.clone());
    let server = axum::serve(listener, router).with_graceful_shutdown(stop_signal());
    tokio::select! {
        result = server => result.map_err(|e| e.to_string())?,
        () = async { stop_signal().await; tokio::time::sleep(Duration::from_secs(10)).await } => {}
    }
    // Answers already sent still owe their record.
    app.writer.drain(Duration::from_secs(10)).await;
    if let Some(telemetry) = &app.telemetry {
        telemetry.close(Duration::from_secs(3)).await;
    }
    Ok(())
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
    use std::io::{Read, Write};
    let port = addr.rsplit(':').next().unwrap_or("8080");
    let ok = || -> std::io::Result<bool> {
        let mut stream = std::net::TcpStream::connect(format!("127.0.0.1:{port}"))?;
        stream.set_read_timeout(Some(Duration::from_secs(3)))?;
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
