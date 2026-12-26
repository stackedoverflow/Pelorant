"""`pelorant eval` and `pelorant compare`: start a run on a platform, wait, and print what it found."""

import time
from typing import Annotated, Any

import httpx
import typer

from pelorant_evals.gate.cli import EXIT, EXIT_ERROR

_DONE = ("complete", "incomplete", "failed")
_POLL_SECONDS = 2.0

Url = Annotated[str, typer.Option(envvar="PELORANT_URL", help="The platform's address.")]
Email = Annotated[str, typer.Option(envvar="PELORANT_EMAIL")]
Password = Annotated[
    str,
    typer.Option(
        envvar="PELORANT_PASSWORD", prompt=True, hide_input=True, help="Better set in the environment."
    ),
]
Domain = Annotated[str, typer.Option(help="The domain's short name.")]
TestSet = Annotated[str, typer.Option(help="dev, sealed, regression or adversarial.")]
MaxUnits = Annotated[int | None, typer.Option(help="Stop after this many units at the latest.")]
Yes = Annotated[bool, typer.Option("--yes", help="Start without asking, after showing the estimate.")]


class _Platform:
    def __init__(self, client: httpx.Client, email: str, password: str) -> None:
        self.client = client
        self.tokens = self._send("POST", "/auth/sign-in", {"email": email, "password": password})

    def _send(self, method: str, path: str, body: object = None, token: str | None = None) -> Any:  # noqa: ANN401
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        response = self.client.request(method, path, json=body, headers=headers)
        if response.is_success:
            return response.json() if response.content else None
        try:
            message = response.json()["error"]["message"]
        except ValueError, KeyError, TypeError:
            message = f"The platform answered with status {response.status_code}."
        raise _Refused(response.status_code, message)

    def call(self, method: str, path: str, body: object = None) -> Any:  # noqa: ANN401
        try:
            return self._send(method, path, body, self.tokens["access_token"])
        except _Refused as error:
            if error.status != 401:
                raise
        # An access token lasts minutes and a run can take longer.
        self.tokens = self._send("POST", "/auth/refresh", {"refresh_token": self.tokens["refresh_token"]})
        return self._send(method, path, body, self.tokens["access_token"])


class _Refused(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


def _money(nano: int | None) -> str:
    return "not known" if nano is None else f"${nano / 1e9:.4f}"


def _summary(report: dict[str, Any]) -> str:
    run, decision = report["run"], report["decision"]
    lines = [f"Run {run['run_id']}: {run['state']}. {run['hardware']}"]
    if reason := run.get("incomplete_reason"):
        lines.append(reason)
    if decision is not None:
        lines.append(
            f"Decision: {decision['decision']} at {decision['units']} units (look {decision['look']})."
        )
    for row in report["rows"]:

        def show(value: float | None) -> str:
            return "-" if value is None else f"{value:+.3f}"

        candidate = "-" if row["candidate"] is None else f"{row['candidate']:.3f}"
        live = "-" if row["live"] is None else f"{row['live']:.3f}"
        lines.append(
            f"  {row['label']:22} {row['questions']:5} questions  live {live}  candidate {candidate}  "
            f"change {show(row['change'])} [{show(row['lower'])}, {show(row['upper'])}]  {row['state']}"
        )
    return "\n".join(lines)


def _report(platform: _Platform, path: str) -> dict[str, Any]:
    # A run a person stops reads as ended a moment before its report is written.
    for _ in range(30):
        try:
            return platform.call("GET", path)  # type: ignore[no-any-return]
        except _Refused as error:
            if error.status != 409:
                raise
            time.sleep(_POLL_SECONDS)
    return platform.call("GET", path)  # type: ignore[no-any-return]


def _run(
    url: str,
    email: str,
    password: str,
    domain: str,
    new: dict[str, Any] | None,
    yes: bool,
    run_id: str = "",
) -> None:
    """Start the run `new` describes, or continue `run_id`, and wait for it."""
    try:
        with httpx.Client(base_url=url, timeout=60) as client:
            platform = _Platform(client, email, password)
            me = platform.call("GET", "/me")
            found = next((d for d in me["domains"] if d["slug"] == domain), None)
            if found is None:
                raise _Refused(404, f"You have no domain called {domain}.")
            base = f"/organisations/{me['organisation']['org_id']}/domains/{found['domain_id']}"
            rest = f"{base}/runs/{run_id}/continue"
            estimate = (
                platform.call("GET", rest)
                if new is None
                else platform.call("POST", f"{base}/runs/estimate", new)
            )
            typer.echo(
                f"{estimate['questions']} questions, {estimate['answers']} answers. Highest cost "
                f"{_money(estimate['highest_cost_nano'])}, budget left {_money(estimate['budget_left_nano'])}."
            )
            if not estimate["allowed"]:
                raise _Refused(409, estimate["reason"])
            if not yes:
                typer.confirm("Carry on with the run?" if new is None else "Start the run?", abort=True)
            if new is None:
                platform.call("POST", rest)
            else:
                run_id = platform.call("POST", f"{base}/runs", new)["run_id"]
            typer.echo(f"Running {run_id}. Waiting. Stopping this command does not stop the run.")
            while True:
                state = next(
                    r["state"] for r in platform.call("GET", f"{base}/runs") if r["run_id"] == run_id
                )
                if state in _DONE:
                    break
                time.sleep(_POLL_SECONDS)
            report = _report(platform, f"{base}/runs/{run_id}")
    except (_Refused, httpx.HTTPError) as error:
        typer.echo(f"The run could not be done. {error}", err=True)
        raise typer.Exit(EXIT_ERROR) from error
    typer.echo(_summary(report))
    if report["run"]["state"] != "complete":
        raise typer.Exit(EXIT["hold"])
    raise typer.Exit(EXIT[report["decision"]["decision"]] if report["decision"] else 0)


def evaluate(
    url: Url, email: Email, password: Password, domain: Domain, test_set: TestSet = "dev",
    max_units: MaxUnits = None, yes: Yes = False,
) -> None:  # fmt: skip
    """Measure the live release on a test set. Makes no claim about any other release."""
    new = {"kind": "single", "candidate": None, "test_set": test_set, "max_units": max_units}
    _run(url, email, password, domain, new, yes)


def resume(
    run_id: Annotated[str, typer.Argument(help="The incomplete run's ID.")],
    url: Url, email: Email, password: Password, domain: Domain, yes: Yes = False,
) -> None:  # fmt: skip
    """Carry on an incomplete run: what is saved is kept and not asked again.

    Exit codes: the same as `pelorant compare`."""
    _run(url, email, password, domain, None, yes, run_id)


def compare(
    candidate: Annotated[str, typer.Argument(help="The candidate release's ID.")],
    url: Url, email: Email, password: Password, domain: Domain, test_set: TestSet = "sealed",
    max_units: MaxUnits = None, yes: Yes = False,
) -> None:  # fmt: skip
    """Compare a candidate with the live release on the same questions.

    Exit codes: 0 promote; 1 error; 3 hold, inconclusive or incomplete; 4 roll back."""
    new = {"kind": "comparison", "candidate": candidate, "test_set": test_set, "max_units": max_units}
    _run(url, email, password, domain, new, yes)
