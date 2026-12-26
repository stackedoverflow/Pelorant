"""Organisations, members, roles, groups, grants, domains and the audit log.

Every function asks `RequestContext.require` first, and every write records an
audit entry in the same transaction. The database refuses the dangerous writes
again (contracts/schema.sql, restrictive policies).
"""

from typing import Any, Literal
from uuid import UUID, uuid7

from sqlalchemy import text
from sqlalchemy.engine import CursorResult

from . import audit
from .auth import lock_user, normalise_email
from .context import RequestContext
from .db import Database
from .errors import Conflict, Forbidden, Invalid, NotFound
from .permissions import Level, authorize

Role = Literal["org_admin", "domain_owner", "reviewer", "member"]
Row = dict[str, Any]


async def _rows(ctx: RequestContext, sql: str, **values: object) -> list[Row]:
    result = await ctx.conn.execute(text(sql), values)
    return [dict(row) for row in result.mappings()]


async def _write(ctx: RequestContext, sql: str, **values: object) -> int:
    result: CursorResult[Any] = await ctx.conn.execute(text(sql), values)
    return result.rowcount


async def _log(ctx: RequestContext, action: str, kind: str, object_id: object, **detail: str | None) -> None:
    await audit.record(
        ctx.conn,
        org_id=ctx.org,
        actor_id=ctx.user_id,
        action=action,
        object_kind=kind,
        object_id=str(object_id),
        detail=dict(detail),
    )


async def _must_exist(ctx: RequestContext, table: str, column: str, value: UUID) -> None:
    # Table and column are literals in this module, never caller input.
    sql = f"SELECT 1 FROM {table} WHERE org_id = :o AND {column} = :v"  # noqa: S608
    if not await _rows(ctx, sql, o=ctx.org, v=value):
        raise NotFound


# Organisations ----------------------------------------------------------------

ORG_COLUMNS = "org_id, slug, name, local_models_only, share_aggregates, created_at"


async def list_organisations(ctx: RequestContext) -> list[Row]:
    await ctx.require("org.read_health")
    if ctx.platform_admin:
        return await _rows(ctx, f"SELECT {ORG_COLUMNS} FROM orgs ORDER BY slug")  # noqa: S608
    return await _rows(ctx, f"SELECT {ORG_COLUMNS} FROM orgs WHERE org_id = :o", o=ctx.org)  # noqa: S608


async def organisation_health(ctx: RequestContext) -> list[Row]:
    """Numbers for every organisation, without a grant: counts and totals, never names of content."""
    if not ctx.platform_admin:
        raise Forbidden
    await ctx.require("org.read_health")
    await ctx.require("org.read_spend", aggregate=True)
    return await _rows(
        ctx,
        "SELECT o.org_id, o.slug, o.name, t.members, t.domains, t.documents, t.bytes, t.questions_30d, "
        "t.failed_30d, t.cost_nano_30d, t.last_question_at FROM pelorant_org_totals() t "
        "JOIN orgs o ON o.org_id = t.org_id ORDER BY o.slug",
    )


async def get_organisation(ctx: RequestContext) -> Row:
    await ctx.require("org.read_health")
    rows = await _rows(ctx, f"SELECT {ORG_COLUMNS} FROM orgs WHERE org_id = :o", o=ctx.org)  # noqa: S608
    if not rows:
        raise NotFound
    return rows[0]


async def create_organisation(
    ctx: RequestContext,
    *,
    slug: str,
    name: str,
    wrapped_key: bytes,
    org_id: UUID,
    admin_email: str,
    admin_name: str,
    admin_password_hash: str,
) -> None:
    await ctx.require("org.create")
    # The function inserts the organisation, its first admin and the audit entry together.
    taken = await _rows(ctx, "SELECT 1 FROM orgs WHERE slug = :s", s=slug)
    email_taken = await _rows(
        ctx, "SELECT 1 FROM pelorant_sign_in_lookup(:e)", e=normalise_email(admin_email)
    )
    if taken or email_taken:
        raise Conflict("That short name or admin email is already in use. Choose another.")
    await ctx.conn.execute(
        text("SELECT pelorant_create_org(:org, :slug, :name, :key, :admin, :email, :admin_name, :hash)"),
        {
            "org": org_id,
            "slug": slug,
            "name": name,
            "key": wrapped_key,
            "admin": uuid7(),
            "email": normalise_email(admin_email),
            "admin_name": admin_name,
            "hash": admin_password_hash,
        },
    )


async def update_organisation(
    ctx: RequestContext, *, name: str | None, local_models_only: bool | None, share_aggregates: bool | None
) -> Row:
    await ctx.require("org.manage_config")
    await _write(
        ctx,
        "UPDATE orgs SET name = coalesce(CAST(:n AS text), name), "
        "local_models_only = coalesce(CAST(:l AS boolean), local_models_only), "
        "share_aggregates = coalesce(CAST(:s AS boolean), share_aggregates) WHERE org_id = :o",
        n=name,
        l=local_models_only,
        s=share_aggregates,
        o=ctx.org,
    )
    changed = [
        field
        for field, value in (
            ("name", name),
            ("local_models_only", local_models_only),
            ("share_aggregates", share_aggregates),
        )
        if value is not None
    ]
    await _log(ctx, "org.update", "org", ctx.org, fields=",".join(changed))
    return (await _rows(ctx, f"SELECT {ORG_COLUMNS} FROM orgs WHERE org_id = :o", o=ctx.org))[0]  # noqa: S608


# Members and roles ------------------------------------------------------------


async def list_members(ctx: RequestContext) -> list[Row]:
    await ctx.require("org.manage_members")
    return await _rows(
        ctx,
        "SELECT user_id, email, name, active, created_at FROM users WHERE org_id = :o ORDER BY email",
        o=ctx.org,
    )


async def add_member(ctx: RequestContext, *, email: str, name: str, password_hash: str) -> UUID:
    await ctx.require("org.manage_members")
    user_id = uuid7()
    # ON CONFLICT, so a clash raises no error: an error's detail would put the address in the server log.
    added = await _write(
        ctx,
        "INSERT INTO users (user_id, org_id, email, name, password_hash) VALUES (:u, :o, :e, :n, :h) "
        "ON CONFLICT DO NOTHING",
        u=user_id,
        o=ctx.org,
        e=normalise_email(email),
        n=name,
        h=password_hash,
    )
    if added != 1:
        raise Conflict("This email can't be used for a new member. Use another address.")
    await _log(ctx, "member.add", "user", user_id)
    return user_id


async def rename_member(ctx: RequestContext, user_id: UUID, *, name: str) -> None:
    await ctx.require("org.manage_members")
    if (
        await _write(
            ctx, "UPDATE users SET name = :n WHERE org_id = :o AND user_id = :u", n=name, o=ctx.org, u=user_id
        )
        != 1
    ):
        raise NotFound
    await _log(ctx, "member.rename", "user", user_id)


async def _lock_admins(ctx: RequestContext) -> None:
    """Serialise changes to who administers an organisation, so two can't remove each other."""
    await _rows(ctx, "SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))", k=f"admins:{ctx.org}")


async def _keep_one_admin(ctx: RequestContext) -> None:
    left = await _rows(
        ctx,
        "SELECT 1 FROM role_assignments r JOIN users u ON u.org_id = r.org_id AND u.user_id = r.user_id "
        "WHERE r.org_id = :o AND r.role = 'org_admin' AND u.active LIMIT 1",
        o=ctx.org,
    )
    if not left:
        # Raising rolls the whole request back, including the change that caused this.
        raise Conflict(
            "An organisation needs at least one admin. Add another admin first.", code="last_admin"
        )


async def deactivate_member(ctx: RequestContext, user_id: UUID) -> None:
    """Turn the account off, end its sessions and remove its roles and groups."""
    await ctx.require("org.manage_members")
    await _lock_admins(ctx)
    await _must_exist(ctx, "users", "user_id", user_id)
    if user_id == ctx.user_id:
        raise Conflict("You can't remove your own account. Ask another admin.", code="self_removal")
    await lock_user(ctx.conn, user_id)
    values: dict[str, object] = {"o": ctx.org, "u": user_id}
    await _rows(ctx, "SELECT pelorant_end_sessions(:u)", u=user_id)
    await _write(ctx, "DELETE FROM group_members WHERE org_id = :o AND user_id = :u", **values)
    await _write(ctx, "DELETE FROM role_assignments WHERE org_id = :o AND user_id = :u", **values)
    if await _write(ctx, "UPDATE users SET active = false WHERE org_id = :o AND user_id = :u", **values) != 1:
        raise Forbidden
    await _keep_one_admin(ctx)
    await _log(ctx, "member.deactivate", "user", user_id)


async def reactivate_member(ctx: RequestContext, user_id: UUID) -> None:
    """Turn the account back on. Roles and groups stay removed, to be given again on purpose."""
    await ctx.require("org.manage_members")
    await _must_exist(ctx, "users", "user_id", user_id)
    await lock_user(ctx.conn, user_id)
    turned_on = await _write(
        ctx,
        "UPDATE users SET active = true WHERE org_id = :o AND user_id = :u AND NOT active",
        o=ctx.org,
        u=user_id,
    )
    if turned_on:
        # No token from before may come back to life, however the account was turned off.
        await _rows(ctx, "SELECT pelorant_end_sessions(:u)", u=user_id)
        await _log(ctx, "member.reactivate", "user", user_id)


async def list_roles(ctx: RequestContext) -> list[Row]:
    await ctx.require("org.manage_members")
    return await _rows(
        ctx,
        "SELECT user_id, role, domain_id FROM role_assignments WHERE org_id = :o ORDER BY user_id, role, domain_id",
        o=ctx.org,
    )


def _check_role(role: Role, domain_id: UUID | None) -> None:
    if (role == "org_admin") != (domain_id is None):
        raise Invalid("Org admin applies to the whole organisation; every other role needs a domain.")


async def assign_role(ctx: RequestContext, *, user_id: UUID, role: Role, domain_id: UUID | None) -> None:
    await ctx.require("org.manage_members")
    _check_role(role, domain_id)
    await _lock_admins(ctx)
    if not await _rows(
        ctx, "SELECT 1 FROM users WHERE org_id = :o AND user_id = :u AND active", o=ctx.org, u=user_id
    ):
        raise NotFound
    if domain_id is not None:
        await _must_exist(ctx, "domains", "domain_id", domain_id)
    added = await _write(
        ctx,
        "INSERT INTO role_assignments (org_id, user_id, role, domain_id) VALUES (:o, :u, :r, :d) "
        "ON CONFLICT DO NOTHING",
        o=ctx.org,
        u=user_id,
        r=role,
        d=domain_id,
    )
    if added:
        await _log(
            ctx, "role.assign", "user", user_id, role=role, domain_id=str(domain_id) if domain_id else None
        )


async def remove_role(ctx: RequestContext, *, user_id: UUID, role: Role, domain_id: UUID | None) -> None:
    await ctx.require("org.manage_members")
    _check_role(role, domain_id)
    await _lock_admins(ctx)
    removed = await _write(
        ctx,
        "DELETE FROM role_assignments WHERE org_id = :o AND user_id = :u AND role = :r "
        "AND domain_id IS NOT DISTINCT FROM CAST(:d AS uuid)",
        o=ctx.org,
        u=user_id,
        r=role,
        d=domain_id,
    )
    if removed != 1:
        raise NotFound
    if role == "org_admin":
        await _keep_one_admin(ctx)
    await _log(
        ctx, "role.remove", "user", user_id, role=role, domain_id=str(domain_id) if domain_id else None
    )


# Groups -----------------------------------------------------------------------


async def list_groups(ctx: RequestContext) -> list[Row]:
    await ctx.require("org.manage_members")
    return await _rows(
        ctx,
        "SELECT g.group_id, g.name, coalesce(array_agg(m.user_id ORDER BY m.user_id) "
        "FILTER (WHERE m.user_id IS NOT NULL), '{}') AS members FROM groups g LEFT JOIN group_members m "
        "ON m.org_id = g.org_id AND m.group_id = g.group_id WHERE g.org_id = :o "
        "GROUP BY g.group_id, g.name ORDER BY g.name",
        o=ctx.org,
    )


async def create_group(ctx: RequestContext, *, name: str) -> UUID:
    await ctx.require("org.manage_members")
    group_id = uuid7()
    if not await _write(
        ctx,
        "INSERT INTO groups (org_id, group_id, name) VALUES (:o, :g, :n) ON CONFLICT DO NOTHING",
        o=ctx.org,
        g=group_id,
        n=name,
    ):
        raise Conflict("A group with that name already exists. Choose another name.")
    await _log(ctx, "group.create", "group", group_id)
    return group_id


async def delete_group(ctx: RequestContext, group_id: UUID) -> None:
    await ctx.require("org.manage_members")
    if (
        await _write(ctx, "DELETE FROM groups WHERE org_id = :o AND group_id = :g", o=ctx.org, g=group_id)
        != 1
    ):
        raise NotFound
    await _log(ctx, "group.delete", "group", group_id)


async def add_group_member(ctx: RequestContext, group_id: UUID, user_id: UUID) -> None:
    await ctx.require("org.manage_members")
    await _must_exist(ctx, "groups", "group_id", group_id)
    if not await _rows(
        ctx, "SELECT 1 FROM users WHERE org_id = :o AND user_id = :u AND active", o=ctx.org, u=user_id
    ):
        raise NotFound
    if await _write(
        ctx,
        "INSERT INTO group_members (org_id, group_id, user_id) VALUES (:o, :g, :u) ON CONFLICT DO NOTHING",
        o=ctx.org,
        g=group_id,
        u=user_id,
    ):
        await _log(ctx, "group.add_member", "group", group_id, user_id=str(user_id))


async def remove_group_member(ctx: RequestContext, group_id: UUID, user_id: UUID) -> None:
    await ctx.require("org.manage_members")
    removed = await _write(
        ctx,
        "DELETE FROM group_members WHERE org_id = :o AND group_id = :g AND user_id = :u",
        o=ctx.org,
        g=group_id,
        u=user_id,
    )
    if removed != 1:
        raise NotFound
    await _log(ctx, "group.remove_member", "group", group_id, user_id=str(user_id))


# Grants -----------------------------------------------------------------------


async def list_grants(ctx: RequestContext) -> list[Row]:
    await ctx.require("org.grant_access")
    return await _rows(
        ctx,
        "SELECT g.grant_id, g.admin_id, h.name AS admin_name, g.granted_by, g.reason, g.created_at, "
        "g.expires_at, g.revoked_at, (g.revoked_at IS NULL AND g.expires_at > clock_timestamp()) AS active "
        "FROM access_grants g LEFT JOIN pelorant_grant_holders() h ON h.admin_id = g.admin_id "
        "WHERE g.org_id = :o ORDER BY g.created_at DESC",
        o=ctx.org,
    )


async def create_grant(
    ctx: RequestContext, db: Database, *, admin_email: str, reason: str, hours: int
) -> UUID:
    await ctx.require("org.grant_access")
    # Org members can't list platform admins; the sign-in lookup says who has no organisation.
    found = await db.sign_in_lookup(normalise_email(admin_email))
    if found is None or found.org_id is not None:
        raise Invalid("That address doesn't belong to a platform admin.", code="not_platform_admin")
    grant_id = uuid7()
    await _write(
        ctx,
        "INSERT INTO access_grants (org_id, grant_id, admin_id, granted_by, reason, expires_at) "
        "VALUES (:o, :g, :a, :by, :r, now() + make_interval(hours => :h))",
        o=ctx.org,
        g=grant_id,
        a=found.user_id,
        by=ctx.user_id,
        r=reason,
        h=hours,
    )
    await _log(ctx, "grant.create", "grant", grant_id, admin_id=str(found.user_id))
    return grant_id


async def revoke_grant(ctx: RequestContext, grant_id: UUID) -> None:
    await ctx.require("org.grant_access")
    await _must_exist(ctx, "access_grants", "grant_id", grant_id)
    if await _write(
        ctx,
        "UPDATE access_grants SET revoked_at = clock_timestamp() "
        "WHERE org_id = :o AND grant_id = :g AND revoked_at IS NULL",
        o=ctx.org,
        g=grant_id,
    ):
        await _log(ctx, "grant.revoke", "grant", grant_id)


# Domains ----------------------------------------------------------------------

_DOMAIN = "domain_id, slug, name, created_at"


async def list_domains(ctx: RequestContext) -> list[Row]:
    """The domains the caller may see. Anyone in the organisation may ask; the list is filtered."""
    if ctx.platform_admin:
        # Without a grant they get numbers only, from `organisation_health`.
        await ctx.require("domain.read")
    rows = await _rows(ctx, f"SELECT {_DOMAIN} FROM domains WHERE org_id = :o ORDER BY slug", o=ctx.org)  # noqa: S608
    return [r for r in rows if authorize(ctx.subject, "domain.read", r["domain_id"]) is not Level.NO]


async def get_domain(ctx: RequestContext, domain_id: UUID) -> Row:
    await ctx.require_domain("domain.read", domain_id)
    sql = f"SELECT {_DOMAIN} FROM domains WHERE org_id = :o AND domain_id = :d"  # noqa: S608
    return (await _rows(ctx, sql, o=ctx.org, d=domain_id))[0]


async def create_domain(ctx: RequestContext, *, slug: str, name: str) -> UUID:
    await ctx.require("domain.create")
    domain_id = uuid7()
    if not await _write(
        ctx,
        "INSERT INTO domains (org_id, domain_id, slug, name) VALUES (:o, :d, :s, :n) ON CONFLICT DO NOTHING",
        o=ctx.org,
        d=domain_id,
        s=slug,
        n=name,
    ):
        raise Conflict("A domain with that short name already exists. Choose another.")
    await _log(ctx, "domain.create", "domain", domain_id)
    return domain_id


# Audit log --------------------------------------------------------------------


async def read_audit_log(ctx: RequestContext, *, before: UUID | None, limit: int) -> list[Row]:
    """Newest first. `before` is the last entry already seen: several can share one timestamp."""
    await ctx.require("org.read_audit_log")
    return await _audit_page(ctx, ctx.org, before, limit)


async def read_platform_audit_log(ctx: RequestContext, *, before: UUID | None, limit: int) -> list[Row]:
    """Entries that belong to no organisation."""
    await ctx.require("platform.read_audit_log")
    return await _audit_page(ctx, None, before, limit)


async def _audit_page(ctx: RequestContext, org_id: UUID | None, before: UUID | None, limit: int) -> list[Row]:
    return await _rows(
        ctx,
        "SELECT entry_id, at, actor_id, action, object_kind, object_id, detail, grant_id FROM audit_log "
        "WHERE org_id IS NOT DISTINCT FROM CAST(:o AS uuid) AND (CAST(:before AS uuid) IS NULL "
        "OR (at, entry_id) < (SELECT at, entry_id FROM audit_log WHERE entry_id = :before)) "
        "ORDER BY at DESC, entry_id DESC LIMIT :limit",
        o=org_id,
        before=before,
        limit=limit,
    )
