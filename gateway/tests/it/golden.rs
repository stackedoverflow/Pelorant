//! The contract's test vectors (`contracts/golden/`).

use pelorant_gateway::{canonical, positions, retrieval};
use serde_json::{Value, json};

fn vectors(text: &str) -> Vec<Value> {
    serde_json::from_str::<Vec<Value>>(text).unwrap()
}

fn strings(v: &Value) -> Vec<String> {
    v.as_array()
        .unwrap()
        .iter()
        .map(|s| s.as_str().unwrap().to_owned())
        .collect()
}

fn number(v: &Value) -> u32 {
    u32::try_from(v.as_u64().unwrap()).unwrap()
}

#[test]
fn golden_fusion() {
    for case in vectors(include_str!("../../../contracts/golden/fusion.json")) {
        let weights = retrieval::Weights {
            dense_bp: number(&case["weight_dense_bp"]),
            keyword_bp: number(&case["weight_keyword_bp"]),
            k: number(&case["k"]),
        };
        let fused = retrieval::fuse(
            &strings(&case["dense"]),
            &strings(&case["keyword"]),
            weights,
        );
        let got: Vec<Value> = fused
            .iter()
            .map(|f| {
                json!({ "chunk_id": f.chunk_id, "dense_rank": f.dense_rank,
                        "keyword_rank": f.keyword_rank, "score": f.score })
            })
            .collect();
        assert_eq!(Value::from(got), case["expected"], "{}", case["name"]);
    }
}

#[test]
fn golden_bucket() {
    for case in vectors(include_str!("../../../contracts/golden/bucket.json")) {
        let got = retrieval::bucket(
            case["experiment_id"].as_str().unwrap(),
            case["session_id"].as_str().unwrap(),
        );
        assert_eq!(got, number(&case["bucket"]), "{case}");
    }
}

#[test]
fn golden_cache_key() {
    for case in vectors(include_str!("../../../contracts/golden/cache-key.json")) {
        let i = &case["input"];
        let groups = strings(&i["groups"]);
        let text = |name: &str| i[name].as_str().unwrap();
        assert_eq!(
            retrieval::access_hash(&groups).unwrap(),
            case["access_hash"].as_str().unwrap()
        );
        let key = retrieval::cache_key(&retrieval::CacheInput {
            org_id: text("org"),
            domain_id: text("domain"),
            release_id: text("release"),
            groups: &groups,
            tombstone_version: i["tomb"].as_i64().unwrap(),
            as_of: text("as_of"),
            question: text("question"),
        })
        .unwrap();
        assert_eq!(key, case["key"].as_str().unwrap(), "{}", case["name"]);
    }
}

#[test]
fn golden_canonical_json() {
    let file: Value =
        serde_json::from_str(include_str!("../../../contracts/golden/canonical.json")).unwrap();
    for case in file["accept"].as_array().unwrap() {
        let got = canonical::to_canonical(&case["input"]).unwrap();
        assert_eq!(got, case["canonical"].as_str().unwrap(), "{}", case["name"]);
        assert_eq!(
            canonical::sha256_hex(got.as_bytes()),
            case["sha256"].as_str().unwrap()
        );
    }
    for case in file["reject"].as_array().unwrap() {
        let json = case["json"].as_str().unwrap();
        assert!(canonical::canonicalise(json).is_err(), "{}", case["name"]);
    }
}

#[test]
fn golden_positions() {
    for case in vectors(include_str!("../../../contracts/golden/positions.json")) {
        let text = positions::normalise(case["raw"].as_str().unwrap());
        assert_eq!(text, case["normalised"].as_str().unwrap());
        let needle = case["needle"].as_str().unwrap();
        let at = text.find(needle).unwrap();
        let (start, end) = positions::span_of(&text, at, at + needle.len()).unwrap();
        assert_eq!(json!(start), case["start"]);
        assert_eq!(json!(end), case["end"]);
        assert_eq!(json!(at), case["utf8_start"]);
    }
}

#[test]
fn packing_skips_what_does_not_fit_and_what_is_already_there() {
    use retrieval::{Candidate, Packed};
    let c = |document_id: &'static str, spans: &'static [(u64, u64)], tokens| Candidate {
        document_id,
        version: "1",
        spans,
        tokens,
    };
    let got = retrieval::pack(
        &[
            c("a", &[(0, 100)], 60),
            c("b", &[(0, 10)], 50),
            c("a", &[(10, 20)], 5),
            c("c", &[(0, 10)], u64::MAX),
            c("c", &[(0, 10)], 40),
        ],
        100,
    );
    assert_eq!(
        got,
        [
            Packed::At(1),
            Packed::OverBudget,
            Packed::Duplicate,
            Packed::OverBudget,
            Packed::At(2)
        ]
    );
}

#[test]
fn the_refusal_line_includes_an_equal_score() {
    use retrieval::{Verdict, refusal};
    assert_eq!(refusal(1, Some(500), 500, false), Verdict::Answer);
    assert_eq!(refusal(1, Some(499), 500, true), Verdict::LowScore);
    assert_eq!(refusal(1, None, 500, false), Verdict::DegradedPolicy);
    assert_eq!(refusal(1, None, 500, true), Verdict::Answer);
    assert_eq!(refusal(0, Some(900), 0, true), Verdict::NothingPacked);
}
