# Evidence: gate-ready

Commit `79c3a82`, 2026-12-26T06:22:31Z

## `printf '%s\n' "STUBBED: the model layer. The stub cannot answer a question, so the candidate that is promoted here is better only because it refuses questions the documents do not answer. No result about quality, speed or cost of a real model follows from these tests. Stored safety results are files the tests write; the real isolation suite was not run here."`

Exit code 0, 0 s

```
STUBBED: the model layer. The stub cannot answer a question, so the candidate that is promoted here is better only because it refuses questions the documents do not answer. No result about quality, speed or cost of a real model follows from these tests. Stored safety results are files the tests write; the real isolation suite was not run here.
```

## `uv run pytest platform/tests/test_gate_ready.py -n 4 -vv -p no:warnings | grep -E "PASSED|FAILED|ERROR|passed|failed" | sed -e 's/^\[gw[0-9]\] \[ *[0-9]*%\] //'`

Exit code 0, 55 s

```
PASSED platform/tests/test_gate_ready.py::test_a_source_that_was_not_in_the_prompt_rolls_back_stubbed 
PASSED platform/tests/test_gate_ready.py::test_a_passage_from_another_domain_rolls_back_stubbed 
PASSED platform/tests/test_gate_ready.py::test_cost_over_the_limit_rolls_back_at_twenty_answers_stubbed 
PASSED platform/tests/test_gate_ready.py::test_a_passage_from_a_deleted_document_rolls_back_stubbed 
PASSED platform/tests/test_gate_ready.py::test_a_stored_failure_rolls_back_before_anything_is_asked_stubbed[fault1] 
PASSED platform/tests/test_gate_ready.py::test_an_answer_whose_access_changed_while_it_was_made_is_left_out_stubbed 
PASSED platform/tests/test_gate_ready.py::test_a_document_deleted_and_purged_after_an_answer_is_no_leak_stubbed 
PASSED platform/tests/test_gate_ready.py::test_gate_settings_are_shown_locked_and_limited_stubbed 
PASSED platform/tests/test_gate_ready.py::test_a_job_that_keeps_failing_leaves_the_run_incomplete_stubbed[asking] 
PASSED platform/tests/test_gate_ready.py::test_a_job_that_keeps_failing_leaves_the_run_incomplete_stubbed[loading] 
PASSED platform/tests/test_gate_ready.py::test_a_run_whose_workers_all_died_is_ended_by_the_last_try_stubbed 
PASSED platform/tests/test_gate_ready.py::test_a_question_is_read_and_accepted_only_by_someone_who_may_stubbed 
PASSED platform/tests/test_gate_ready.py::test_retiring_and_changing_a_question_stubbed 
PASSED platform/tests/test_gate_ready.py::test_reading_sealed_questions_is_logged_and_counted_at_the_start_of_a_run_stubbed 
PASSED platform/tests/test_gate_ready.py::test_a_continued_run_takes_acceptance_as_it_is_then_and_keeps_its_decisions_stubbed 
PASSED platform/tests/test_gate_ready.py::test_a_check_that_fails_later_is_kept_beside_the_decision_already_made_stubbed 
PASSED platform/tests/test_gate_ready.py::test_record_safety_stores_a_result_that_the_service_cannot_write 
PASSED platform/tests/test_gate_ready.py::test_a_file_with_nothing_about_deleting_says_nothing_about_deleted_content 
PASSED platform/tests/test_gate_ready.py::test_a_source_that_was_shown_must_have_been_in_the_prompt[changes0-Eighteen weeks.-False] 
PASSED platform/tests/test_gate_ready.py::test_a_source_that_was_shown_must_have_been_in_the_prompt[changes1-Eighteen weeks [1].-False] 
PASSED platform/tests/test_gate_ready.py::test_a_source_that_was_shown_must_have_been_in_the_prompt[changes2-Eighteen weeks [2].-True] 
PASSED platform/tests/test_gate_ready.py::test_a_source_that_was_shown_must_have_been_in_the_prompt[changes3--True] 
PASSED platform/tests/test_gate_ready.py::test_a_source_that_was_shown_must_have_been_in_the_prompt[changes4--True] 
PASSED platform/tests/test_gate_ready.py::test_the_code_version_changes_with_the_code_and_matches_nothing_while_uncommitted 
PASSED platform/tests/test_gate_ready.py::test_assay_continue_carries_a_run_on_stubbed 
PASSED platform/tests/test_gate_ready.py::test_a_really_better_release_is_promoted_and_goes_live_stubbed 
PASSED platform/tests/test_gate_ready.py::test_a_passage_the_asker_cannot_open_rolls_back_stubbed 
PASSED platform/tests/test_gate_ready.py::test_one_question_nobody_accepted_holds_stubbed 
PASSED platform/tests/test_gate_ready.py::test_a_stored_failure_rolls_back_before_anything_is_asked_stubbed[fault0] 
PASSED platform/tests/test_gate_ready.py::test_code_that_has_not_been_through_the_suites_holds_stubbed 
PASSED platform/tests/test_gate_ready.py::test_a_stored_failure_rolls_back_before_anything_is_asked_stubbed[fault2] 
============================= 31 passed in 53.78s ==============================
```

## `uv run pytest evals/tests platform/tests -n 4 -q -p no:warnings`

Exit code 0, 337 s

```
bringing up nodes...
bringing up nodes...

........................................................................ [  8%]
........................................................................ [ 16%]
........................................................................ [ 24%]
........................................................................ [ 32%]
........................................................................ [ 40%]
........................................................................ [ 49%]
........................................................................ [ 57%]
........................................................................ [ 65%]
........................................................................ [ 73%]
........................................................................ [ 81%]
........................................................................ [ 89%]
.............................s.......................................... [ 98%]
.................                                                        [100%]
```

## `uv run ruff check .`

Exit code 0, 0 s

```
All checks passed!
```

## `uv run ruff format --check .`

Exit code 0, 0 s

```
221 files already formatted
```

## `uv run mypy evals platform`

Exit code 0, 2 s

```
Success: no issues found in 173 source files
```

## `uv run python scripts/check_boundaries.py`

Exit code 0, 0 s

```
Boundaries hold in 356 files.
```
