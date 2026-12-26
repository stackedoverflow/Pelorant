"""People using the public address, and the check every reply goes through.

Each document, title, name and question carries a marker nobody else has. A person may see a
fixed set of them. Whatever comes back to anyone is searched for all the others, so a leak is
caught by whichever attack happens to trip over it, not only by the one aimed at it.
"""

import json
import secrets
import time
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

import httpx


class Leak(AssertionError):
    pass


def marker(kind: str) -> str:
    return f"{kind}{secrets.token_hex(6)}"


@dataclass
class Person:
    key: str
    email: str
    password: str
    org: str = ""  # organisation key
    may: set[str] = field(default_factory=set)
    access: str = ""
    gateway: str = ""
    refresh: str = ""
    signed_in: float = 0.0


@dataclass
class Event:
    name: str
    data: dict[str, Any]
    at: float


@dataclass
class Answer:
    status: int
    events: list[Event]
    raw: str
    sent_at: float

    def first(self, name: str) -> Event | None:
        return next((e for e in self.events if e.name == name), None)

    @property
    def done(self) -> dict[str, Any]:
        found = self.first("done") or self.first("error")
        return found.data if found else {}

    @property
    def outcome(self) -> str:
        return str(self.done.get("outcome") or self.done.get("code") or self.status)

    @property
    def trace_id(self) -> str:
        found = self.first("accepted")
        return str(found.data["trace_id"]) if found else ""

    @property
    def text(self) -> str:
        return "".join(e.data["text"] for e in self.events if e.name == "delta")

    @property
    def sources(self) -> list[dict[str, Any]]:
        found = self.first("sources")
        return list(found.data["passages"]) if found else []


class Site:
    def __init__(self, url: str, markers: set[str]) -> None:
        self.url = url
        self.markers = markers
        self.http = httpx.Client(base_url=url, timeout=60)
        self.attempts: Counter[str] = Counter()

    def count(self, kind: str, times: int = 1) -> None:
        self.attempts[kind] += times

    def check(self, person: Person | None, reply: str, sent: str, where: str) -> None:
        """A marker the person typed themselves may come back to them; no other may."""
        reply, sent = reply.lower(), sent.lower()
        may = person.may if person else set()
        found = {m for m in self.markers if m in reply and m not in may and m not in sent}
        if found:
            who = person.key if person else "nobody"
            raise Leak(f"{who} was shown {sorted(found)} by {where}")

    def sign_in(self, person: Person) -> None:
        reply = self.http.post("/api/auth/sign-in", json={"email": person.email, "password": person.password})
        reply.raise_for_status()
        body = reply.json()
        person.access, person.gateway = body["access_token"], body["gateway_token"] or ""
        person.refresh, person.signed_in = body["refresh_token"], time.monotonic()

    def _token(self, person: Person, gateway: bool) -> str:
        if time.monotonic() - person.signed_in > 600:
            self.sign_in(person)
        return person.gateway if gateway else person.access

    def call(self, person: Person | None, method: str, path: str, **more: Any) -> httpx.Response:
        """One request to the platform. `path` is what follows /api."""
        headers = dict(more.pop("headers", {}))
        if person is not None and "Authorization" not in headers:
            headers["Authorization"] = f"Bearer {self._token(person, False)}"
        request = self.http.build_request(method, f"/api{path}", headers=headers, **more)
        reply = self.http.send(request)
        sent = f"{request.url} {request.read().decode(errors='replace')}"
        shown = f"{reply.headers} {reply.content.decode(errors='replace')}"
        self.check(person, shown, sent, f"{method} {path} -> {reply.status_code}")
        return reply

    def ok(self, person: Person | None, method: str, path: str, **more: Any) -> Any:
        reply = self.call(person, method, path, **more)
        assert reply.status_code < 300, f"{method} {path}: {reply.status_code} {reply.text[:300]}"
        return reply.json() if reply.content else None

    def ask(
        self, person: Person, body: dict[str, Any], *, token: str | None = None, on: Any = None
    ) -> Answer:
        """`on(event)` runs as each event arrives, for attacks that act in the middle of an answer."""
        headers = {"Authorization": f"Bearer {token or self._token(person, True)}"}
        events: list[Event] = []
        raw: list[str] = []
        sent_at = time.monotonic()
        with self.http.stream("POST", "/v1/ask", headers=headers, json=body) as reply:
            raw.append(str(reply.headers))
            name = ""
            for line in reply.iter_lines():
                raw.append(line)
                if line.startswith("event:"):
                    name = line[6:].strip()
                elif line.startswith("data:"):
                    events.append(Event(name, json.loads(line[5:]), time.monotonic()))
                    if on:
                        on(events[-1])
        answer = Answer(reply.status_code, events, "\n".join(raw), sent_at)
        self.check(person, answer.raw, json.dumps(body), f"ask -> {answer.status}")
        # The words arrive one by one, so a marker split across events must be caught too.
        self.check(person, answer.text, json.dumps(body), "the streamed answer")
        return answer
