"""The admin API. Each handler finishes its transaction before the response is sent."""

import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import asdict, dataclass
from typing import Annotated, Any
from uuid import UUID, uuid7

from fastapi import APIRouter, Depends, FastAPI, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import text
from starlette.exceptions import HTTPException

from pelorant_platform.files.store import ObjectStore, new_wrapped_key

from . import access_log, admin, auth, config, schemas
from .context import RequestContext, request_context
from .db import Database
from .errors import AppError, Conflict, Invalid, NotFound, TooManyAttempts, Unauthorised
from .limits import SignInLimiter
from .passwords import hash_password
from .permissions import Level, Subject, authorize, matrix
from .settings import Settings
from .tokens import Identity, TokenKeys

log = logging.getLogger("pelorant.platform")


@dataclass
class Services:
    db: Database
    keys: TokenKeys
    settings: Settings
    limiter: SignInLimiter


def _services(request: Request) -> Services:
    services: Services = request.app.state.services
    return services


_bearer = HTTPBearer(auto_error=False)


def _identity(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> Identity:
    if credentials is None:
        raise Unauthorised
    return _services(request).keys.verify(credentials.credentials, "platform")


def _uuid(value: str) -> UUID:
    # A malformed ID names nothing, and must look exactly like one that names nothing.
    try:
        return UUID(value)
    except ValueError as error:
        raise NotFound from error


@dataclass
class Caller:
    services: Services
    identity: Identity

    def context(self, org_id: str | None = None) -> AbstractAsyncContextManager[RequestContext]:
        return request_context(self.services.db, self.identity, None if org_id is None else _uuid(org_id))


def _caller(request: Request, identity: Annotated[Identity, Depends(_identity)]) -> Caller:
    return Caller(_services(request), identity)


Auth = Annotated[Caller, Depends(_caller)]
Svc = Annotated[Services, Depends(_services)]


def _error(status: int, code: str, message: str, headers: dict[str, str] | None = None) -> JSONResponse:
    if status == 401:
        headers = {"WWW-Authenticate": "Bearer"}
    return JSONResponse({"error": {"code": code, "message": message}}, status_code=status, headers=headers)


def _app_error(error: AppError) -> JSONResponse:
    wait = {"Retry-After": str(error.retry_after)} if isinstance(error, TooManyAttempts) else None
    return _error(error.status, error.code, error.message, wait)


public = APIRouter()
router = APIRouter()


@public.get("/health")
async def health(services: Svc) -> schemas.Health:
    await services.db.ping()
    return schemas.Health(status="ok")


@public.post("/auth/sign-in")
async def sign_in(body: schemas.SignIn, request: Request, services: Svc) -> schemas.Tokens:
    # The peer's address. uvicorn replaces it with X-Forwarded-For when the peer is a trusted
    # proxy (127.0.0.1 unless configured), so a deployment must set that list to match.
    address = request.client.host if request.client else None
    pair = await auth.sign_in(
        services.db, services.keys, services.limiter, body.email, body.password, address
    )
    return schemas.Tokens(**asdict(pair))


@public.post("/auth/refresh")
async def refresh(body: schemas.Refresh, services: Svc) -> schemas.Tokens:
    pair = await auth.refresh(services.db, services.keys, body.refresh_token)
    return schemas.Tokens(**asdict(pair))


@public.post("/auth/sign-out", status_code=204)
async def sign_out(body: schemas.Refresh, services: Svc) -> None:
    await auth.sign_out(services.db, body.refresh_token)


def _permitted(subject: Subject, domain_id: UUID | None) -> dict[str, Level]:
    levels = {action: authorize(subject, action, domain_id) for action in matrix().actions}
    return {action: level for action, level in levels.items() if level is not Level.NO}


@router.post("/auth/sign-out-everywhere", status_code=204)
async def sign_out_everywhere(caller: Auth) -> None:
    async with caller.context() as ctx:
        await auth.sign_out_everywhere(ctx)


@router.post("/auth/password", status_code=204)
async def change_password(body: schemas.PasswordChange, caller: Auth) -> None:
    async with caller.context() as ctx:
        await auth.change_password(ctx, caller.services.limiter, body.current_password, body.new_password)


@router.get("/platform/config")
async def read_platform_config(caller: Auth) -> list[schemas.ConfigValue]:
    async with caller.context() as ctx:
        await ctx.require("platform.manage_defaults")
        return await _resolved(ctx, None, None)


@router.put("/platform/config/{key}")
async def set_platform_config(
    key: str, body: schemas.ConfigChange, caller: Auth
) -> list[schemas.ConfigValue]:
    async with caller.context() as ctx:
        await ctx.require("platform.manage_defaults")
        await config.set_value(
            ctx.conn, org_id=None, domain_id=None, key=key, value=body.value, actor_id=ctx.user_id
        )
        return await _resolved(ctx, None, None)


@router.delete("/platform/config/{key}")
async def clear_platform_config(key: str, caller: Auth) -> list[schemas.ConfigValue]:
    async with caller.context() as ctx:
        await ctx.require("platform.manage_defaults")
        await config.clear_value(ctx.conn, org_id=None, domain_id=None, key=key, actor_id=ctx.user_id)
        return await _resolved(ctx, None, None)


@router.get("/platform/audit-log")
async def read_platform_audit_log(
    caller: Auth, before: UUID | None = None, limit: Annotated[int, Query(ge=1, le=200)] = 50
) -> list[schemas.AuditEntry]:
    async with caller.context() as ctx:
        rows = await admin.read_platform_audit_log(ctx, before=before, limit=limit)
        return [schemas.AuditEntry(**r) for r in rows]


# Before the route for one organisation, or "health" would be read as its ID.
@router.get("/organisations/health")
async def organisation_health(caller: Auth) -> list[schemas.OrganisationHealth]:
    async with caller.context() as ctx:
        return [schemas.OrganisationHealth(**r) for r in await admin.organisation_health(ctx)]


@router.get("/me")
async def me(caller: Auth) -> schemas.Me:
    async with caller.context() as ctx:
        subject = ctx.subject
        actions = _permitted(subject, None)
        organisation, domains = None, []
        if ctx.org_id is not None:
            rows = await ctx.conn.execute(
                text(f"SELECT {admin.ORG_COLUMNS} FROM orgs WHERE org_id = :o"),  # noqa: S608
                {"o": ctx.org_id},
            )
            organisation = schemas.Organisation(**rows.mappings().one())
            for row in await admin.list_domains(ctx):
                domain_id = row["domain_id"]
                domains.append(
                    schemas.MeDomain(
                        domain_id=domain_id,
                        slug=row["slug"],
                        name=row["name"],
                        roles=sorted(r for r, d in ctx.roles if d == domain_id),
                        actions=_permitted(subject, domain_id),
                    )
                )
        return schemas.Me(
            user=schemas.MeUser(
                user_id=ctx.user_id, name=ctx.name, email=ctx.email, platform_admin=ctx.platform_admin
            ),
            organisation=organisation,
            roles=sorted({r for r, _ in ctx.roles} | ({"platform_admin"} if ctx.platform_admin else set())),
            actions=actions,
            domains=domains,
        )


@router.get("/organisations")
async def list_organisations(caller: Auth) -> list[schemas.Organisation]:
    async with caller.context() as ctx:
        return [schemas.Organisation(**r) for r in await admin.list_organisations(ctx)]


@router.post("/organisations", status_code=201)
async def create_organisation(body: schemas.NewOrganisation, caller: Auth) -> schemas.Created:
    org_id = uuid7()
    password_hash = await hash_password(body.admin_password)
    master = caller.services.settings.key("object_master_key")
    async with caller.context() as ctx:
        await admin.create_organisation(
            ctx,
            slug=body.slug,
            name=body.name,
            wrapped_key=new_wrapped_key(master, org_id),
            org_id=org_id,
            admin_email=body.admin_email,
            admin_name=body.admin_name,
            admin_password_hash=password_hash,
        )
    return schemas.Created(id=org_id)


@router.get("/organisations/{org_id}")
async def get_organisation(org_id: str, caller: Auth) -> schemas.Organisation:
    async with caller.context(org_id) as ctx:
        return schemas.Organisation(**await admin.get_organisation(ctx))


@router.patch("/organisations/{org_id}")
async def update_organisation(
    org_id: str, body: schemas.OrganisationChange, caller: Auth
) -> schemas.Organisation:
    async with caller.context(org_id) as ctx:
        return schemas.Organisation(**await admin.update_organisation(ctx, **body.model_dump()))


@router.get("/organisations/{org_id}/members")
async def list_members(org_id: str, caller: Auth) -> list[schemas.Member]:
    async with caller.context(org_id) as ctx:
        return [schemas.Member(**r) for r in await admin.list_members(ctx)]


@router.post("/organisations/{org_id}/members", status_code=201)
async def add_member(org_id: str, body: schemas.NewMember, caller: Auth) -> schemas.Created:
    password_hash = await hash_password(body.password)
    async with caller.context(org_id) as ctx:
        user_id = await admin.add_member(ctx, email=body.email, name=body.name, password_hash=password_hash)
    return schemas.Created(id=user_id)


@router.patch("/organisations/{org_id}/members/{user_id}", status_code=204)
async def rename_member(org_id: str, user_id: str, body: schemas.MemberChange, caller: Auth) -> None:
    async with caller.context(org_id) as ctx:
        await admin.rename_member(ctx, _uuid(user_id), name=body.name)


@router.delete("/organisations/{org_id}/members/{user_id}", status_code=204)
async def deactivate_member(org_id: str, user_id: str, caller: Auth) -> None:
    async with caller.context(org_id) as ctx:
        await admin.deactivate_member(ctx, _uuid(user_id))


@router.post("/organisations/{org_id}/members/{user_id}/reactivate", status_code=204)
async def reactivate_member(org_id: str, user_id: str, caller: Auth) -> None:
    async with caller.context(org_id) as ctx:
        await admin.reactivate_member(ctx, _uuid(user_id))


@router.get("/organisations/{org_id}/roles")
async def list_roles(org_id: str, caller: Auth) -> list[schemas.Assignment]:
    async with caller.context(org_id) as ctx:
        return [schemas.Assignment(**r) for r in await admin.list_roles(ctx)]


@router.put("/organisations/{org_id}/roles", status_code=204)
async def assign_role(org_id: str, body: schemas.RoleBody, caller: Auth) -> None:
    async with caller.context(org_id) as ctx:
        await admin.assign_role(ctx, user_id=body.user_id, role=body.role, domain_id=body.domain_id)


@router.delete("/organisations/{org_id}/roles", status_code=204)
async def remove_role(org_id: str, body: Annotated[schemas.RoleBody, Query()], caller: Auth) -> None:
    async with caller.context(org_id) as ctx:
        await admin.remove_role(ctx, user_id=body.user_id, role=body.role, domain_id=body.domain_id)


@router.get("/organisations/{org_id}/groups")
async def list_groups(org_id: str, caller: Auth) -> list[schemas.Group]:
    async with caller.context(org_id) as ctx:
        return [schemas.Group(**r) for r in await admin.list_groups(ctx)]


@router.post("/organisations/{org_id}/groups", status_code=201)
async def create_group(org_id: str, body: schemas.NewGroup, caller: Auth) -> schemas.Created:
    async with caller.context(org_id) as ctx:
        group_id = await admin.create_group(ctx, name=body.name)
    return schemas.Created(id=group_id)


@router.delete("/organisations/{org_id}/groups/{group_id}", status_code=204)
async def delete_group(org_id: str, group_id: str, caller: Auth) -> None:
    async with caller.context(org_id) as ctx:
        await admin.delete_group(ctx, _uuid(group_id))


@router.put("/organisations/{org_id}/groups/{group_id}/members/{user_id}", status_code=204)
async def add_group_member(org_id: str, group_id: str, user_id: str, caller: Auth) -> None:
    async with caller.context(org_id) as ctx:
        await admin.add_group_member(ctx, _uuid(group_id), _uuid(user_id))


@router.delete("/organisations/{org_id}/groups/{group_id}/members/{user_id}", status_code=204)
async def remove_group_member(org_id: str, group_id: str, user_id: str, caller: Auth) -> None:
    async with caller.context(org_id) as ctx:
        await admin.remove_group_member(ctx, _uuid(group_id), _uuid(user_id))


@router.get("/organisations/{org_id}/grants")
async def list_grants(org_id: str, caller: Auth) -> list[schemas.Grant]:
    async with caller.context(org_id) as ctx:
        return [schemas.Grant(**r) for r in await admin.list_grants(ctx)]


@router.post("/organisations/{org_id}/grants", status_code=201)
async def create_grant(org_id: str, body: schemas.NewGrant, caller: Auth) -> schemas.Created:
    async with caller.context(org_id) as ctx:
        grant_id = await admin.create_grant(
            ctx, caller.services.db, admin_email=body.admin_email, reason=body.reason, hours=body.hours
        )
    return schemas.Created(id=grant_id)


@router.delete("/organisations/{org_id}/grants/{grant_id}", status_code=204)
async def revoke_grant(org_id: str, grant_id: str, caller: Auth) -> None:
    async with caller.context(org_id) as ctx:
        await admin.revoke_grant(ctx, _uuid(grant_id))


@router.get("/organisations/{org_id}/domains")
async def list_domains(org_id: str, caller: Auth) -> list[schemas.Domain]:
    async with caller.context(org_id) as ctx:
        return [schemas.Domain(**r) for r in await admin.list_domains(ctx)]


@router.post("/organisations/{org_id}/domains", status_code=201)
async def create_domain(org_id: str, body: schemas.NewDomain, caller: Auth) -> schemas.Created:
    async with caller.context(org_id) as ctx:
        domain_id = await admin.create_domain(ctx, slug=body.slug, name=body.name)
    return schemas.Created(id=domain_id)


@router.get("/organisations/{org_id}/domains/{domain_id}")
async def get_domain(org_id: str, domain_id: str, caller: Auth) -> schemas.Domain:
    async with caller.context(org_id) as ctx:
        return schemas.Domain(**await admin.get_domain(ctx, _uuid(domain_id)))


async def _config_target(ctx: RequestContext, domain_id: str | None) -> UUID | None:
    if domain_id is None:
        await ctx.require("org.manage_config")
        return None
    domain = _uuid(domain_id)
    await ctx.require_domain("domain.manage_config", domain)
    return domain


async def _resolved(
    ctx: RequestContext, org_id: UUID | None, domain: UUID | None
) -> list[schemas.ConfigValue]:
    return [schemas.ConfigValue(**asdict(v)) for v in await config.resolve(ctx.conn, org_id, domain)]


def _config_routes(path: str, domain_param: Callable[[Request], str | None]) -> None:
    """The same three routes for an organisation and for a domain."""
    Domain = Annotated[str | None, Depends(domain_param)]
    name = "domain" if "{domain_id}" in path else "organisation"

    async def read(org_id: str, domain_id: Domain, caller: Auth) -> list[schemas.ConfigValue]:
        async with caller.context(org_id) as ctx:
            domain = await _config_target(ctx, domain_id)
            return await _resolved(ctx, ctx.org, domain)

    async def write(
        org_id: str, key: str, body: schemas.ConfigChange, domain_id: Domain, caller: Auth
    ) -> list[schemas.ConfigValue]:
        async with caller.context(org_id) as ctx:
            domain = await _config_target(ctx, domain_id)
            await config.set_value(
                ctx.conn, org_id=ctx.org, domain_id=domain, key=key, value=body.value, actor_id=ctx.user_id
            )
            return await _resolved(ctx, ctx.org, domain)

    async def clear(org_id: str, key: str, domain_id: Domain, caller: Auth) -> list[schemas.ConfigValue]:
        async with caller.context(org_id) as ctx:
            domain = await _config_target(ctx, domain_id)
            await config.clear_value(
                ctx.conn, org_id=ctx.org, domain_id=domain, key=key, actor_id=ctx.user_id
            )
            return await _resolved(ctx, ctx.org, domain)

    router.add_api_route(path, read, methods=["GET"], name=f"read_{name}_config")
    router.add_api_route(f"{path}/{{key}}", write, methods=["PUT"], name=f"set_{name}_config")
    router.add_api_route(f"{path}/{{key}}", clear, methods=["DELETE"], name=f"clear_{name}_config")


def _no_domain() -> None:
    return None


def _domain_from_path(domain_id: str) -> str:
    return domain_id


_config_routes("/organisations/{org_id}/config", _no_domain)  # type: ignore[arg-type]
_config_routes("/organisations/{org_id}/domains/{domain_id}/config", _domain_from_path)  # type: ignore[arg-type]


@router.get("/organisations/{org_id}/audit-log")
async def read_audit_log(
    org_id: str,
    caller: Auth,
    before: UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[schemas.AuditEntry]:
    async with caller.context(org_id) as ctx:
        rows = await admin.read_audit_log(ctx, before=before, limit=limit)
        return [schemas.AuditEntry(**r) for r in rows]


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    services: Services = app.state.services
    await ObjectStore(services.settings).ensure_bucket()
    yield
    await services.db.close()


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    app = build_app()
    access_log.install()
    app.add_middleware(access_log.AccessLog)
    app.state.services = Services(
        Database(settings.app_url()), TokenKeys(settings.key("token_signing")), settings, SignInLimiter()
    )
    return app


def build_app() -> FastAPI:
    """Routes and error handling only: enough to describe the API without any secret."""
    app = FastAPI(title="Pelorant platform", version="0.1.0", lifespan=_lifespan)
    app.router.redirect_slashes = False

    @app.middleware("http")
    async def contain(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        """Catch everything here, so no framework logger prints a message that quotes SQL or a row."""
        try:
            return await call_next(request)
        except Exception as error:
            original: Any = getattr(error, "orig", None)
            state = getattr(original, "sqlstate", None)
            log.error("request failed: %s sqlstate=%s", type(error).__name__, state)
            if state == "42501":  # the database refused what the service allowed: fail closed
                return _error(403, "forbidden", "Your role doesn't allow this.")
            if isinstance(state, str) and state.startswith("23"):  # a constraint, often a race
                return _app_error(Conflict())
            return _error(500, "internal", "Something went wrong on our side. Try again.")

    @app.exception_handler(AppError)
    async def app_error(request: Request, error: AppError) -> JSONResponse:
        return _app_error(error)

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, error: HTTPException) -> JSONResponse:
        # Unknown paths and wrong methods look like anything else that isn't there.
        if error.status_code in (404, 405):
            return _app_error(NotFound())
        return _error(error.status_code, "bad_request", "The request can't be processed.")

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, error: RequestValidationError) -> JSONResponse:
        # Field names only: the input may hold a password or an address.
        fields = sorted({".".join(str(part) for part in e["loc"][1:]) for e in error.errors()})
        problem = Invalid()
        return JSONResponse(
            {"error": {"code": problem.code, "message": problem.message, "fields": fields}}, status_code=422
        )

    # Imported here: these routes use this module's dependencies.
    from pelorant_platform.ingest.routes import router as content
    from pelorant_platform.reads import api as reads
    from pelorant_platform.reads import session
    from pelorant_platform.runs import api as runs

    app.include_router(public)
    app.include_router(router)
    app.include_router(session.router)
    app.include_router(reads.router)
    app.include_router(content)
    app.include_router(runs.router)
    return app
