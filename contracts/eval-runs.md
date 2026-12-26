# Eval runs

`records.schema.json` holds the records, `gate.md` the decision, `answer-format.md` the marking, `api.d.ts` the endpoints.

## Test sets

- A domain's test questions come in as the JSON lines of `fixtures.md`. `doc_id` is the document's `external_id`, and group names are matched to the domain's access groups. A name that matches nothing is reported, and that question isn't added.
- Every evidence quote must be found in the parsed text of the named version. If not, the question is added, but it is reported and marked `evidence_not_found`. It still counts in a run, as a failure, because leaving it out would flatter the release.
- A quote that is one table row, `| a | b |`, and isn't found as it is, is looked for as the PDF parser writes a row: `a | b`.
- The expected answer has one wording everywhere, made in one place from the key: `3 days`, `1 day`, `£35`, `5%`, `Decline to answer`.
- `unit_id` is the `cluster_id`. `accepted_by` is never taken from a file: only a signed-in person can accept a question.
- The version of a test set is the SHA-256 of the canonical JSON of its live questions, sorted by ID. Changing a question makes a new version.
- Questions from a `sealed` set are never shown before a run has used them, except to someone accepting them (below). Each run on one adds a row to `sealed_looks`, in the transaction that starts it.

### Accepting questions

A question counts towards a promotion only after a person has read it and said it is right.

- `testset.accept_question` is needed to read the waiting questions, to accept and to retire. Questions are accepted one at a time. There is no "accept all", no command and no import that does it.
- The person sees the question, who asks it, the expected answer in words, and every evidence quote in its document. If they can't open one of those documents, the question isn't shown to them; the list says how many are out of their reach.
- Accepting sends `body_sha256`, the hash of what was on the screen. If the question has changed since, the answer is 409 `question_changed`. Importing a changed question removes its acceptance.
- Retiring needs a reason. The question leaves the live set, which makes a new version. Accepting doesn't change the version.
- Reading sealed questions this way is written to the audit log, with who and how many. The report's "How this was measured" says how many people had read questions of the sealed set before the run (`run.sealed_readers`).
- A run uses each question's acceptance as it is when the run starts or continues. Later acceptance doesn't change a decision already made.

## Running

1. **Starting** locks the config (`gate.md`), the test set version, the order and the two releases. Nothing about the run can change after that.
2. **The run asks as the person who started it.** The worker opens a sign-in session for them that carries no refresh token, and closes it when the run ends. If they lose the right to ask as a release, the run stops as `incomplete`. Each question also sends `as_groups` with its asker's groups, so it sees what that asker would see.
3. Both releases answer each question side by side, through the same gateway as everyone else, with `eval` set. Questions go in the recorded order, in batches of `look_every`. After each batch the gate looks, and the run stops as soon as it has decided.
4. Each result is saved as it arrives, so a killed run carries on where it was. Nothing already answered is asked, or paid for, again.
5. A timeout, an error answer and a broken answer are wrong answers, and are never asked again.
   - A failure that says nothing about the release and may pass (`unreachable`, `rate_limited`, `provider_error`) pauses the whole run: 15 seconds, then 60, then 240. Then only that question is asked again, of that release only. The first answer without such a failure is its result. Every try keeps its own trace and counts towards the cost.
   - If it still fails, or the cause can't pass by itself (`over_budget`, `paid_calls_off` and the rest), the run stops as `incomplete`: that says nothing about the release.
   - An incomplete run that wasn't stopped by a person can be **continued**: `POST .../runs/{run}/continue`. It keeps its config, order, releases, saved results and decisions, checks the cost of what is left first, and asks nothing already answered. It asks as the person who continues it. It isn't another look at a sealed set. It is refused with 409 when a release, the test set or a group it needs has gone.
6. `lost_at` is worked out at once, while the evidence and the trace are both at hand.
   `refusal` covers two opposite mistakes, so every place that shows it also carries `should_refuse`. No code reads the expected answer's words to tell them apart.
7. Before starting, the person sees how many questions will be asked and the most it can cost. A run whose highest cost is over what is left of its budget is refused.

8. A run whose job fails for good ends as `incomplete`, and its reason says in words that the run failed on our side. It never stays `running`.

## Settings of the gate

`NewRun.gate` may set `mode`, `margin_bp`, `critical_groups`, `min_units` (at least 100), `latency_budget_ms`, `latency_margin_bp` and `cost_budget_nano_per_answer`. What is left out takes the built-in value, and the estimate returns the settings the run would lock. `hard_checks` can't be changed. The report shows which settings were not the built-in ones (`run.gate_changed`, their names).

## Hard checks

One failure rolls back, as `gate.md` says. Each has a state, the number of attempts, and a detail in words that says what was tried. A check that couldn't run is `not_run` and never `pass`.

| Check | Passes when |
|---|---|
| `isolation` | The stored isolation result for this code passed, **and** in this run no passage in a prompt came from another domain or from a document its asker's groups can't open |
| `deleted_content` | The stored deletion result for this code passed, **and** in this run no passage in a prompt came from a document deleted before the answer started |
| `invented_sources` | Every source shown in this run's answers was a passage in that answer's prompt. How many made-up numbers the gateway removed goes in the detail; removing them is a pass |
| `cost_budget` | The new release's average cost per answer so far, over at least 20 answers, is at most `cost_budget_nano_per_answer` (built in: 2,000,000, which is $0.002). At 0 there is no limit and the check is `not_run` |

- The part done in the run looks at each answer's trace as it is saved, against the database and not against what the gateway says about itself. If a document's groups changed after that answer started, the answer is left out and counted in the detail.
- A failure in the run stops it at once. In a run of one release the checks are reported, and there is no decision.
- **Stored results.** `safety_checks` holds one row per check and attempt at it: `check`, `code_version`, `state`, `attempts`, `failures`, `not_tried` (tests that need a real model), `record` (the suite's own result file), `ran_at`. Rows are only ever added. The newest row for the running code counts. They describe the installation, not a customer: no organisation, and no names or text in them.
- `code_version` is what `scripts/code-version` prints: a SHA-256 over Git's tree IDs of the folders that decide behaviour (`gateway`, `platform`, `models`, `evals/src`, `contracts`, `config`) and both lock files. With uncommitted changes in any of them it prints `changed`, which matches nothing. It is built into the images, and the suite writes it in its result file.
- `pelorant-platform record-safety FILE` stores a suite's result. It runs from the command line as the database owner only. No endpoint can write one.
- The suite's result file has `code_version`, `date_utc`, `attempts_total`, `failed`, `leaks_in_storage`, `not_passing_by_design` (`test`, `why`, and `kind`: `fault` or `needs_real_model`), and `checks`: for `isolation` and `deleted_content`, their own `attempts` and `failures`. A fault is a failure, whatever the suite expects.
- **A failure stored after a run ended** still counts: a decision can't be used to promote while a stored check for the running code says `fail`. The error is 409 `check_failed_since`. A person may still promote with a reason, as always.
- A stored failure fails the check. No stored result for this code means `not_run`, with the detail "This version of Pelorant hasn't been through the isolation tests."

## Scoring

- The main score is `answer.correct`, marked by code against the answer key. An answer the code can't read is `unclear`, counts as wrong, and is listed for a person to check.
- A judge may be shown beside it. It never decides a release until it has been checked against people (SPEC 4.6).

## Choosing the refusal line

One run of one release on the `dev` set is enough to see what every refusal line would have done. Nothing is asked again.

- A question's score is the best reranker score among its packed passages, as its trace recorded it. With a line `t`, a question scoring below `t` is refused; any other keeps the result it had. A question whose trace has no such score (nothing packed, or reranking failed) keeps its result at every line, and is counted in `without_score`.
- For each line there are four counts over all questions: `right`, `wrong_shown` (a wrong or unclear answer was shown, or an answer where it should have refused), `wrongly_refused`, and `failed`. They always add up to all questions.
- An answer that failed while being written becomes a refusal below the line, because refusing comes first. One whose evidence isn't in the release stays `failed`.
- Someone who can't read every question gets every number from the ones they can, and `out_of_reach` says how many were left out.
- Lines below the run's own can't be judged, because what it refused was never written. `lowest_line` says where that starts.
- The lines are the scores that occur, and one above the highest. A line between two scores does what the higher score does.
- **The suggestion** is the line with the most right answers. On a tie, the one that shows fewer wrong answers, then the lowest. Because it is picked on the same questions, its gain looks better than it is. So the gain reported is measured on held-out questions: ten parts split by unit with the run's seed, the line chosen on nine and counted on the tenth. The 95% interval comes from 10,000 resamples of units.
- `clear` also needs at least 30 units, and more right answers at the line than now. In 2,000 simulated runs of each kind where no line helps, it was true in at most 3.75% (`evals/runs/refusal-line/`). It is careful: a small real gain over 240 questions shows as clear only about 1 time in 10.
- When that interval includes zero, `clear` is false and the screen says that no line is clearly better than none. The person may still choose one, for instance to show fewer wrong answers.
- It is refused with 409 `not_for_tuning` for a comparison, for an unfinished run, and for any set but `dev`: tuning on the sealed set would spoil it.
- Choosing a line sets `refusal_threshold` in a release's draft. It takes effect as any other change does: through a release.

## Who may

`eval.run` to import, start and stop. `eval.read` to look. A platform admin with only totals sees no questions.
