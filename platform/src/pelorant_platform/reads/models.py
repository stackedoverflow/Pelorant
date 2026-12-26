"""Which models do which job, as the running model layer says."""

import httpx
from sqlalchemy import text

from pelorant_platform.core.context import RequestContext
from pelorant_platform.core.errors import AppError
from pelorant_platform.core.settings import Settings

from . import shapes


class ModelsUnavailable(AppError):
    status = 503
    code = "models_unavailable"
    message = "The model service did not respond. Try again shortly."


async def connections(settings: Settings) -> list[shapes.Connection]:
    """One per job. Keys and addresses never leave the model layer."""
    headers = {"Authorization": f"Bearer {settings.secret('models_token')}"}
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            reply = await client.get(f"{settings.models_url}/v1/connections", headers=headers)
        reply.raise_for_status()
        data = reply.json()
        return [
            shapes.Connection(
                job=job,
                **{k: data["connections"][name][k] for k in ("provider", "model", "hosted", "pinned")},
            )
            for job, name in sorted(data["jobs"].items())
        ]
    except (httpx.HTTPError, KeyError, ValueError) as error:
        raise ModelsUnavailable from error


async def models(ctx: RequestContext, settings: Settings) -> shapes.Models:
    await ctx.require("org.read_spend", aggregate=True)
    local = await ctx.conn.execute(
        text("SELECT local_models_only FROM orgs WHERE org_id = :o"), {"o": ctx.org}
    )
    return shapes.Models(connections=await connections(settings), local_models_only=local.scalar_one())
