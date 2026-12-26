//! The gateway's own time, against a model layer that answers at once. Run by hand:
//! `scripts/heavy cargo test --release -p pelorant-gateway --test it -- --ignored --nocapture`

use std::time::Instant;

use crate::harness::Gateway;
use crate::stub::{Script, answer};
use crate::world::doc;

const QUESTION: &str = "How many weeks of parental leave do staff get?";
const REQUESTS: usize = 200;

fn report(name: &str, mut us: Vec<u64>) {
    us.sort_unstable();
    let at = |percent: usize| us[(us.len() - 1) * percent / 100] as f64 / 1000.0;
    println!(
        "{name}: p50 {:.2} ms, p95 {:.2} ms, max {:.2} ms",
        at(50),
        at(95),
        at(100)
    );
}

#[tokio::test(flavor = "multi_thread", worker_threads = 4)]
#[ignore = "a measurement, run by hand in a release build"]
async fn measure_the_gateways_own_time_stubbed() {
    let g = Gateway::start().await;
    // Different texts, so none is dropped as a duplicate of another.
    let texts: Vec<String> = (0..20)
        .map(|n| format!("Parental leave is 18 weeks for staff in office {n}."))
        .collect();
    let docs: Vec<_> = texts.iter().map(|t| doc("Leave", t)).collect();
    let a = g.organisation(&docs).await;
    g.stub.set(Script {
        steps: answer(&["18 weeks [1].", " Ask HR to book it [2]."])
            .into_iter()
            .collect(),
        ..Script::default()
    });
    let (mut client, mut total, mut own) = (Vec::new(), Vec::new(), Vec::new());
    for n in 0..REQUESTS + 10 {
        let sent = Instant::now();
        let reply = g.ask(&a, a.member, QUESTION).await;
        let taken = u64::try_from(sent.elapsed().as_micros()).unwrap();
        assert_eq!(reply.outcome(), "answered");
        let trace = g.trace(reply.trace_id()).await;
        // The first few warm the connection pools.
        if n == 0 {
            let passages = trace["passages"].as_array().unwrap();
            let packed = passages.iter().filter(|p| !p["prompt_position"].is_null());
            println!(
                "{} passages found, {} packed",
                passages.len(),
                packed.count()
            );
        }
        if n >= 10 {
            let us = trace["total_us"].as_u64().unwrap();
            client.push(taken);
            total.push(us);
            own.push(us - trace["upstream_wait_us"].as_u64().unwrap());
        }
    }
    println!("{REQUESTS} requests one after another");
    report("client, request to last byte", client);
    report("trace total_us", total);
    report("gateway own time, total_us - upstream_wait_us", own);
}
