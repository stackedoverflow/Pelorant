//! Load at a fixed request rate. Requests leave on a timetable whether or not earlier ones
//! have come back, and latency counts from the time each was due, so a slow gateway can't hide
//! its delay. Run by hand; writes a run file under `evals/runs/gateway-load/`:
//! `scripts/heavy cargo test --release -p pelorant-gateway --test it -- --ignored load_at --nocapture`

use std::collections::HashMap;
use std::process::Command;
use std::sync::atomic::{AtomicBool, Ordering};
use std::time::Duration;

use pelorant_gateway::app::Budgets;
use serde_json::{Value, json};
use tokio::time::Instant;

use crate::harness::{Gateway, Options, parse_events};
use crate::stub::{Script, Step};
use crate::world::{self, Org, doc};

const QUESTION: &str = "How many weeks of parental leave do staff get?";
const SECONDS: u64 = 60;
/// The stub's made-up delays. They are not estimates of any provider.
const EMBED_MS: u64 = 20;
const RERANK_MS: u64 = 40;
const ANSWER_MS: u64 = 200;

#[derive(Clone, Copy, PartialEq)]
enum Kind {
    /// Every question is new.
    New,
    /// One question over and over, with the answer cache on.
    Repeated,
    /// New questions while the live release is swapped every half second.
    Swapping,
}

struct Sent {
    /// Microseconds from the start of the run: when due, how late it left, and from due to the
    /// last byte.
    due: u64,
    late: u64,
    latency: u64,
    status: u16,
    trace_id: String,
    outcome: String,
    release: String,
}

fn sysctl(name: &str) -> String {
    command("sysctl", &["-n", name])
}

fn command(name: &str, args: &[&str]) -> String {
    Command::new(name)
        .args(args)
        .output()
        .map(|o| String::from_utf8_lossy(&o.stdout).trim().to_owned())
        .unwrap_or_default()
}

fn percentiles(mut us: Vec<u64>) -> Value {
    us.sort_unstable();
    if us.is_empty() {
        return Value::Null;
    }
    let at = |p: usize| us[(us.len() - 1) * p / 1000];
    json!({ "p50": at(500), "p95": at(950), "p99": at(990), "p999": at(999), "max": at(1000) })
}

async fn send(g: &Gateway, a: &Org, token: &str, question: String) -> (u16, String) {
    let body = json!({ "domain_id": a.domain_id, "question": question });
    let response = g
        .http
        .post(format!("{}/v1/ask", g.url))
        .bearer_auth(token)
        .json(&body)
        .send()
        .await;
    match response {
        Ok(r) => (r.status().as_u16(), r.text().await.unwrap_or_default()),
        Err(_) => (0, String::new()),
    }
}

/// One run at `rate` requests a second.
async fn run(g: &std::sync::Arc<Gateway>, a: &std::sync::Arc<Org>, rate: u64, kind: Kind) -> Value {
    let token = std::sync::Arc::new(g.token(a, a.member));
    let strict = world::manifest(400_000, 900, 7, "answer");
    let second = if kind == Kind::Swapping {
        world::add_release(&g.services(), a, 2, &strict).await
    } else {
        String::new()
    };
    let failed_before = g.app.writer.counters.failed.load(Ordering::SeqCst);
    let load_before = sysctl("vm.loadavg");
    let done = std::sync::Arc::new(AtomicBool::new(false));
    let swapper = (kind == Kind::Swapping).then(|| {
        let (g, a, done, second) = (g.clone(), a.clone(), done.clone(), second.clone());
        tokio::spawn(async move {
            let mut swaps = 0u32;
            while !done.load(Ordering::SeqCst) {
                tokio::time::sleep(Duration::from_millis(500)).await;
                let next = if swaps.is_multiple_of(2) {
                    &second
                } else {
                    &a.release_id
                };
                g.sql(format!(
                    "UPDATE domain_traffic SET live_release = '{next}' WHERE org_id = '{}'",
                    a.org_id
                ))
                .await;
                swaps += 1;
            }
            swaps
        })
    });
    let start = Instant::now();
    let requests: Vec<_> = (0..rate * SECONDS)
        .map(|n| {
            let (g, a, token) = (g.clone(), a.clone(), token.clone());
            let due = Duration::from_micros(n * 1_000_000 / rate);
            tokio::spawn(async move {
                tokio::time::sleep_until(start + due).await;
                let late = (start.elapsed().saturating_sub(due)).as_micros() as u64;
                let question = match kind {
                    Kind::Repeated => QUESTION.to_owned(),
                    _ => format!("{QUESTION} {rate}-{n}"),
                };
                let (status, body) = send(&g, &a, &token, question).await;
                let latency = (start.elapsed().saturating_sub(due)).as_micros() as u64;
                let events: HashMap<_, _> = parse_events(&body).into_iter().collect();
                let text = |e: &str, path: &str| {
                    events
                        .get(e)
                        .and_then(|d| d.pointer(path))
                        .and_then(Value::as_str)
                        .unwrap_or_default()
                        .to_owned()
                };
                Sent {
                    due: due.as_micros() as u64,
                    late,
                    latency,
                    status,
                    trace_id: text("accepted", "/trace_id"),
                    outcome: format!("{}{}", text("done", "/outcome"), text("error", "/code")),
                    release: text("accepted", "/release/id"),
                }
            })
        })
        .collect();
    let mut sent = Vec::new();
    for r in requests {
        sent.push(r.await.unwrap());
    }
    let wall = start.elapsed();
    done.store(true, Ordering::SeqCst);
    let swaps = match swapper {
        Some(s) => Some(s.await.unwrap()),
        None => None,
    };
    let draining = Instant::now();
    g.app.writer.drain(Duration::from_secs(300)).await;
    let drained = draining.elapsed();

    type Row = (uuid::Uuid, i64, i64, String, bool, bool);
    let rows: Vec<Row> = sqlx::query_as(
        "SELECT trace_id, total_us, (record->>'upstream_wait_us')::bigint, release_id, \
         record ? 'cached_from', degraded FROM traces",
    )
    .fetch_all(&g.owner)
    .await
    .unwrap();
    let rows: HashMap<String, Row> = rows.into_iter().map(|r| (r.0.to_string(), r)).collect();
    let (mut own, mut total, mut waited) = (Vec::new(), Vec::new(), Vec::new());
    let (mut missing, mut mixed, mut cached, mut degraded) = (0, 0, 0, 0);
    let mut releases = HashMap::<&str, u64>::new();
    let samples: Vec<Value> = sent
        .iter()
        .map(|s| {
            let row = rows.get(&s.trace_id);
            if let Some(r) = row {
                total.push(r.1 as u64);
                waited.push(r.2 as u64);
                own.push((r.1 - r.2) as u64);
                mixed += u64::from(r.3 != s.release);
                cached += u64::from(r.4);
                degraded += u64::from(r.5);
                *releases.entry(&s.release).or_default() += 1;
            } else {
                missing += 1;
            }
            json!([
                s.due,
                s.late,
                s.latency,
                s.status,
                row.map(|r| r.1),
                row.map(|r| r.2)
            ])
        })
        .collect();
    let mut outcomes = HashMap::<String, u64>::new();
    for s in &sent {
        *outcomes
            .entry(format!("{} {}", s.status, s.outcome))
            .or_default() += 1;
    }
    json!({
        "requests_per_second": rate,
        "kind": match kind {
            Kind::New => "new questions, answer cache off",
            Kind::Repeated => "one question repeated, answer cache on",
            Kind::Swapping => "new questions while the live release is swapped, answer cache off",
        },
        "requests": sent.len(),
        "seconds": wall.as_secs_f64(),
        "outcomes": outcomes,
        "degraded": degraded,
        "served_from_cache": cached,
        "release_swaps": swaps,
        "answers_by_release": releases.values().collect::<Vec<_>>(),
        "release_differs_between_stream_and_record": mixed,
        "requests_with_no_stored_trace": missing,
        "traces_failed_to_write": g.app.writer.counters.failed.load(Ordering::SeqCst) - failed_before,
        "files_failed_to_store": g.app.writer.counters.failed_files.load(Ordering::SeqCst),
        "trace_queue_drain_ms": drained.as_millis() as u64,
        "load_average_before": load_before,
        "load_average_after": sysctl("vm.loadavg"),
        "from_due_to_last_byte_us": percentiles(sent.iter().map(|s| s.latency).collect()),
        "sent_late_us": percentiles(sent.iter().map(|s| s.late).collect()),
        "gateway_total_us": percentiles(total),
        "waiting_for_others_us": percentiles(waited),
        "gateway_own_us": percentiles(own),
        "sample_columns": ["due_us", "late_us", "latency_us", "status", "total_us", "upstream_wait_us"],
        "samples": samples,
    })
}

async fn gateway(cache_bytes: u64) -> (std::sync::Arc<Gateway>, std::sync::Arc<Org>) {
    let g = Gateway::with(Options {
        // As a deployment has them: the defaults of `main.rs`.
        database_connections: 16,
        deadline_ms: 30_000,
        budgets: Budgets::default(),
        cache_bytes,
        user_requests_per_minute: 1_000_000,
        org_requests_per_minute: 1_000_000,
        ..Options::default()
    })
    .await;
    let texts: Vec<String> = (0..20)
        .map(|n| format!("Parental leave is 18 weeks for staff in office {n}."))
        .collect();
    let docs: Vec<_> = texts.iter().map(|t| doc("Leave", t)).collect();
    let a = g.organisation(&docs).await;
    let pause = Step::Sleep(ANSWER_MS / 2);
    g.stub.set(Script {
        embed_delay_ms: EMBED_MS,
        rerank_delay_ms: RERANK_MS,
        steps: vec![
            pause.clone(),
            Step::Delta("18 weeks [1].".to_owned()),
            pause,
            Step::Delta(" Ask HR to book it [2].".to_owned()),
            Step::Done("stop"),
        ],
        ..Script::default()
    });
    (std::sync::Arc::new(g), std::sync::Arc::new(a))
}

/// What listing the readable documents costs as a domain grows: the answer cache does it once
/// for every question it may serve.
async fn readable_mark() -> Value {
    let g = Gateway::start().await;
    let a = g
        .organisation(&[doc("Leave", "Parental leave is 18 weeks.")])
        .await;
    let identity = g.app.verifier.identify(&g.token(&a, a.member)).unwrap();
    let scope = g
        .app
        .verifier
        .scope(&g.app.db, &identity, a.domain_id, Duration::from_secs(30))
        .await
        .unwrap();
    let mut sizes = Vec::new();
    let mut held = 1;
    for documents in [100u32, 1_000, 10_000] {
        g.sql(format!(
            "INSERT INTO documents (org_id, document_id, domain_id, external_id, title, family, \
             access_groups) SELECT '{o}', gen_random_uuid(), '{d}', 'bulk-' || n, 'Bulk', 'bulk', \
             ARRAY['{g}'::uuid] FROM generate_series({held} + 1, {documents}) n; ANALYZE documents",
            o = a.org_id,
            d = a.domain_id,
            g = a.groups[0]
        ))
        .await;
        held = documents;
        let mut taken = Vec::new();
        for _ in 0..30 {
            let start = Instant::now();
            g.app.db.readable_mark(&scope).await.unwrap();
            taken.push(start.elapsed().as_micros() as u64);
        }
        sizes.push(json!({ "documents": documents, "us": percentiles(taken) }));
    }
    json!(sizes)
}

#[tokio::test(flavor = "multi_thread", worker_threads = 8)]
#[ignore = "a measurement, run by hand in a release build"]
async fn load_at_a_fixed_rate_stubbed() {
    if cfg!(debug_assertions) {
        panic!("measure a release build");
    }
    let mut runs = Vec::new();
    for (rate, kind) in [
        (20, Kind::New),
        (50, Kind::New),
        (100, Kind::New),
        (200, Kind::New),
        (100, Kind::Repeated),
        (50, Kind::Swapping),
    ] {
        let (g, a) = gateway(if kind == Kind::Repeated { 1 << 24 } else { 0 }).await;
        let result = run(&g, &a, rate, kind).await;
        let mut brief = result.clone();
        brief.as_object_mut().unwrap().remove("samples");
        println!("{brief}");
        runs.push(result);
    }
    let mark = readable_mark().await;
    println!("{mark}");
    let commit = command("git", &["rev-parse", "--short", "HEAD"]);
    let dirty = !command("git", &["status", "--porcelain", "--", "gateway"]).is_empty();
    let day = command("date", &["-u", "+%Y-%m-%d"]);
    let head = json!({
        "what": "pelorant gateway under load at a fixed request rate",
        "model_layer": "a stub in the test process: no model ran, and its delays are made up",
        "stub_delays_ms": { "embed": EMBED_MS, "rerank": RERANK_MS, "answer": ANSWER_MS },
        "setup": "release build; gateway, stub and load generator share one process; Postgres, \
                  Qdrant and SeaweedFS from the running stack, shared with other work",
        "commit": commit,
        "uncommitted_changes": dirty,
        "date_utc": day,
        "machine": {
            "model": sysctl("hw.model"),
            "chip": sysctl("machdep.cpu.brand_string"),
            "cpus": sysctl("hw.ncpu"),
            "memory_bytes": sysctl("hw.memsize"),
            "os": command("sw_vers", &["-productVersion"]),
        },
        "own_time": "gateway_total_us minus waiting_for_others_us, per request",
        "readable_mark_query": mark,
    });
    // One run to a line, so the raw samples don't swamp a diff.
    let lines: Vec<String> = runs.iter().map(Value::to_string).collect();
    let head = head.to_string();
    let head = head.strip_suffix('}').unwrap();
    let file = format!("{head},\"runs\":[\n{}\n]}}\n", lines.join(",\n"));
    serde_json::from_str::<Value>(&file).unwrap();
    let dir = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../evals/runs/gateway-load");
    std::fs::create_dir_all(&dir).unwrap();
    let path = dir.join(format!("{day}-{commit}.json"));
    std::fs::write(&path, file).unwrap();
    println!("written to {}", path.display());
}
