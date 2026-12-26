# Evidence: gate-ready

Commit `513656a`, 2026-12-26T13:28:56Z

## `printf '%s\n' "STUBBED: the model layer. The stub cannot answer a question, so one promoted candidate is better only because it refuses questions the documents do not answer, and another only because a stand-in in the tests (platform/tests/stand_in.py) writes a right, cited sentence for it and a wrong one for the live release. No result about quality, speed or cost of a real model follows from these tests. Stored safety results are files the tests write; the real isolation suite was not run here."`

Exit code 0, 0 s

```
STUBBED: the model layer. The stub cannot answer a question, so one promoted candidate is better only because it refuses questions the documents do not answer, and another only because a stand-in in the tests (platform/tests/stand_in.py) writes a right, cited sentence for it and a wrong one for the live release. No result about quality, speed or cost of a real model follows from these tests. Stored safety results are files the tests write; the real isolation suite was not run here.
```

## `set -o pipefail; uv run pytest platform/tests/test_gate_ready.py platform/tests/test_purge_questions.py -n 3 -vv -p no:warnings | grep -E "PASSED|FAILED|ERROR|passed|failed" | sed -e 's/^\[gw[0-9]\] \[ *[0-9]*%\] //'`

Exit code 0, 139 s

```
PASSED platform/tests/test_gate_ready.py::test_a_passage_from_another_domain_rolls_back_stubbed 
PASSED platform/tests/test_gate_ready.py::test_cost_over_the_limit_rolls_back_at_twenty_answers_stubbed 
PASSED platform/tests/test_gate_ready.py::test_a_passage_from_a_deleted_document_rolls_back_stubbed 
PASSED platform/tests/test_gate_ready.py::test_a_source_that_was_not_in_the_prompt_rolls_back_stubbed 
PASSED platform/tests/test_gate_ready.py::test_a_really_better_release_is_promoted_and_goes_live_stubbed 
PASSED platform/tests/test_gate_ready.py::test_code_that_has_not_been_through_the_suites_holds_stubbed 
PASSED platform/tests/test_gate_ready.py::test_a_stored_failure_rolls_back_before_anything_is_asked_stubbed[fault0] 
PASSED platform/tests/test_gate_ready.py::test_a_stored_failure_rolls_back_before_anything_is_asked_stubbed[fault1] 
PASSED platform/tests/test_gate_ready.py::test_a_job_that_keeps_failing_leaves_the_run_incomplete_stubbed[asking] 
PASSED platform/tests/test_gate_ready.py::test_one_question_nobody_accepted_holds_stubbed 
PASSED platform/tests/test_gate_ready.py::test_a_job_that_keeps_failing_leaves_the_run_incomplete_stubbed[loading] 
PASSED platform/tests/test_gate_ready.py::test_a_stored_failure_rolls_back_before_anything_is_asked_stubbed[fault2] 
PASSED platform/tests/test_gate_ready.py::test_a_run_whose_workers_all_died_is_ended_by_the_last_try_stubbed 
PASSED platform/tests/test_gate_ready.py::test_a_stored_failure_rolls_back_before_anything_is_asked_stubbed[fault3] 
PASSED platform/tests/test_gate_ready.py::test_a_question_is_read_and_accepted_only_by_someone_who_may_stubbed 
PASSED platform/tests/test_gate_ready.py::test_an_answer_whose_access_changed_while_it_was_made_is_left_out_stubbed 
PASSED platform/tests/test_gate_ready.py::test_retiring_and_changing_a_question_stubbed 
PASSED platform/tests/test_gate_ready.py::test_a_document_deleted_and_purged_after_an_answer_is_no_leak_stubbed 
PASSED platform/tests/test_gate_ready.py::test_reading_sealed_questions_is_logged_and_counted_at_the_start_of_a_run_stubbed 
PASSED platform/tests/test_gate_ready.py::test_gate_settings_are_shown_locked_and_limited_stubbed 
PASSED platform/tests/test_gate_ready.py::test_a_continued_run_takes_acceptance_as_it_is_then_and_keeps_its_decisions_stubbed 
PASSED platform/tests/test_gate_ready.py::test_a_source_that_was_shown_must_have_been_in_the_prompt[changes0-Eighteen weeks.-False] 
PASSED platform/tests/test_gate_ready.py::test_a_source_that_was_shown_must_have_been_in_the_prompt[changes1-Eighteen weeks [1].-False] 
PASSED platform/tests/test_gate_ready.py::test_a_source_that_was_shown_must_have_been_in_the_prompt[changes2-Eighteen weeks [2].-True] 
PASSED platform/tests/test_gate_ready.py::test_a_source_that_was_shown_must_have_been_in_the_prompt[changes3--True] 
PASSED platform/tests/test_gate_ready.py::test_a_source_that_was_shown_must_have_been_in_the_prompt[changes4--True] 
PASSED platform/tests/test_gate_ready.py::test_a_check_that_fails_later_is_kept_beside_the_decision_already_made_stubbed 
PASSED platform/tests/test_gate_ready.py::test_the_code_version_changes_with_the_code_and_matches_nothing_while_uncommitted 
PASSED platform/tests/test_gate_ready.py::test_pelorant_continue_carries_a_run_on_stubbed 
PASSED platform/tests/test_purge_questions.py::test_no_word_of_a_deleted_document_is_left_after_a_run_quoted_it_stubbed 
PASSED platform/tests/test_gate_ready.py::test_record_safety_stores_a_result_that_the_service_cannot_write 
PASSED platform/tests/test_gate_ready.py::test_a_file_with_nothing_about_deleting_says_nothing_about_deleted_content 
PASSED platform/tests/test_purge_questions.py::test_a_quoting_question_is_cleared_from_traces_that_never_had_the_document_stubbed 
PASSED platform/tests/test_purge_questions.py::test_a_run_waiting_when_the_purge_ran_ends_saying_why_and_asks_nothing_stubbed 
PASSED platform/tests/test_purge_questions.py::test_a_run_whose_questions_were_deleted_cannot_be_continued_stubbed 
PASSED platform/tests/test_purge_questions.py::test_a_run_stops_asking_from_the_moment_of_deletion_stubbed 
PASSED platform/tests/test_purge_questions.py::test_a_run_started_while_a_purge_removes_its_questions_keeps_no_copy_stubbed 
PASSED platform/tests/test_purge_questions.py::test_a_copy_another_domain_still_needs_is_that_domains_stubbed[true-True] 
PASSED platform/tests/test_purge_questions.py::test_a_copy_another_domain_still_needs_is_that_domains_stubbed[question_id <> 'q-009'-False] 
PASSED platform/tests/test_purge_questions.py::test_a_purge_that_cannot_remove_a_copy_is_not_finished_stubbed 
PASSED platform/tests/test_purge_questions.py::test_a_purge_killed_at_any_step_still_removes_the_questions_and_copies_stubbed[purge:passages] 
PASSED platform/tests/test_purge_questions.py::test_a_purge_killed_at_any_step_still_removes_the_questions_and_copies_stubbed[purge:traces] 
PASSED platform/tests/test_purge_questions.py::test_a_purge_killed_at_any_step_still_removes_the_questions_and_copies_stubbed[purge:tests] 
PASSED platform/tests/test_purge_questions.py::test_a_purge_killed_at_any_step_still_removes_the_questions_and_copies_stubbed[purge:copies-deleted] 
PASSED platform/tests/test_purge_questions.py::test_a_copy_is_found_by_question_by_evidence_and_by_near_miss 
PASSED platform/tests/test_purge_questions.py::test_a_purge_killed_at_any_step_still_removes_the_questions_and_copies_stubbed[purge:check] 
PASSED platform/tests/test_gate_ready.py::test_a_suite_failing_after_the_run_stops_the_decision_being_used_stubbed 
PASSED platform/tests/test_gate_ready.py::test_right_cited_answers_to_answerable_questions_are_promoted_stubbed 
PASSED platform/tests/test_gate_ready.py::test_a_passage_the_asker_cannot_open_rolls_back_stubbed 
======================== 49 passed in 136.76s (0:02:16) ========================
```

## `uv run pytest evals/tests platform/tests -n 3 -p no:warnings -rfEs`

Exit code 1, 369 s

```
[gw0] darwin -- Python 3.14.11 /Users/rawatrah/work/Upbott/apps/end-of-year-madness/.worktrees/gate-ready/.venv/bin/python

reader = <tests.reads_stack.Publisher object at 0x11a900d70>
programs = Stack(settings=Settings(secrets_dir=PosixPath('/Users/rawatrah/work/Upbott/apps/end-of-year-madness/.data/secrets'), c...'http://127.0.0.1:62078', models='http://127.0.0.1:62077', collection='test_platform_01a2b28c9db67581b12c2b2d699f3733')
settings = Settings(secrets_dir=PosixPath('/Users/rawatrah/work/Upbott/apps/end-of-year-madness/.data/secrets'), contracts_dir=Po...ffdbc2', s3_endpoint='http://127.0.0.1:58333', s3_bucket='test-platform-gw0-63ffdbc2', models_url='http://127.0.0.1:9')
db = <pelorant_platform.core.db.Database object at 0x11966ef30>

    async def test_a_replayed_line_is_what_a_release_with_that_line_really_does_stubbed_models(
        reader: Publisher, programs: Stack, settings: Settings, db: Database
    ) -> None:
        made = await publish(reader, hr_documents(), live=ANSWERS, candidate={**ANSWERS, "keep": 4})
        # Every fourth question of the dev set; PELORANT_REPLAY_ALL=1 asks all 240, which takes minutes.
        step = 1 if os.environ.get("PELORANT_REPLAY_ALL") == "1" else 4
        every = (HR / "questions.dev.jsonl").read_text(encoding="utf-8").strip().splitlines()
        source = "\n".join(every[::step])
        extra = [
            # Too slow for the reranker's budget: answered without a score.
            question(901, text="How many days of bereavement leave do staff get? [[stub:delay_ms=3500]]"),
            unanswerable(902, text="Who won the works raffle? [[stub:delay_ms=3500]]"),
            # Before any document took effect: nothing to pack.
            unanswerable(903, as_of="2001-01-01"),
        ]
        extra = [{**q, "evidence": []} if q["key"]["type"] == "refusal" else q for q in extra]
        extra[0]["evidence"] = json.loads(source.splitlines()[0])["evidence"]
        imported = await import_questions(reader, made, source + "\n" + lines(extra))
        assert imported["problems"] == []
        should_refuse = {
            b["question_id"]: b["key"]["type"] == "refusal"
            for b in (json.loads(line) for line in (source + "\n" + lines(extra)).splitlines())
        }
    
        first = await single_run(reader, programs, settings, db, made)
        base = await answers(reader, first)
        replay = await line_of(reader, made, first)
        assert (replay["line_now"], replay["lowest_line"], replay["data"]) == (None, None, "fixture")
        assert replay["questions"] == len(base) == len(should_refuse)
        assert replay["now"] == {"line": None, **counts(base, should_refuse)}
        for unscored in ("q-901", "q-902", "q-903"):
>           assert base[unscored].score is None, unscored
E           AssertionError: q-901
E           assert 307692 is None
E            +  where 307692 = Answer(refused=False, right=False, failed=None, score=307692).score

platform/tests/test_refusal_line.py:118: AssertionError
----------------------------- Captured stderr call -----------------------------
2026-12-26 19:06:23,373 INFO pelorant.access POST /auth/sign-in 200 35ms
2026-12-26 19:06:23,459 INFO pelorant.access POST /organisations/01a2b291-0294-7664-bad8-d67f1dcb49ae/domains/01a2b291-029a-7762-b7d2-3c6eecea0f1b/test-sets 200 86ms
2026-12-26 19:06:23,486 INFO pelorant.access POST /auth/sign-in 200 26ms
2026-12-26 19:06:52,850 INFO pelorant.access POST /auth/sign-in 200 26ms
2026-12-26 19:06:52,861 INFO pelorant.access GET /organisations/01a2b291-0294-7664-bad8-d67f1dcb49ae/domains/01a2b291-029a-7762-b7d2-3c6eecea0f1b/runs/01a2b291-19d1-74e3-bcc4-c38a31d01c38/refusal-line 200 11ms
------------------------------ Captured log call -------------------------------
INFO     pelorant.access:access_log.py:53 POST /auth/sign-in 200 35ms
INFO     pelorant.access:access_log.py:53 POST /organisations/01a2b291-0294-7664-bad8-d67f1dcb49ae/domains/01a2b291-029a-7762-b7d2-3c6eecea0f1b/test-sets 200 86ms
INFO     pelorant.access:access_log.py:53 POST /auth/sign-in 200 26ms
INFO     pelorant.access:access_log.py:53 POST /auth/sign-in 200 26ms
INFO     pelorant.access:access_log.py:53 GET /organisations/01a2b291-0294-7664-bad8-d67f1dcb49ae/domains/01a2b291-029a-7762-b7d2-3c6eecea0f1b/runs/01a2b291-19d1-74e3-bcc4-c38a31d01c38/refusal-line 200 11ms
=========================== short test summary info ============================
FAILED platform/tests/test_refusal_line.py::test_a_replayed_line_is_what_a_release_with_that_line_really_does_stubbed_models
SKIPPED [1] platform/tests/test_reads_scale.py:43: set PELORANT_SCALE=1
1 failed, 933 passed, 1 skipped in 368.39s (0:06:08)
```

## `uv run ruff check .`

Exit code 0, 0 s

```
All checks passed!
```

## `uv run ruff format --check .`

Exit code 0, 1 s

```
247 files already formatted
```

## `uv run mypy evals platform`

Exit code 0, 1 s

```
Success: no issues found in 181 source files
```

## `uv run python scripts/check_boundaries.py`

Exit code 0, 0 s

```
Boundaries hold in 391 files.
```
