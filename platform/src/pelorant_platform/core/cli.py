"""`pelorant-platform`: migrate, create the first platform admin, write the OpenAPI file."""

import argparse
import asyncio
import getpass
import json
import sys
from pathlib import Path
from uuid import UUID, uuid7

from alembic import command
from alembic.config import Config
from sqlalchemy import URL, text
from sqlalchemy.ext.asyncio import create_async_engine

from pelorant_platform.ingest import work
from pelorant_platform.runs.safety import record_safety

from . import audit
from .app import build_app
from .auth import normalise_email
from .passwords import MIN_LENGTH, hash_password
from .settings import REPO_ROOT, Settings

PLATFORM_DIR = REPO_ROOT / "platform"


def migrate(url: URL) -> None:
    config = Config()
    config.set_main_option("script_location", str(PLATFORM_DIR / "migrations"))
    config.attributes["url"] = url
    command.upgrade(config, "head")


async def create_platform_admin(url: URL, email: str, name: str, password: str) -> UUID:
    """Runs as the owner: the service role can't create a user outside an organisation."""
    if len(password) < MIN_LENGTH:
        raise ValueError(f"Use a password of at least {MIN_LENGTH} characters.")
    user_id, password_hash = uuid7(), await hash_password(password)
    engine = create_async_engine(url, hide_parameters=True)
    try:
        async with engine.begin() as conn:
            added = await conn.execute(
                text(
                    "INSERT INTO users (user_id, email, name, password_hash, platform_admin) "
                    "VALUES (:u, :e, :n, :h, true) ON CONFLICT DO NOTHING"
                ),
                {"u": user_id, "e": normalise_email(email), "n": name, "h": password_hash},
            )
            if added.rowcount != 1:
                raise ValueError("An account with that email already exists.")
            await audit.record(
                conn,
                org_id=None,
                actor_id=None,
                action="platform_admin.create",
                object_kind="user",
                object_id=str(user_id),
                detail={"via": "command_line"},
            )
    finally:
        await engine.dispose()
    return user_id


def openapi_text() -> str:
    return json.dumps(build_app().openapi(), indent=2, sort_keys=True) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="pelorant-platform")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("migrate", help="apply database migrations")
    admin = commands.add_parser("create-admin", help="create a platform admin")
    admin.add_argument("--email", required=True)
    admin.add_argument("--name", required=True)
    admin.add_argument("--password-stdin", action="store_true", help="read the password from standard input")
    openapi = commands.add_parser("openapi", help="write the API description")
    openapi.add_argument("path", type=Path, nargs="?", default=PLATFORM_DIR / "openapi.json")
    safety = commands.add_parser("record-safety", help="store a safety suite's result file")
    safety.add_argument("file", type=Path)
    working = commands.add_parser("work", help="run queued jobs: parse, index, purge and eval runs")
    # The worker that reads uploaded files should not also hold the key that signs people in,
    # which eval runs need. So each can be told to take only its own kinds.
    chosen = working.add_mutually_exclusive_group()
    chosen.add_argument("--only", action="append", choices=work.KINDS, metavar="KIND", help="take this kind")
    chosen.add_argument(
        "--without", action="append", choices=work.KINDS, metavar="KIND", help="leave this kind"
    )
    args = parser.parse_args(argv)
    if args.command == "work":
        return work.main(kinds=args.only or [k for k in work.KINDS if k not in (args.without or [])])
    if args.command == "openapi":
        args.path.write_text(openapi_text(), encoding="utf-8")
        return 0
    url = Settings.from_env().owner_url()
    if args.command == "migrate":
        migrate(url)
        return 0
    if args.command == "record-safety":
        try:
            stored = asyncio.run(record_safety(url, args.file))
        except ValueError as error:
            print(error, file=sys.stderr)
            return 1
        for one in stored:
            said = f"{one.check}: {one.state}, {one.failures} failures in {one.attempts} attempts."
            print(
                said
                + (f" {one.not_tried} tests need a real model and weren't tried." if one.not_tried else "")
            )
        return 0
    password = sys.stdin.readline().rstrip("\n") if args.password_stdin else getpass.getpass("Password: ")
    try:
        user_id = asyncio.run(create_platform_admin(url, args.email, args.name, password))
    except ValueError as error:
        print(error, file=sys.stderr)
        return 1
    print(f"Created platform admin {user_id}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
