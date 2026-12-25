# Gate rules

Reasoning is in `docs/statistics.md`. Test vectors are in `golden/gate.json` and `golden/order.json` (the order, and each unit's label bucket).

## Values

- **Unit:** one session. In a test set, one `cluster_id`, or the question itself if it has none.
- **Difference:** D = mean candidate score - mean live score over the unit's questions, from -1 to 1. A question counts only if both releases have a result.
- **Group difference:** the same, using only the unit's questions in that group. Units with none are skipped.
- **Direction:** flip metrics where lower is better before anything else, so above 0 always means the candidate is better.
- **Failures:** a timeout, error or empty answer gets the metric's worst value: 0 where higher is better, 1 where lower is better. It is never dropped. A provider outage or the spending limit stops the run, and the run is "incomplete": it can't promote or roll back.

## Order

Sort units by the lowercase hex SHA-256 of `<seed>:<unit_id>`, then by `unit_id`. The seed is a decimal whole number, stored in the locked config. Results enter the gate in this order. A result that arrives early waits.

**In a canary** the sessions aren't known in advance, and shuffling a growing list would keep changing the past. So units enter in the order `questions` first names them, which must be the order of each session's first question. A session's unit is its sampled questions from the 30 minutes after that first one. Later questions are left out, so a unit never changes once it is in. Labels are still chosen by the hash.

## Interval

For a candidate value m above -1, over differences D1..Dn:

- Bets: 32 values, `f[i] = exp(ln 0.004 + (ln 0.95 - ln 0.004) * i / 31)`, i = 0..31
- `capital(m) = mean over i of product over t of (1 + f[i] * (D[t] - m) / (1 + m))`
- `lower` is the largest m with `capital(m) >= 40`, or -1 if there is none. Capital falls as m rises, so bisect.
- `upper` is minus the `lower` of the negated differences.
- After each look, keep the highest `lower` and the lowest `upper` so far. If they cross, the interval is `inconsistent` from then on.

Work with sums of logs. Capital itself overflows on long runs. Bisect until the gap stops shrinking in 64-bit floats.

## Alarms

Alarms are the primary metric, latency, and each critical group: K in total, so K is always 2 plus the number of critical groups. Each uses `upper` computed with 20 * K in place of 40. The report shows this as `alarm_upper` beside the 95% interval.

**Latency** scores each question 1 when its time is at or under the budget and 0 over it, then uses the same difference. A failed answer counts as over budget. A pair with no recorded time is left out.

**Two extremes.** With no differences yet, `lower` is -1 and `upper` is 1. An alarm for a metric that may not gate (condition 5) can't fire; latency and hard checks still can.

## Which units are in

- A unit enters, in the recorded order, once it has a question with a result from both releases. It counts towards `units`, `look_every`, `min_units` and `max_units` even if the primary metric doesn't apply to it.
- While the run is `running` or `incomplete`, the first unit still missing a result blocks every unit behind it. When it is `complete`, a question missing one side is left out.
- A missing human label blocks in every state.
- A null score means the metric doesn't apply. That question doesn't count for the metric or for group size, but still counts for latency and acceptance.
- The primary metric must range from 0 to 1.

## Decision at each look

Look after every `look_every` units (default 100), and at the end: the run is `complete` or `incomplete`, or `max_units` is reached. The end always gets a look, even with no units in. A `running` run hasn't ended just because every question listed so far has its results: more may come. Check in this order; the first match wins.

| Order | If | Decision |
|---|---|---|
| 1 | A hard check failed, listed in the config or not. This acts at once, even before the first look and in an incomplete run | `roll_back` |
| 2 | The run is incomplete, or a person hasn't accepted every question used so far | `hold` |
| 3 | An alarm's `alarm_upper` is below its line: 0 for the primary in Improve mode, minus the margin otherwise | `roll_back` |
| 4 | Every promotion condition holds | `promote` |
| 5 | `max_units` is reached, or the run is `complete` | `inconclusive` |
| 6 | Anything else | `hold` |

**Promotion conditions**, all needed:

1. Primary `lower` is above 0 (Improve) or above minus the margin (No worse).
2. Every critical group's `lower` is above minus its margin.
3. Every critical group has at least 30 questions, and at least `min_units` units (default 100) are in.
4. Every hard check has run and passed.
5. The primary metric is checked by code, or judge-scored with human labels from this run (below). Never by a judge from the answer model's family.
6. Every question used was accepted by a person.
7. No interval of the primary metric or a critical group has crossed.

A crossed interval means the data doesn't fit the method's assumptions, so it blocks promotion. It doesn't block an alarm, because rolling back is the safe direction.

`promote`, `roll_back` and `inconclusive` are final: later looks don't happen, and new results can't change them. One thing can: if a hard check fails afterwards, a `promote` or `inconclusive` becomes `roll_back`, as a new decision beside the old one. The config is locked, with its hash stored, when the first result arrives.

`roll_back` before any live traffic is shown as "Rejected". It is the same decision.

## Judge-scored metrics

For each unit, F is the judge's difference. People label a random share p of units. A unit is chosen when the first 8 bytes of SHA-256(`label:<seed>:<unit_id>`), as an unsigned big-endian number modulo 10,000, are below `label_share_bp`, and p = `label_share_bp` / 10,000. Each unit is chosen independently. Picking a fixed number of units instead would make later choices depend on earlier ones, which breaks the bound. Labels on other units are ignored.

With `label_share_bp` 0 there is no correction: B is 1 and the judge's raw differences are used, for information only. A failed answer needs no human score, because it already takes the worst value. D is their difference.

- `Z = F` when unlabelled, `Z = F + (D - F) / p` when labelled
- Z lies within `B = 2 / p - 1`. Feed `Z / B` to the gate, and divide the margin by B too. Multiply interval ends by B for the record, then clip them to -1 and 1, also where they appear in reasons. Decisions compare the values before clipping.
- A unit waits until its label arrives.

## Single-release numbers

Metrics about one release are not gate results and use an ordinary interval, labelled "95% interval, one look":

- Percentile bootstrap over units, 10,000 resamples, recorded seed.
- If every unit has the same score, the bootstrap would show no uncertainty at all. Use the Wilson interval with n = units instead.
- Under 30 questions, show the count and "too few to judge", with no interval.

## Reasons

Every decision lists all conditions with `code`, `met`, `value`, `line`, `group`. Codes: `primary_above_line`, `group_above_line`, `group_size`, `min_units`, `hard_check`, `metric_calibrated`, `questions_accepted`, `alarm_primary`, `alarm_group`, `alarm_latency`, `max_sample`, `run_complete`, `interval_consistent`.

`met` says whether the code's own statement is true. For the conditions, true is good. For `alarm_*` it means the alarm fired, and for `max_sample` that `max_units` was reached, or that the run has ended with every listed unit dealt with. Reasons come in the order of the table below, groups in the config's order, and `value` and `line` are written as null when they don't apply. With no look yet, they describe an empty gate.

| Code | `value` | `line` | `group` |
|---|---|---|---|
| `primary_above_line`, then for each group `group_above_line` and `group_size` | `lower`; for `group_size`, questions so far | the line; for `group_size`, 30 | the group |
| `min_units` | units so far | the setting | |
| `hard_check` | `pass`, `fail` or `not_run` | null | the check's name |
| `metric_calibrated` | `code` or `judge` | null | |
| `questions_accepted` | unaccepted questions used | 0 | |
| `alarm_primary`, `alarm_group`, `alarm_latency` | `alarm_upper` | the line | the group |
| `max_sample` | units so far | `max_units` | |
| `run_complete`, `interval_consistent` | null | null | |

When the result is `hold` or `inconclusive` and `primary_above_line` isn't met, add `units_needed`, an estimate of how many more units would meet it if the data keeps its current mean and spread. Take each bet's average log growth per unit, g[i], at the line. Find the smallest total N where the mean over i of exp(N * g[i]) is at least 40. The estimate is N minus the units that have entered, at least 1. Leave it out when the current mean is at or below the line, or when the estimate would pass 1,000,000.

## Input and history

`gate_input` in `records.schema.json` is what the gate reads. The same input always gives the same record, so anyone can check a past decision. `looks` in `gate_decision` keeps every look with every interval (primary, groups in the config's order, latency), which is how the report shows the evidence building up.
