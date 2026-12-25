# Run: uv run --no-project --python 3.14 --with mpmath==1.3.0 python contracts/golden/generate_gate.py contracts/golden/gate.json
# Produces contracts/golden/gate.json with plain-float maths, and cross-checks it at 50 digits.
import json, math, random, sys
from mpmath import mp, mpf
mp.dps = 50
N, LO, HI, REJ = 32, 0.004, 0.95, 40.0
BETS = [math.exp(math.log(LO) + (math.log(HI) - math.log(LO)) * i / (N - 1)) for i in range(N)]
def logcap(ds, m):
    logs = []
    for f in BETS: logs.append(math.fsum(math.log1p(f * (d - m) / (1 + m)) for d in ds))
    top = max(logs); return top + math.log(math.fsum(math.exp(x - top) for x in logs) / N)
def capital(ds, m): return math.exp(logcap(ds, m))
def capital_mp(ds, m):
    b = [mp.exp(mp.log(mpf('0.004')) + (mp.log(mpf('0.95')) - mp.log(mpf('0.004'))) * i / (N - 1)) for i in range(N)]
    t = mpf(0)
    for f in b:
        p = mpf(1)
        for d in ds: p *= 1 + f * (mpf(d) - mpf(m)) / (1 + mpf(m))
        t += p
    return t / N
def lower(ds, rej=REJ):
    # Largest m with capital >= 40. Capital falls as m rises, so bisection is exact.
    lo, hi = -1.0, 1.0
    if not ds or logcap(ds, -1 + 1e-12) < math.log(rej): return -1.0
    lo = -1 + 1e-12
    for _ in range(200):
        mid = (lo + hi) / 2
        if mid in (lo, hi): break
        if logcap(ds, mid) >= math.log(rej): lo = mid
        else: hi = mid
    return lo
def interval(ds): return lower(ds), -lower([-d for d in ds])
def running(ds, looks):
    L, U = -1.0, 1.0; out = []
    for n in looks:
        l, u = interval(ds[:n]); L, U = max(L, l), min(U, u)
        out.append({"n": n, "lower_now": l, "upper_now": u, "lower": L, "upper": U})
    return out
wl = lambda w, l, t: [1.0] * w + [-1.0] * l + [0.0] * t
cases = []
for name, ds in [("60 wins, 20 losses, 120 ties", wl(60, 20, 120)), ("45 wins, 25 losses, 130 ties", wl(45, 25, 130)),
                 ("all ties", wl(0, 0, 200)), ("all wins", wl(50, 0, 0)), ("one session", [1.0]), ("no sessions", [])]:
    l, u = interval(ds); c = {str(m): capital(ds, m) for m in (0.0, -0.02, 0.05)}
    for m, v in c.items():
        r = capital_mp(ds, m); assert abs(mpf(v) - r) <= abs(r) * mpf('1e-11'), (name, m, v, r)
    cases.append({"name": name, "differences": ds, "capital": c, "lower": l, "upper": u, "alarm_upper": {str(k): -lower([-d for d in ds], 20.0 * k) for k in (2, 3, 5)}})
rng = random.Random(20261225)
seq = [rng.choices([-1.0, -0.5, 0.0, 0.5, 1.0], [6, 6, 60, 12, 16])[0] for _ in range(600)]
looks = [50, 100, 150, 200, 300, 400, 500, 600]
gate = {"note": "Differences are candidate minus live, one per session, in recorded shuffle order. Match lower and upper within 1e-9, capital within 1e-9 relative.",
        "bets": BETS, "reject_at": 40, "fixed": cases, "running": {"differences": seq, "looks": running(seq, looks)}}
json.dump(gate, open(sys.argv[1], "w"), indent=1)
for c in cases: print(f"{c['name']:32} cap0={c['capital']['0.0']:.4f} [{c['lower']:+.6f}, {c['upper']:+.6f}]")
for r in gate["running"]["looks"]: print(r["n"], f"{r['lower']:+.4f} {r['upper']:+.4f}")
