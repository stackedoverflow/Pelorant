"""Builds the fictional Halden Rail through the app's own address, as a person would, then asks.

    uv run python scripts/seed_demo.py [--url http://127.0.0.1:58030]

Run it again and it carries on: nothing is uploaded, built or created twice. Sign-in details are
written to .data/demo-accounts.json, which git ignores. It never starts or changes a service.
"""

import argparse
import json
import os
import secrets
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import httpx
import yaml  # type: ignore[import-untyped]

ROOT = Path(__file__).resolve().parents[1]
ACCOUNTS = ROOT / ".data" / "demo-accounts.json"
SOURCE = ROOT / "fixtures" / "halden-rail" / "hr-policy"
BUILT = ROOT / "fixtures" / "build" / "halden-rail" / "hr-policy"
GROUPS = ("all-staff", "managers", "hr-team")
PEOPLE: dict[str, tuple[str, str, tuple[str, ...]]] = {
    "owner": ("Priya Nair", "domain_owner", GROUPS),
    "reviewer": ("Tom Okafor", "reviewer", ("all-staff", "managers")),
    "employee": ("Sam Whitlock", "member", ("all-staff",)),
}
# Who asks, the question, the date it is asked on, and what it is meant to show.
QUESTIONS = [
    (
        "employee",
        "How many days of annual leave do I get in my first year at grade 3?",
        None,
        "a table lookup",
    ),
    (
        "employee",
        "How many days of annual leave do I get in my first year at grade 3?",
        "2025-06-01",
        "last year's rule",
    ),
    (
        "employee",
        "My son died last week. How many days am I allowed off?",
        None,
        "a hard question in plain words",
    ),
    (
        "employee",
        "What salary can we offer an external candidate at grade 5?",
        None,
        "a document only HR may read",
    ),
    ("owner", "What salary can we offer an external candidate at grade 5?", None, "the same, asked by HR"),
]


class Api:
    def __init__(self, url: str) -> None:
        self.http = httpx.Client(base_url=url, timeout=120)

    def call(self, method: str, path: str, token: str = "", **more: Any) -> Any:
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        reply = self.http.request(method, f"/api{path}", headers=headers, **more)
        if reply.status_code >= 400:
            raise SystemExit(f"{method} {path}: {reply.status_code} {reply.text[:300]}")
        return reply.json() if reply.content else None

    def sign_in(self, who: dict[str, str]) -> dict[str, Any]:
        body = {"email": who["email"], "password": who["password"]}
        session: dict[str, Any] = self.call("POST", "/auth/sign-in", json=body)
        return session


def accounts() -> dict[str, dict[str, str]]:
    if ACCOUNTS.exists():
        found: dict[str, dict[str, str]] = json.loads(ACCOUNTS.read_text())
        return found
    names = {"platform": "Demo operator", "admin": "Alex Morgan"} | {k: v[0] for k, v in PEOPLE.items()}
    made = {
        key: {"name": name, "email": f"{key}@halden-rail.example", "password": secrets.token_urlsafe(18)}
        for key, name in names.items()
    }
    descriptor = os.open(ACCOUNTS, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w") as out:
        json.dump(made, out, indent=2)
    subprocess.run(
        [
            sys.executable,
            "-m",
            "assay_platform.core.cli",
            "create-admin",
            "--password-stdin",
            "--email",
            made["platform"]["email"],
            "--name",
            made["platform"]["name"],
        ],
        input=made["platform"]["password"],
        text=True,
        check=True,
    )
    return made


def named(rows: list[dict[str, Any]], key: str, value: str) -> dict[str, Any] | None:
    return next((r for r in rows if r[key] == value), None)


def wait(api: Api, sign_in: dict[str, str], base: str) -> None:
    """Until no job is waiting or running. Signs in again, as a build may outlast a token."""
    said = ""
    while True:
        token = api.sign_in(sign_in)["access_token"]
        for _ in range(60):
            active = api.call("GET", f"{base}/jobs?active=true", token)
            if not active:
                return
            now = next((j for j in active if j["state"] == "running"), active[0])
            line = f"{len(active)} jobs left, {now['kind']} {(now['progress'] or {}).get('stage', '')}"
            if line != said:
                print("  " + line, flush=True)
                said = line
            time.sleep(2)


def ask(api: Api, who: dict[str, str], domain: str, question: str, as_of: str | None) -> dict[str, Any]:
    token = api.sign_in(who)["gateway_token"]
    body = {"domain_id": domain, "question": question} | ({"as_of": as_of} if as_of else {})
    out: dict[str, Any] = {"text": "", "sources": []}
    with api.http.stream("POST", "/v1/ask", headers={"Authorization": f"Bearer {token}"}, json=body) as reply:
        if reply.status_code != 200:
            raise SystemExit(f"ask: {reply.status_code} {reply.read().decode()[:300]}")
        event = ""
        for line in reply.iter_lines():
            if line.startswith("event:"):
                event = line[6:].strip()
            elif line.startswith("data:"):
                data = json.loads(line[5:])
                if event == "accepted":
                    out["trace_id"] = data["trace_id"]
                elif event == "delta":
                    out["text"] += data["text"]
                elif event == "sources":
                    out["sources"] = [f"{p['title']} (version {p['version']})" for p in data["passages"]]
                elif event in ("done", "error"):
                    out[event] = data
    return out


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:58030")
    parser.add_argument("--no-questions", action="store_true")
    options = parser.parse_args()
    api, people = Api(options.url), accounts()

    operator = api.sign_in(people["platform"])["access_token"]
    org = named(api.call("GET", "/organisations", operator), "slug", "halden-rail")
    if org is None:
        admin = people["admin"]
        org = api.call(
            "POST",
            "/organisations",
            operator,
            json={"name": "Halden Rail", "slug": "halden-rail", "admin_name": admin["name"]}
            | {"admin_email": admin["email"], "admin_password": admin["password"]},
        )
    at = f"/organisations/{org['org_id']}"
    token = api.sign_in(people["admin"])["access_token"]

    held = {g["name"]: g["group_id"] for g in api.call("GET", f"{at}/groups", token)}
    for name in GROUPS:
        if name not in held:
            held[name] = api.call("POST", f"{at}/groups", token, json={"name": name})["group_id"]
    domain = named(api.call("GET", f"{at}/domains", token), "slug", "hr-policy") or api.call(
        "POST", f"{at}/domains", token, json={"name": "HR policy", "slug": "hr-policy"}
    )
    base = f"{at}/domains/{domain['domain_id']}"
    members = api.call("GET", f"{at}/members", token)
    for key, (name, role, groups) in PEOPLE.items():
        who = people[key]
        member = named(members, "email", who["email"]) or api.call(
            "POST",
            f"{at}/members",
            token,
            json={"name": name, "email": who["email"], "password": who["password"]},
        )
        user = member["user_id"]
        api.call(
            "PUT",
            f"{at}/roles",
            token,
            json={"user_id": user, "role": role, "domain_id": domain["domain_id"]},
        )
        for group in groups:
            api.call("PUT", f"{at}/groups/{held[group]}/members/{user}", token)

    owner = api.sign_in(people["owner"])["access_token"]
    ledger = yaml.safe_load((SOURCE / "facts.yaml").read_text())
    started, sent = time.monotonic(), 0
    known = {d["external_id"]: d for d in api.call("GET", f"{base}/documents?limit=200", owner)["items"]}
    for document in ledger["documents"]:
        have = known.get(document["doc_id"], {}).get("versions", 0)
        for version in document["versions"][have:]:
            path = BUILT / f"{document['doc_id']}.v{version['version']}.pdf"
            fields: dict[str, Any] = {
                "external_id": document["doc_id"],
                "title": document["title"],
                "version": str(version["version"]),
                "effective_from": version["effective_from"],
                "access_groups": [held[g] for g in document["access"]],
            }
            if version.get("effective_to"):
                fields["effective_to"] = version["effective_to"]
            files = {"file": (path.name, path.read_bytes(), "application/pdf")}
            api.call("POST", f"{base}/documents", owner, data=fields, files=files)
            sent += 1
    print(f"Uploaded {sent} files.")
    wait(api, people["owner"], base)
    owner = api.sign_in(people["owner"])["access_token"]
    rows = api.call("GET", f"{base}/documents?limit=200", owner)["items"]
    bad = [r["title"] for r in rows if r["state"] != "ready"]
    print(f"{len(rows)} documents, {len(bad)} not ready, {sum(r['problems'] for r in rows)} problems.")
    if bad:
        raise SystemExit(f"Not ready: {bad}")

    draft = api.call("GET", f"{base}/releases/draft", owner)
    print(f"To embed: {draft['to_embed']}")
    release = api.call("POST", f"{base}/releases", owner, json={"note": "First release of the HR policies"})
    wait(api, people["owner"], base)
    owner = api.sign_in(people["owner"])["access_token"]
    release = api.call("GET", f"{base}/releases/{release['release_id']}", owner)
    print(
        f"Release {release['number']}: {release['state']}, {release['passages']} passages, {release['warnings']}"
    )
    if release["state"] == "ready":
        api.call(
            "POST", f"{base}/releases/{release['release_id']}/promote", owner, json={"reason": "Demo data"}
        )
        print("Promoted.")
    print(f"Ready after {time.monotonic() - started:.0f} s.")

    for asker, question, as_of, shows in [] if options.no_questions else QUESTIONS:
        found = ask(api, people[asker], domain["domain_id"], question, as_of)
        done = found.get("done") or {}
        print(f"\n{people[asker]['name']}, {as_of or 'today'} ({shows}): {question}")
        print(f"  {done.get('outcome') or found.get('error')}: {found['text'][:300]}")
        for source in found["sources"][:4]:
            print(f"  read: {source}")
        print(f"  trace: {options.url}/d/{domain['slug']}/traces/{found['trace_id']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
