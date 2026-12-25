# Gate rules

Reasoning is in `docs/statistics.md`. Test vectors are in `golden/gate.json` and `golden/order.json`.

## Values

- **Unit:** one session. In a test set, one `cluster_id`, or the question itself if it has none.
- **Difference:** D = mean candidate score - mean live score over the unit's questions, from -1 to 1. A question counts only if both releases have a result.
- **Group difference:** the same, using only the unit's questions in that group. Units with none are skipped.
- **Direction:** flip metrics where lower is better before anything else, so above 0 always means the candidate is better.
- **Failures:** a timeout, error or empty answer gets the metric's worst value: 0 where higher is better, 1 where lower is better. It is never dropped. A provider outage or the spending limit stops the run, and the run is "incomplete": it can't promote or roll back.

## Order

Sort units by the lowercase hex SHA-256 of `<seed>:<unit_id>`, then by `unit_id`. The seed is a decimal whole number, stored in the locked config. Results enter the gate in this order. A result that arrives early waits.

## Interval

For a candidate value m above -1, over differences D1..Dn:

- Bets: 32 values, `f[i] = exp(ln 0.004 + (ln 0.95 - ln 0.004) * i / 31)`, i = 0..31
- `capital(m) = mean over i of product over t of (1 + f[i] * (D[t] - m) / (1 + m))`
- `lower` is the largest m with `capital(m) >= 40`, or -1 if there is none. Capital falls as m rises, so bisect.
- `upper` is minus the `lower` of the negated differences.
- After each look, keep the highest `lower` and the lowest `upper` so far. If they cross, report `inconsistent` and hold.

Work with sums of logs. Capital itself overflows on long runs. Bisect until the gap stops shrinking in 64-bit floats.

## Alarms

Alarms are the primary metric, latency, and each critical group: K in total. Each uses `upper` computed with 20 * K in place of 40. The report shows this as `alarm_upper` beside the 95% interval.

**Latency** scores each question 1 within budget and 0 over it, then uses the same difference.

## Decision at each look

Look after every `look_every` units (default 100) and at the end. Check in this order; the first match wins.

| Order | If | Decision |
|---|---|---|
| 1 | A hard check failed | `roll_back` |
| 2 | An alarm's `alarm_upper` is below its line: 0 for the primary in Improve mode, minus the margin otherwise | `roll_back` |
| 3 | Every promotion condition holds | `promote` |
| 4 | The maximum sample or the end of the test set is reached | `inconclusive` |
| 5 | Anything else | `hold` |

**Promotion conditions**, all needed:

1. Primary `lower` is above 0 (Improve) or above minus the margin (No worse).
2. Every critical group's `lower` is above minus its margin.
3. Every critical group has at least 30 questions, and at least `min_units` units (default 100) are in.
4. Every hard check has run and passed.
5. Every gating metric is checked by code, or judge-scored with human labels from this run (below). Never by a judge from the answer model's family.
6. Every question used was accepted by a person. If not, the decision is `hold` with `unaccepted_questions`, whatever the numbers say.

A decision is final. The config is locked, with its hash stored, when the first result arrives.

`roll_back` before any live traffic is shown as "Rejected". It is the same decision.

## Judge-scored metrics

For each unit, F is the judge's difference. People label a random share p of units, chosen before the run by the hash order of `label:<seed>:<unit_id>`. D is their difference.

- `Z = F` when unlabelled, `Z = F + (D - F) / p` when labelled
- Z lies within `B = 2 / p - 1`. Feed `Z / B` to the gate, and divide the margin by B too. Multiply interval ends by B for display.
- A unit waits until its label arrives.

## Single-release numbers

Metrics about one release are not gate results and use an ordinary interval, labelled "95% interval, one look":

- Percentile bootstrap over units, 10,000 resamples, recorded seed.
- If every unit has the same score, the bootstrap would show no uncertainty at all. Use the Wilson interval with n = units instead.
- Under 30 questions, show the count and "too few to judge", with no interval.

## Reasons

Every decision lists all conditions with `code`, `met`, `value`, `line`, `group`. Codes: `primary_above_line`, `group_above_line`, `group_size`, `min_units`, `hard_check`, `metric_calibrated`, `questions_accepted`, `alarm_primary`, `alarm_group`, `alarm_latency`, `max_sample`, `run_complete`, `interval_consistent`.

When the result is `hold` or `inconclusive`, add `units_needed`: a rough estimate of how many more units would settle the primary metric if the current mean and spread continue. Mark it as an estimate, and leave it out when the current mean is on the wrong side of the line.
