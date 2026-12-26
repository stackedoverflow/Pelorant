"""The routes that change things. Reading runs and reports is in `reads`."""

from typing import Annotated, Any

from fastapi import APIRouter, Query

from pelorant_platform.core.app import Auth, _uuid
from pelorant_platform.files.store import ObjectStore

from . import service, testsets

router = APIRouter()
_DOMAIN = "/organisations/{org_id}/domains/{domain_id}"


@router.get(f"{_DOMAIN}/test-sets")
async def read_test_sets(org_id: str, domain_id: str, caller: Auth) -> list[dict[str, Any]]:
    async with caller.context(org_id) as ctx:
        return await testsets.list_sets(ctx, _uuid(domain_id))


@router.post(f"{_DOMAIN}/test-sets")
async def import_test_set(
    org_id: str, domain_id: str, body: testsets.NewTestSet, caller: Auth
) -> dict[str, Any]:
    store = ObjectStore(caller.services.settings)
    async with caller.context(org_id) as ctx:
        return await testsets.import_lines(ctx, store, _uuid(domain_id), body)


_SET = f"{_DOMAIN}/test-sets/{{set_name}}/questions"


@router.get(_SET)
async def read_questions(
    org_id: str,
    domain_id: str,
    set_name: testsets.SetName,
    caller: Auth,
    state: testsets.QuestionState | None = None,
    group: str | None = None,
    cursor: str | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> dict[str, Any]:
    store = ObjectStore(caller.services.settings)
    async with caller.context(org_id) as ctx:
        return await testsets.list_questions(
            ctx, store, _uuid(domain_id), set_name, state, group, cursor, limit
        )


@router.post(f"{_SET}/{{question_id}}/accept")
async def accept_question(
    org_id: str,
    domain_id: str,
    set_name: testsets.SetName,
    question_id: str,
    body: testsets.Accept,
    caller: Auth,
) -> dict[str, Any]:
    store = ObjectStore(caller.services.settings)
    async with caller.context(org_id) as ctx:
        return await testsets.accept(ctx, store, _uuid(domain_id), set_name, question_id, body)


@router.post(f"{_SET}/{{question_id}}/retire")
async def retire_question(
    org_id: str,
    domain_id: str,
    set_name: testsets.SetName,
    question_id: str,
    body: testsets.Retire,
    caller: Auth,
) -> dict[str, Any]:
    store = ObjectStore(caller.services.settings)
    async with caller.context(org_id) as ctx:
        return await testsets.retire(ctx, store, _uuid(domain_id), set_name, question_id, body)


@router.post(f"{_DOMAIN}/runs/estimate")
async def estimate_run(org_id: str, domain_id: str, body: service.NewRun, caller: Auth) -> dict[str, Any]:
    async with caller.context(org_id) as ctx:
        return await service.estimate(ctx, caller.services.settings, _uuid(domain_id), body)


@router.post(f"{_DOMAIN}/runs", status_code=202)
async def start_run(org_id: str, domain_id: str, body: service.NewRun, caller: Auth) -> dict[str, str]:
    settings = caller.services.settings
    store = ObjectStore(settings)
    async with caller.context(org_id) as ctx:
        return await service.start(ctx, store, settings, _uuid(domain_id), body)


@router.post(f"{_DOMAIN}/runs/{{run_id}}/stop", status_code=204)
async def stop_run(org_id: str, domain_id: str, run_id: str, caller: Auth) -> None:
    async with caller.context(org_id) as ctx:
        await service.stop(ctx, _uuid(domain_id), _uuid(run_id))


@router.get(f"{_DOMAIN}/runs/{{run_id}}/continue")
async def estimate_rest(org_id: str, domain_id: str, run_id: str, caller: Auth) -> dict[str, Any]:
    settings = caller.services.settings
    async with caller.context(org_id) as ctx:
        return await service.estimate_rest(
            ctx, ObjectStore(settings), settings, _uuid(domain_id), _uuid(run_id)
        )


@router.post(f"{_DOMAIN}/runs/{{run_id}}/continue", status_code=202)
async def continue_run(org_id: str, domain_id: str, run_id: str, caller: Auth) -> dict[str, str]:
    settings = caller.services.settings
    async with caller.context(org_id) as ctx:
        return await service.continue_run(
            ctx, ObjectStore(settings), settings, _uuid(domain_id), _uuid(run_id)
        )
