"""Reference for the small formulas in ../retrieval.md, ../positions.md and ../gate.md.

Run: uv run --no-project --python 3.14 --with rfc8785==0.1.4 python contracts/golden/generate.py
Product code must match the JSON files, and must not import this file.
"""
import hashlib, json, pathlib, random, re, unicodedata
import rfc8785

HERE = pathlib.Path(__file__).parent
sha = lambda s: hashlib.sha256(s if isinstance(s, bytes) else s.encode()).hexdigest()

def save(name, data):
    (HERE / name).write_text(json.dumps(data, indent=1, ensure_ascii=True) + "\n")

def fuse(dense, keyword, wd, wk, k):
    none = 10**9
    rows = []
    for c in sorted(set(dense) | set(keyword)):
        d = dense.index(c) + 1 if c in dense else None
        s = keyword.index(c) + 1 if c in keyword else None
        score = (wd * 10**9 // (k + d) if d else 0) + (wk * 10**9 // (k + s) if s else 0)
        rows.append({"chunk_id": c, "dense_rank": d, "keyword_rank": s, "score": score})
    return sorted(rows, key=lambda r: (-r["score"], r["dense_rank"] or none, r["keyword_rank"] or none, r["chunk_id"]))

rng = random.Random(7)
ids = [f"c{i:03}" for i in range(60)]
cases = [("overlap", ["a", "b", "c"], ["c", "a", "d"], 5000, 5000, 60), ("mirror tie", ["a", "b"], ["b", "a"], 5000, 5000, 60),
         ("keyword only", [], ["x", "y"], 5000, 5000, 60), ("zero weight keeps the passage", ["a"], ["b"], 10000, 0, 60), ("both empty", [], [], 5000, 5000, 60),
         ("large", rng.sample(ids, 40), rng.sample(ids, 40), 6500, 3500, 20)]
save("fusion.json", [{"name": n, "dense": d, "keyword": s, "weight_dense_bp": wd, "weight_keyword_bp": wk, "k": k, "expected": fuse(d, s, wd, wk, k)} for n, d, s, wd, wk, k in cases])

pairs = [(f"exp-{e}", f"session-{i}") for e in "ab" for i in range(12)] + [("exp-é", "séance"), ("", "")]
save("bucket.json", [{"experiment_id": e, "session_id": s, "bucket": int(sha(f"{e}:{s}")[:16], 16) % 10000} for e, s in pairs])

def cache_key(org, domain, release, groups, tomb, as_of, question):
    q = re.sub(r"\s+", " ", unicodedata.normalize("NFC", question).strip())
    access = hashlib.sha256(rfc8785.dumps(sorted(set(groups)))).hexdigest()
    body = {"org_id": org, "domain_id": domain, "release_id": release, "access_hash": access, "tombstone_version": tomb, "as_of": as_of, "question": q}
    return {"access_hash": access, "canonical": rfc8785.dumps(body).decode(), "key": hashlib.sha256(rfc8785.dumps(body)).hexdigest()}
base = dict(org="o1", domain="d1", release="r1", groups=["b", "a", "a"], tomb=3, as_of="2026-12-25", question="  How much\n leave do I get? ")
variants = [("base", {}), ("same after cleaning", {"question": "How much leave do I get?", "groups": ["a", "b"]}), ("case matters", {"question": "how much leave do I get?"}),
            ("decomposed accent", {"question": "Cafe\u0301 allowance"}), ("other organisation", {"org": "o2"}), ("fewer groups", {"groups": ["a"]}), ("after a deletion", {"tomb": 4})]
save("cache-key.json", [{"name": n, "input": base | v, **cache_key(**(base | v))} for n, v in variants])

def pos(raw, needle):
    t = unicodedata.normalize("NFC", raw.replace("\r\n", "\n").replace("\r", "\n").replace("\0", ""))
    n = unicodedata.normalize("NFC", needle); i = t.index(n)
    return {"raw": raw, "normalised": t, "needle": n, "start": i, "end": i + len(n), "utf8_start": len(t[:i].encode()), "utf16_start": len(t[:i].encode("utf-16-le")) // 2}
save("positions.json", [pos("Plain text here", "text"), pos("Café: 12 weeks", "12 weeks"), pos("Cafe\u0301: 12 weeks", "12 weeks"), pos("a\r\nb\rc 😀 torque 45 N·m", "45 N·m"), pos("😀😀 end", "end"), pos("nul\0l byte", "byte"), pos("हिन्दी 7 दिन", "7")])

units = [f"q-{i:04}" for i in range(1, 31)]
save("order.json", [{"seed": s, "units": units, "order": sorted(units, key=lambda u: (sha(f"{s}:{u}"), u)), "label_bucket": {u: int(sha(f"label:{s}:{u}")[:16], 16) % 10_000 for u in units}} for s in (1, 20261225)])
print("written:", sorted(p.name for p in HERE.glob("*.json")))
