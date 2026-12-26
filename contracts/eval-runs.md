# Eval runs

`records.schema.json` holds the records, `gate.md` the decision, `answer-format.md` the marking, `api.d.ts` the endpoints.

## Test sets

- A domain's test questions come in as the JSON lines of `fixtures.md`. `doc_id` is the document's `external_id`, and group names are matched to the domain's access groups. A name that matches nothing is reported, and that question isn't added.
- Every evidence quote must be found in the parsed text of the named version. If not, the question is added, but it is reported and marked `evidence_not_found`. It still counts in a run, as a failure, because leaving it out would flatter the release.
- `unit_id` is the `cluster_id`. `accepted_by` is never taken from a file: only a signed-in person can accept a question.
- The version of a test set is the SHA-256 of the canonical JSON of its live questions, sorted by ID. Changing a question makes a new version.
- Questions from a `sealed` set are never shown in the interface before a run has used them. Each run on one adds a row to `sealed_looks`, in the transaction that starts it.

## Running

1. **Starting** locks the config (`gate.md`), the test set version, the order and the two releases. Nothing about the run can change after that.
2. **The run asks as the person who started it.** The worker opens a sign-in session for them that carries no refresh token, and closes it when the run ends. If they lose the right to ask as a release, the run stops as `incomplete`. Each question also sends `as_groups` with its asker's groups, so it sees what that asker would see.
3. Both releases answer each question side by side, through the same gateway as everyone else, with `eval` set. Questions go in the recorded order, in batches of `look_every`. After each batch the gate looks, and the run stops as soon as it has decided.
4. Each result is saved as it arrives, so a killed run carries on where it was. Nothing already answered is asked, or paid for, again.
5. A timeout, an error answer and a broken answer are wrong answers. If the models are unavailable or the spending limit is reached, the run stops as `incomplete`: that says nothing about the release.
6. `lost_at` is worked out at once, while the evidence and the trace are both at hand.
7. Before starting, the person sees how many questions will be asked and the most it can cost. A run whose highest cost is over what is left of its budget is refused.

## Scoring

- The main score is `answer.correct`, marked by code against the answer key. An answer the code can't read is `unclear`, counts as wrong, and is listed for a person to check.
- A judge may be shown beside it. It never decides a release until it has been checked against people (SPEC 4.6).

## Who may

`eval.run` to import, start and stop. `eval.read` to look. A platform admin with only totals sees no questions.
