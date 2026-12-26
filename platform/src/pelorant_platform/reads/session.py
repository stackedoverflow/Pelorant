"""The browser's sign-in (contracts/api.d.ts, Session).

The refresh token lives only in a cookie the page can't read. Another site can't use it: the
cookie is SameSite=Strict, the calls that spend it need a header a form can't send, no CORS
rule lets another origin add it, and sign-in takes JSON only.
"""

import ipaddress
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Request, Response

from pelorant_platform.core import auth, schemas
from pelorant_platform.core.app import Svc, _app_error
from pelorant_platform.core.errors import Forbidden, Unauthorised

from . import shapes

COOKIE = "pelorant_refresh"
# The browser's path: the site serves this API under /api.
PATH = "/api/session"

router = APIRouter()


def _loopback(host: str | None) -> bool:
    if host is None:
        return False
    if host == "localhost" or host.endswith(".localhost"):
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _from_our_page(x_pelorant: Annotated[str | None, Header()] = None) -> None:
    if x_pelorant != "1":
        raise Forbidden("This request has to come from Pelorant's own page.")


def _session(request: Request, response: Response, pair: auth.TokenPair) -> shapes.Session:
    response.set_cookie(
        COOKIE,
        pair.refresh_token,
        max_age=int(auth.REFRESH_LIFETIME.total_seconds()),
        path=PATH,
        secure=not _loopback(request.url.hostname),
        httponly=True,
        samesite="strict",
    )
    response.headers["Cache-Control"] = "no-store"
    return shapes.Session(
        access_token=pair.access_token,
        gateway_token=pair.gateway_token,
        expires_at=datetime.now(UTC) + timedelta(seconds=pair.expires_in),
    )


def _forget(request: Request, response: Response) -> None:
    response.delete_cookie(
        COOKIE, path=PATH, secure=not _loopback(request.url.hostname), httponly=True, samesite="strict"
    )


@router.post("/session", response_model=shapes.Session)
async def start_session(
    body: schemas.SignIn, request: Request, response: Response, services: Svc
) -> shapes.Session:
    address = request.client.host if request.client else None
    pair = await auth.sign_in(
        services.db, services.keys, services.limiter, body.email, body.password, address
    )
    return _session(request, response, pair)


@router.post("/session/refresh", response_model=shapes.Session, dependencies=[Depends(_from_our_page)])
async def refresh_session(request: Request, response: Response, services: Svc) -> shapes.Session | Response:
    token = request.cookies.get(COOKIE)
    try:
        if token is None:
            raise Unauthorised
        pair = await auth.refresh(services.db, services.keys, token)
    except Unauthorised as error:
        # A dead cookie is taken away, so the page stops trying it.
        refused = _app_error(error)
        _forget(request, refused)
        return refused
    return _session(request, response, pair)


@router.delete("/session", status_code=204, dependencies=[Depends(_from_our_page)])
async def end_session(request: Request, services: Svc) -> Response:
    if token := request.cookies.get(COOKIE):
        await auth.sign_out(services.db, token)
    response = Response(status_code=204)
    _forget(request, response)
    return response
