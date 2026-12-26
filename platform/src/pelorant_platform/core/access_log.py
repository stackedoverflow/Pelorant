"""One line for a request: method, route, status and time.

The server's own access log writes the whole address, and with it search words, titles and
version names. This one keeps a path's fixed words and its machine IDs, and nothing a person
typed: every other value is shown as its parameter's name, and the query is left out.
"""

import logging
import re
import time
from collections.abc import MutableMapping
from typing import Any

from starlette.types import ASGIApp, Message, Receive, Send

log = logging.getLogger("pelorant.access")
# A UUID, or a content hash with an optional prefix such as "rel_".
_ID = re.compile(r"[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}|([a-z]+_)?[0-9a-f]{32,64}")


# The request's description, by its ASGI shape: "Scope" means something else in this code.
def shown_path(scope: MutableMapping[str, Any]) -> str:
    # A path no route answers may hold anything at all, so none of it is kept.
    if "endpoint" not in scope:
        return "(no such route)"
    path = str(scope["path"])
    for name, value in scope.get("path_params", {}).items():
        if not _ID.fullmatch(str(value)):
            path = path.replace(f"/{value}", f"/{{{name}}}", 1)
    return path


class AccessLog:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: MutableMapping[str, Any], receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        started, status = time.perf_counter(), 500

        async def noting(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, noting)
        finally:
            ms = (time.perf_counter() - started) * 1000
            log.info("%s %s %d %.0fms", scope["method"], shown_path(scope), status, ms)


def install() -> None:
    """Turns the server's own access log off and this one on."""
    logging.getLogger("uvicorn.access").disabled = True
    log.setLevel(logging.INFO)
    log.propagate = False
    if not log.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
        log.addHandler(handler)
