//! Every way a request can end, with the events the client sees and the record left behind.

use std::time::{Duration, Instant};

use futures_util::StreamExt;
use pelorant_gateway::app::Budgets;
use pelorant_gateway::canonical::sha256_hex;
use pelorant_gateway::files::object_key;
use serde_json::{Value, json};

use crate::harness::{Gateway, Options, parse_events, passage, patient, stage, why};
use crate::stub::{Script, Step, answer};
use crate::world::{self, Doc, doc};

const QUESTION: &str = "How many weeks of parental leave do staff get?";

fn leave() -> Doc {
    doc("Leave", "Parental leave is 18 weeks for all staff.")
}

fn three() -> [Doc; 3] {
    [
        doc(
            "Alpha",
            "Parental leave alpha: staff get 18 weeks of leave.",
        ),
        doc("Bravo", "Parental leave bravo: book it early."),
        doc("Charlie", "Charlie covers travel."),
    ]
}

fn steps(steps: Vec<Step>) -> Script {
    Script {
        steps,
        ..Script::default()
    }
}

/// No stage may end after the request deadline, give or take scheduling.
fn within_deadline(trace: &Value) {
    let limit = trace["deadline_ms"].as_u64().unwrap() * 1000 + 150_000;
    for s in trace["stages"].as_array().unwrap() {
        let end = s["start_us"].as_u64().unwrap() + s["duration_us"].as_u64().unwrap();
        assert!(end <= limit, "{} ended at {end} us", s["name"]);
    }
}

/// Time waiting for a model, Qdrant, Postgres or files; what is left is the gateway's own.
fn upstream(trace: &Value) -> u64 {
    let waited = trace["upstream_wait_us"].as_u64().unwrap();
    assert!(waited <= trace["total_us"].as_u64().unwrap(), "{waited}");
    waited
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn an_answer_streams_in_order_and_is_fully_explained_stubbed() {
    let g = Gateway::start().await;
    let a = g.organisation(&[leave()]).await;
    g.stub.set(steps(answer(&[
        "18 wee",
        "ks [",
        "1].\n\nCafé staff 😀 too ",
        "[1].",
    ])));
    let reply = g.ask(&a, a.member, QUESTION).await;

    let order: Vec<&str> = reply
        .names()
        .into_iter()
        .filter(|n| *n != "stage")
        .collect();
    assert_eq!(order[..2], ["accepted", "sources"]);
    assert_eq!(*order.last().unwrap(), "done");
    assert!(
        order[2..]
            .iter()
            .all(|n| ["delta", "citation", "done"].contains(n))
    );
    assert_eq!(reply.text(), "18 weeks.\n\nCafé staff 😀 too.");
    assert_eq!(reply.one("accepted")["role"], "live");
    assert_eq!(reply.one("accepted")["release"]["display"], "Release 1");
    let cites: Vec<&Value> = reply.all("citation").collect();
    let span = |c: &Value| (c["start"].as_u64().unwrap(), c["end"].as_u64().unwrap());
    assert_eq!((span(cites[0]), span(cites[1])), ((0, 8), (11, 27)));
    assert_eq!(cites[0]["check"], "not_checked");
    assert_eq!(reply.outcome(), "answered");
    assert_eq!(reply.one("done")["degraded"], false);

    let trace = g.trace(reply.trace_id()).await;
    let chunk = a.chunk("Leave");
    let p = passage(&trace, chunk).unwrap();
    assert_eq!(p["fate"], "cited");
    for rank in [
        "dense_rank",
        "keyword_rank",
        "fused_rank",
        "rerank_rank",
        "prompt_position",
    ] {
        assert_eq!(p[rank], 1, "{rank}");
    }
    assert_eq!(
        p["matched_words"],
        json!(["weeks", "parental", "leave", "staff"])
    );
    assert_eq!(p["spans"], json!([{ "start": 0, "end": 41 }]));
    assert_eq!(trace["used"]["release_id"], a.release_id);
    assert_eq!(trace["used"]["model_reported"], "stub-answer");
    assert_eq!(trace["access"]["groups"], json!([a.groups[0]]));
    assert_eq!(trace["answer"]["lead_missing"], false);
    assert_eq!(trace["claims"][0]["passages"], json!([chunk]));
    let numbers = json!({ "check": "numbers_match", "result": "pass" });
    assert_eq!(trace["claims"][0]["checks"][1], numbers);
    assert_eq!(trace["calls"].as_array().unwrap().len(), 3);
    assert_eq!(
        why(&trace, "answered").unwrap()["values"],
        json!({ "cited": 1, "packed": 1 })
    );
    assert_eq!(
        why(&trace, "top_source").unwrap()["values"]["title"],
        "Leave"
    );
    assert!(why(&trace, "slowest_stage").is_some());
    assert!(trace["first_token_us"].as_u64().unwrap() <= trace["total_us"].as_u64().unwrap());
    let decision = trace["decisions"]
        .as_array()
        .unwrap()
        .iter()
        .find(|d| d["code"] == "answer_or_refuse")
        .unwrap();
    assert_eq!(decision["value"], 900_000);
    assert_eq!(decision["line"], 500_000);
    assert!(upstream(&trace) > 0);
    within_deadline(&trace);

    // The record's references resolve to encrypted files holding the text.
    let org = a.org_id.to_string();
    let wrapped = g.files.wrap_data_key(&org, &[7; 32]).unwrap();
    let key = g.files.data_key(&org, &wrapped).unwrap();
    let read = |kind: &'static str, reference: &Value| {
        let name = object_key(&org, kind, reference.as_str().unwrap());
        let (files, key) = (&g.files, &key);
        async move { String::from_utf8(files.get(key, &name).await.unwrap()).unwrap() }
    };
    assert_eq!(read("artifact", &trace["question_ref"]).await, QUESTION);
    assert_eq!(
        read("artifact", &trace["answer"]["text_ref"]).await,
        reply.text()
    );
    assert!(
        read("artifact", &p["text_ref"])
            .await
            .starts_with("Parental leave")
    );
    assert!(
        read("prompt", &trace["prompt"]["text_ref"])
            .await
            .contains("<<passage 1 ")
    );
    assert_eq!(
        trace["answer"]["text_ref"],
        sha256_hex(reply.text().as_bytes())
    );
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn the_reranker_decides_the_order_and_what_is_cut_stubbed() {
    let g = Gateway::start().await;
    let manifest = world::manifest(500_000, 1_000, 2, "answer");
    let a = g.organisation_with(&three(), &manifest).await;
    for [favourite, second, last] in [["Charlie", "Bravo", "Alpha"], ["Alpha", "Charlie", "Bravo"]]
    {
        // Scored by a word only that document holds.
        let word = |title: &str| match title {
            "Alpha" => "alpha",
            "Bravo" => "bravo",
            _ => "Charlie",
        };
        g.stub.set(Script {
            rerank_scores: vec![
                (word(favourite), 990_000),
                (word(second), 800_000),
                (word(last), 700_000),
            ],
            ..Script::default()
        });
        let reply = g.ask(&a, a.member, QUESTION).await;
        let sources = reply.one("sources")["passages"].as_array().unwrap().clone();
        let titles: Vec<&str> = sources
            .iter()
            .map(|s| s["title"].as_str().unwrap())
            .collect();
        assert_eq!(titles, [favourite, second]);
        let trace = g.trace(reply.trace_id()).await;
        let top = passage(&trace, a.chunk(favourite)).unwrap();
        assert_eq!(top["rerank_rank"], 1);
        assert_eq!(top["prompt_position"], 1);
        let cut = passage(&trace, a.chunk(last)).unwrap();
        assert_eq!(cut["fate"], "dropped_by_reranker");
        assert_eq!(cut["rerank_rank"], 3);
        assert!(cut["prompt_position"].is_null());
        assert_eq!(stage(&trace, "rerank")["out_count"], 2);
    }
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn only_the_candidates_are_ranked_and_the_rest_stay_behind_them_stubbed() {
    let g = Gateway::start().await;
    let mut manifest = world::manifest(500_000, 1_000, 8, "answer");
    manifest["reranker"]["candidates"] = json!(2);
    let a = g.organisation_with(&three(), &manifest).await;
    g.stub.set(Script {
        rerank_queued_ms: 1_234,
        ..Script::default()
    });
    let reply = g.ask(&a, a.member, QUESTION).await;
    let trace = g.trace(reply.trace_id()).await;
    let ranked = stage(&trace, "rerank");
    assert_eq!(ranked["in_count"], 2);
    assert_eq!(ranked["settings"]["candidates"], 2);
    assert_eq!(ranked["settings"]["waited_ms"], 1_234);
    let calls = trace["calls"].as_array().unwrap();
    let call = calls.iter().find(|c| c["job"] == "rerank").unwrap();
    assert_eq!(call["queued_ms"], 1_234);
    for p in trace["passages"].as_array().unwrap() {
        let third = p["fused_rank"] == 3;
        assert_eq!(p["rerank_score"].is_null(), third, "{p}");
        assert_eq!(p["rerank_rank"].is_null(), third, "{p}");
        // It is kept, because there is room for eight, but behind every ranked passage.
        assert_eq!(p["prompt_position"] == 3, third, "{p}");
    }

    // With room for two, the one never ranked was cut by the fused order, not by the reranker.
    let mut narrow = world::manifest(500_000, 1_000, 2, "answer");
    narrow["reranker"]["candidates"] = json!(2);
    let b = g.organisation_with(&three(), &narrow).await;
    let reply = g.ask(&b, b.member, QUESTION).await;
    let trace = g.trace(reply.trace_id()).await;
    let passages = trace["passages"].as_array().unwrap();
    let cut = passages.iter().find(|p| p["fused_rank"] == 3).unwrap();
    assert_eq!(cut["fate"], "not_retrieved_far_enough");
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn a_turn_that_never_comes_is_recorded_as_waiting_not_as_a_call_stubbed() {
    let g = Gateway::start().await;
    let a = g.organisation(&[leave()]).await;
    g.stub.set(Script {
        rerank_queued_ms: 7_900,
        rerank_never_gets_a_turn: true,
        ..Script::default()
    });
    let reply = g.ask(&a, a.member, QUESTION).await;
    assert_eq!(reply.outcome(), "answered");
    let trace = g.trace(reply.trace_id()).await;
    let ranked = stage(&trace, "rerank");
    assert_eq!(ranked["status"], "timed_out");
    assert_eq!(ranked["settings"]["waited_ms"], 7_900);
    let calls = trace["calls"].as_array().unwrap();
    assert!(calls.iter().all(|c| c["job"] != "rerank"), "{calls:?}");
    assert_eq!(
        trace["missing"],
        json!([]),
        "nothing was sent, so no count is missing"
    );
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn a_full_prompt_leaves_passages_out_and_says_so_stubbed() {
    let g = Gateway::start().await;
    let manifest = world::manifest(500_000, 10, 8, "answer");
    let a = g.organisation_with(&three(), &manifest).await;
    let reply = g.ask(&a, a.member, QUESTION).await;
    let trace = g.trace(reply.trace_id()).await;
    let passages = trace["passages"].as_array().unwrap();
    let cut = passages
        .iter()
        .filter(|p| p["fate"] == "over_budget")
        .count();
    assert!(cut >= 1);
    assert_eq!(
        why(&trace, "cut_for_space").unwrap()["values"]["count"],
        cut as u64
    );
    assert_eq!(stage(&trace, "rerank")["out_count"], 3);
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn a_low_score_refuses_without_calling_the_model_stubbed() {
    let g = Gateway::start().await;
    let a = g.organisation(&[leave()]).await;
    g.stub.set(Script {
        rerank_default: 499_999,
        ..Script::default()
    });
    let reply = g.ask(&a, a.member, QUESTION).await;
    assert_eq!(reply.outcome(), "refused");
    assert_eq!(reply.all("delta").count(), 0);
    assert_eq!(reply.one("sources")["passages"][0]["title"], "Leave");
    assert!(g.stub.prompts.lock().unwrap().is_empty());
    let trace = g.trace(reply.trace_id()).await;
    let values = json!({ "score": 499_999, "line": 500_000 });
    assert_eq!(why(&trace, "refused_low_score").unwrap()["values"], values);
    assert_eq!(stage(&trace, "generate")["skip_reason"], "refused");
    assert!(trace["prompt"].is_null() && trace["answer"].is_null());

    g.stub.set(Script {
        rerank_default: 500_000,
        ..Script::default()
    });
    assert_eq!(g.ask(&a, a.member, QUESTION).await.outcome(), "answered");
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn the_refusal_signal_is_never_shown_stubbed() {
    let g = Gateway::start().await;
    let a = g.organisation(&[leave()]).await;
    g.stub.set(steps(answer(&["NOT_", "IN_SOU", "RCES"])));
    let reply = g.ask(&a, a.member, QUESTION).await;
    assert_eq!(reply.outcome(), "refused");
    assert_eq!(reply.all("delta").count(), 0);
    assert!(!reply.body.contains("NOT_"));
    let trace = g.trace(reply.trace_id()).await;
    assert!(why(&trace, "refused_by_model").is_some());
    assert_eq!(trace["answer"], Value::Null);
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn invented_sources_and_unsupported_numbers_are_caught_stubbed() {
    let g = Gateway::start().await;
    let a = g.organisation(&[leave()]).await;
    g.stub.set(steps(answer(&["99 weeks [1][7].\nAsk HR."])));
    let reply = g.ask(&a, a.member, QUESTION).await;
    assert_eq!(reply.one("citation")["passages"], json!([1]));
    assert_eq!(reply.one("citation")["check"], "unsupported");
    let trace = g.trace(reply.trace_id()).await;
    assert_eq!(
        why(&trace, "invented_source").unwrap()["values"]["count"],
        1
    );
    let claims = json!({ "count": 2, "total": 2 });
    assert_eq!(why(&trace, "unsupported_claims").unwrap()["values"], claims);
    // No blank line after the first line, so the model ignored the format.
    assert_eq!(trace["answer"]["lead_missing"], true);
}

/// The sum has to be there for the reader to check, not only to exist.
#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn a_number_worked_out_in_the_answer_is_supported_and_others_are_not_stubbed() {
    let g = Gateway::start().await;
    let text = "The minimum salary at grade 5 is 39,000 a year.";
    let a = g.organisation(&[doc("Grades", text)]).await;
    let sum = "The minimum is 39,000, so 39,000 - 36,000 = 3,000 [1].";
    for (id, said, live, result, detail) in [
        (
            "a",
            format!("3,000 below [1].\n\n{sum}"),
            "not_checked",
            "pass",
            "worked out: 39000 - 36000 = 3000",
        ),
        (
            "b",
            "3,000 below [1].".to_owned(),
            "not_checked",
            "fail",
            "not in the cited passages: 3000",
        ),
        (
            "c",
            "3,100 below [1].".to_owned(),
            "unsupported",
            "fail",
            "not in the cited passages: 3100",
        ),
    ] {
        g.stub.set(steps(answer(&[&said])));
        // A different question each time, so that no answer is reused.
        let question = format!("How far is an offer of 36,000 below the grade 5 minimum {id}?");
        let reply = g.ask(&a, a.member, &question).await;
        assert_eq!(reply.outcome(), "answered", "{}", reply.body);
        let first = reply.all("citation").next().unwrap();
        assert_eq!(first["check"], live, "{id}");
        let trace = g.trace(reply.trace_id()).await;
        let check = json!({ "check": "numbers_match", "result": result, "detail": detail });
        assert_eq!(trace["claims"][0]["checks"][1], check, "{id}");
    }
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn a_stopped_reranker_gives_fused_order_marked_degraded_stubbed() {
    let g = Gateway::start().await;
    let a = g.organisation(&three()).await;
    g.stub.set(Script {
        rerank_error: Some("provider_error"),
        rerank_scores: vec![("Charlie", 999_999)],
        ..Script::default()
    });
    let reply = g.ask(&a, a.member, QUESTION).await;
    assert_eq!(reply.outcome(), "answered");
    assert_eq!(reply.one("done")["degraded"], true);
    let trace = g.trace(reply.trace_id()).await;
    assert_eq!(trace["degraded"], json!(["rerank"]));
    assert_eq!(stage(&trace, "rerank")["out_count"], 3);
    for p in trace["passages"].as_array().unwrap() {
        assert_eq!(p["prompt_position"], p["fused_rank"]);
        assert!(p["rerank_rank"].is_null());
    }
    assert_eq!(
        why(&trace, "degraded").unwrap()["values"]["stage"],
        "rerank"
    );

    // The same failure under a release that refuses when it can't score.
    let manifest = world::manifest(500_000, 1_000, 8, "refuse");
    let strict = g.organisation_with(&three(), &manifest).await;
    let reply = g.ask(&strict, strict.member, QUESTION).await;
    assert_eq!(reply.outcome(), "refused");
    assert_eq!(reply.all("delta").count(), 0);
    let trace = g.trace(reply.trace_id()).await;
    assert!(why(&trace, "refused_degraded").is_some());
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn a_slow_reranker_is_cut_off_at_its_budget_stubbed() {
    let budgets = Budgets {
        rerank: Duration::from_millis(200),
        ..patient()
    };
    let g = Gateway::with(Options {
        budgets,
        ..Options::default()
    })
    .await;
    let a = g.organisation(&[leave()]).await;
    g.stub.set(Script {
        rerank_delay_ms: 30_000,
        ..Script::default()
    });
    let start = Instant::now();
    let reply = g.ask(&a, a.member, QUESTION).await;
    assert!(start.elapsed() < Duration::from_secs(10));
    assert_eq!(reply.outcome(), "answered");
    let trace = g.trace(reply.trace_id()).await;
    let rerank = stage(&trace, "rerank");
    assert_eq!(rerank["status"], "timed_out");
    assert_eq!(rerank["budget_ms"], 200);
    assert_eq!(trace["missing"], json!(["usage"]));
    assert!(rerank["duration_us"].as_u64().unwrap() < 700_000);
    assert_eq!(trace["degraded"], json!(["rerank"]));
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn searches_running_side_by_side_are_waited_for_once_stubbed() {
    let g = Gateway::start().await;
    let a = g.organisation(&[leave()]).await;
    g.stub.set(Script {
        embed_delay_ms: 300,
        rerank_delay_ms: 100,
        ..Script::default()
    });
    let reply = g.ask(&a, a.member, QUESTION).await;
    let trace = g.trace(reply.trace_id()).await;
    let start = |name| stage(&trace, name)["start_us"].as_u64().unwrap();
    let length = |name| stage(&trace, name)["duration_us"].as_u64().unwrap();
    let end = |name| start(name) + length(name);
    // Keyword search ran while the question was still being embedded.
    assert!(end("keyword") < end("embed"), "not side by side");
    // Every call is inside one of these stages, apart from the last access check.
    let apart = ["scope", "release", "access_filter", "rerank", "generate"];
    let one_after_another: u64 = apart.iter().map(|n| length(n)).sum();
    let searching = end("dense").max(end("keyword")) - start("embed");
    let waited = upstream(&trace);
    assert!(waited >= 400_000, "both slow calls: {waited}");
    let last_check = length_of_end_check(&trace);
    assert!(
        waited <= searching + one_after_another + last_check,
        "{waited} counts side by side calls twice",
    );
    assert!(
        trace["total_us"].as_u64().unwrap() - waited < 200_000,
        "the gateway's own time"
    );
}

/// An upper bound on the access check at the end, which has no stage: whatever no stage covers.
fn length_of_end_check(trace: &Value) -> u64 {
    let stages = trace["stages"].as_array().unwrap();
    let last = stages
        .iter()
        .filter(|s| s["name"] != "citations")
        .map(|s| s["start_us"].as_u64().unwrap() + s["duration_us"].as_u64().unwrap())
        .max()
        .unwrap();
    trace["total_us"].as_u64().unwrap() - last
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn a_slow_embedding_leaves_keyword_search_stubbed() {
    let budgets = Budgets {
        embed: Duration::from_millis(200),
        ..patient()
    };
    let g = Gateway::with(Options {
        budgets,
        ..Options::default()
    })
    .await;
    let a = g.organisation(&[leave()]).await;
    g.stub.set(Script {
        embed_delay_ms: 30_000,
        ..Script::default()
    });
    let reply = g.ask(&a, a.member, QUESTION).await;
    assert_eq!(reply.outcome(), "answered");
    let trace = g.trace(reply.trace_id()).await;
    assert_eq!(stage(&trace, "embed")["status"], "timed_out");
    assert_eq!(stage(&trace, "dense")["skip_reason"], "no_vector");
    assert_eq!(trace["degraded"], json!(["embed"]));
    let p = passage(&trace, a.chunk("Leave")).unwrap();
    assert!(p["dense_rank"].is_null());
    assert_eq!(p["keyword_rank"], 1);
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn no_stage_outlives_the_request_deadline_stubbed() {
    let g = Gateway::with(Options {
        deadline_ms: 3_000,
        ..Options::default()
    })
    .await;
    let a = g.organisation(&[leave()]).await;
    let cases = [
        // Text was shown, so it stays, marked incomplete.
        (
            steps(vec![
                Step::Delta("18 weeks [1]. ".into()),
                Step::Sleep(30_000),
            ]),
            "incomplete",
        ),
        (steps(vec![Step::Sleep(30_000)]), "error"),
        // A stage that can be done without leaves time to answer.
        (
            Script {
                embed_delay_ms: 30_000,
                ..Script::default()
            },
            "answered",
        ),
        (
            Script {
                rerank_delay_ms: 30_000,
                ..Script::default()
            },
            "answered",
        ),
    ];
    for (script, expected) in cases {
        g.stub.set(script);
        let start = Instant::now();
        let reply = g.ask(&a, a.member, QUESTION).await;
        assert!(
            start.elapsed() < Duration::from_millis(4_000),
            "took {:?}",
            start.elapsed()
        );
        let trace = g.trace(reply.trace_id()).await;
        within_deadline(&trace);
        assert_eq!(trace["outcome"], expected, "{}", reply.body);
        assert_eq!(trace["missing"], json!(["usage"]), "a call was cut off");
        // A call still outstanding when the request is cut off counts up to that moment.
        assert!(upstream(&trace) > 400_000, "{}", upstream(&trace));
        if expected == "error" {
            assert_eq!(reply.one("error")["code"], "deadline");
            assert_eq!(trace["error_code"], "deadline");
        } else if expected == "answered" {
            assert_eq!(reply.one("done")["degraded"], true);
        } else {
            assert_eq!(reply.outcome(), "incomplete");
            assert_eq!(
                why(&trace, "stopped_early").unwrap()["values"]["reason"],
                "deadline"
            );
            assert_eq!(trace["answer"]["finish"], "broken");
        }
    }
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn broken_long_and_failed_generation_each_end_as_the_contract_says_stubbed() {
    let g = Gateway::start().await;
    let a = g.organisation(&[leave()]).await;
    let partial = || Step::Delta("18 weeks [1]. And ".into());
    let fails = |code| Script {
        generate_error: Some(code),
        ..Script::default()
    };
    let cases: [(Script, &str, &str); 5] = [
        (
            steps(vec![partial(), Step::Done("length")]),
            "incomplete",
            "length",
        ),
        (
            steps(vec![partial(), Step::Cut]),
            "incomplete",
            "broken_stream",
        ),
        (
            steps(vec![partial(), Step::Error("provider_error")]),
            "incomplete",
            "broken_stream",
        ),
        (fails("paid_calls_off"), "error", "models_unavailable"),
        (fails("rate_limited"), "error", "rate_limited"),
    ];
    for (script, outcome, reason) in cases {
        g.stub.set(script);
        let reply = g.ask(&a, a.member, QUESTION).await;
        let trace = g.trace(reply.trace_id()).await;
        assert_eq!(trace["outcome"], outcome, "{reason}");
        assert_eq!(
            why(&trace, "stopped_early").unwrap()["values"]["reason"],
            reason
        );
        if outcome == "error" {
            assert_eq!(reply.one("error")["code"], reason);
            // Being refused for money doesn't pass by itself, so it mustn't say to try again.
            let said = reply.one("error")["message"].as_str().unwrap();
            assert_eq!(
                said.contains("turn on paid calls"),
                reason == "models_unavailable",
                "{said}"
            );
            assert_eq!(reply.one("error")["trace_id"], reply.trace_id());
        } else {
            assert_eq!(reply.outcome(), "incomplete");
            assert_eq!(reply.text(), "18 weeks. And");
        }
    }
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn a_reply_that_breaks_off_shows_its_last_word_and_records_the_same_stubbed() {
    let g = Gateway::start().await;
    let a = g.organisation(&[leave()]).await;
    g.stub
        .set(steps(vec![Step::Delta("18 weeks".into()), Step::Cut]));
    let reply = g.ask(&a, a.member, QUESTION).await;
    assert_eq!(reply.outcome(), "incomplete", "{}", reply.body);
    assert_eq!(reply.text(), "18 weeks");
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn both_searches_failing_is_an_error_with_a_record_stubbed() {
    let g = Gateway::start().await;
    let a = g.organisation(&[leave()]).await;
    // The index points at a collection that isn't there, and the question can't be embedded.
    g.sql("UPDATE indexes SET collection = 'test_gateway_missing'".to_owned())
        .await;
    g.stub.set(Script {
        embed_error: Some("provider_error"),
        ..Script::default()
    });
    let reply = g.ask(&a, a.member, QUESTION).await;
    assert_eq!(reply.one("error")["code"], "models_unavailable");
    let trace = g.trace(reply.trace_id()).await;
    assert_eq!(stage(&trace, "keyword")["status"], "failed");
    assert_eq!(stage(&trace, "generate")["skip_reason"], "not_reached");
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn both_searches_running_out_of_time_is_a_deadline_stubbed() {
    // A vector store that takes the connection and never answers, as an overloaded one does.
    let silent = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
    let url = format!("http://{}", silent.local_addr().unwrap());
    let held = tokio::spawn(async move {
        let mut open = Vec::new();
        while let Ok((socket, _)) = silent.accept().await {
            open.push(socket);
        }
    });
    let g = Gateway::with(Options {
        vectors_url: Some(url),
        budgets: Budgets {
            search: Duration::from_millis(300),
            ..patient()
        },
        ..Options::default()
    })
    .await;
    let a = g.organisation(&[leave()]).await;
    let reply = g.ask(&a, a.member, QUESTION).await;
    assert_eq!(reply.one("error")["code"], "deadline", "{}", reply.body);
    let trace = g.trace(reply.trace_id()).await;
    assert_eq!(trace["error_code"], "deadline");
    assert_eq!(stage(&trace, "generate")["skip_reason"], "not_reached");
    held.abort();
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn a_disconnect_cancels_upstream_work_and_is_recorded_stubbed() {
    let g = Gateway::start().await;
    let a = g.organisation(&[leave()]).await;
    g.stub.set(steps(vec![
        Step::Delta("18 weeks [1]. More ".into()),
        Step::Pause,
    ]));
    let body = json!({ "domain_id": a.domain_id, "question": QUESTION });
    let response = g.send(&g.token(&a, a.member), &body).await;
    let mut stream = response.bytes_stream();
    let mut seen = String::new();
    while !seen.contains("event: delta") {
        seen.push_str(&String::from_utf8_lossy(
            &stream.next().await.unwrap().unwrap(),
        ));
    }
    let trace_id = parse_events(&seen)[0].1["trace_id"]
        .as_str()
        .unwrap()
        .to_owned();
    drop(stream);
    tokio::time::timeout(Duration::from_secs(5), g.stub.cancelled.notified())
        .await
        .expect("the answer call was not cancelled");
    let trace = g.trace(&trace_id).await;
    assert_eq!(trace["outcome"], "incomplete");
    let reason = &why(&trace, "stopped_early").unwrap()["values"]["reason"];
    assert_eq!(reason, "client_disconnected");
    assert_eq!(trace["missing"], json!(["usage"]));
    assert_eq!(
        stage(&trace, "generate")["error_code"],
        "client_disconnected"
    );
    assert!(trace["total_us"].as_u64().unwrap() < 10_000_000);
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn bad_requests_are_refused_without_echoing_them_stubbed() {
    let g = Gateway::start().await;
    let a = g.organisation(&[leave()]).await;
    let token = g.token(&a, a.member);
    for body in [
        json!({ "domain_id": a.domain_id, "question": "" }),
        json!({ "domain_id": a.domain_id, "question": "é".repeat(4_001) }),
        json!({ "domain_id": a.domain_id, "question": "why?", "filter": "ORCHID" }),
        json!({ "domain_id": "ORCHID", "question": "why?" }),
        json!({ "domain_id": a.domain_id, "question": "why?", "as_of": "ORCHID" }),
    ] {
        let reply = g.post(&token, &body).await;
        assert_eq!(reply.status, 400);
        assert!(!reply.body.contains("ORCHID"));
    }
    // 4,000 characters is allowed, however many bytes they take.
    let long = json!({ "domain_id": a.domain_id, "question": "é".repeat(4_000) });
    assert_eq!(g.post(&token, &long).await.status, 200);
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn a_reply_from_a_model_the_release_does_not_pin_is_not_used_stubbed() {
    let g = Gateway::start().await;
    let a = g.organisation(&three()).await;
    // Another provider, another model, and another revision of the same model.
    for wrong in [
        ("other", "stub-rerank"),
        ("stub", "stub-rerank-large"),
        ("stub", "stub-rerank@2"),
        ("stub", "stub-rerank@"),
    ] {
        g.stub.set(Script {
            rerank_reports: Some(wrong),
            // Would put Charlie first if these scores were believed.
            rerank_scores: vec![("Charlie", 999_999)],
            ..Script::default()
        });
        let reply = g.ask(&a, a.member, QUESTION).await;
        assert_eq!(reply.one("done")["degraded"], true, "{wrong:?}");
        let trace = g.trace(reply.trace_id()).await;
        assert_eq!(stage(&trace, "rerank")["error_code"], "model_mismatch");
        for p in trace["passages"].as_array().unwrap() {
            assert!(p["rerank_score"].is_null() && p["rerank_rank"].is_null());
            assert_eq!(p["prompt_position"], p["fused_rank"]);
        }
        let used = json!({ "stage": "rerank", "instead": "the order before reranking" });
        assert_eq!(why(&trace, "degraded").unwrap()["values"], used);
    }
    for wrong in [
        ("other", "stub-embed"),
        ("stub", "stub-embed-large"),
        ("stub", "stub-embed@2"),
    ] {
        g.stub.set(Script {
            embed_reports: Some(wrong),
            ..Script::default()
        });
        let reply = g.ask(&a, a.member, QUESTION).await;
        let trace = g.trace(reply.trace_id()).await;
        assert_eq!(stage(&trace, "embed")["error_code"], "model_mismatch");
        assert_eq!(stage(&trace, "dense")["skip_reason"], "no_vector");
        let used = json!({ "stage": "embed", "instead": "keyword search only" });
        assert_eq!(why(&trace, "degraded").unwrap()["values"], used);
    }
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn tokens_nobody_counted_are_not_recorded_as_counts_stubbed() {
    let g = Gateway::start().await;
    let a = g.organisation(&[leave()]).await;
    let asked = |script| {
        g.stub.set(script);
        async {
            let reply = g.ask(&a, a.member, QUESTION).await;
            let mut trace = g.trace(reply.trace_id()).await;
            // What the asker was told, beside what was recorded.
            // An answer that ends in `error` carries no totals.
            let done = parse_events(&reply.body)
                .into_iter()
                .find(|(n, _)| n == "done");
            trace["told"] = done.map_or(Value::Null, |(_, d)| d["usage"]["estimated"].clone());
            trace
        }
    };
    let counted = asked(Script::default()).await;
    assert_eq!(counted["prompt"]["tokens"], 11);
    assert_eq!(counted["answer"]["tokens"], 7);
    assert_eq!(counted["missing"], json!([]));
    assert_eq!(counted["told"], false);

    // The stream broke before the call said anything.
    let cut = vec![Step::Delta("18 weeks [1]. ".into()), Step::Cut];
    let broken = asked(steps(cut)).await;
    assert!(broken["prompt"]["tokens"].is_null() && broken["answer"]["tokens"].is_null());
    assert_eq!(broken["missing"], json!(["usage"]));
    assert_eq!(broken["complete"], false);

    // A provider that answered without counting: no counts, though nothing was cut off.
    let guessed = asked(Script {
        usage_source: "estimate",
        ..Script::default()
    })
    .await;
    assert!(guessed["prompt"]["tokens"].is_null() && guessed["answer"]["tokens"].is_null());
    assert_eq!(guessed["missing"], json!([]));
    assert_eq!(guessed["told"], true);

    // Refused by the model layer before anything was sent, so nothing is unaccounted for.
    let refused = asked(Script {
        generate_error: Some("paid_calls_off"),
        ..Script::default()
    })
    .await;
    assert!(refused["prompt"]["tokens"].is_null());
    assert_eq!(refused["missing"], json!([]));
}
