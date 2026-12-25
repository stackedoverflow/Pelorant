"""The gate configuration, its hash, and the lock taken when the first result arrives."""

import hashlib
import json
import os
import unicodedata
from datetime import datetime
from pathlib import Path
from typing import Literal, Self

import rfc8785
from pydantic import BaseModel, ConfigDict, Field, model_validator

# The largest whole number canonical JSON can carry exactly.
MAX_SAFE = 2**53 - 1


class Strict(BaseModel):
    """No unknown fields and no silent conversions: 500.0 is not the whole number 500."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class CriticalGroup(Strict):
    group: str = Field(min_length=1)
    margin_bp: int = Field(ge=0, le=10_000)


class GateConfig(Strict):
    schema_version: Literal[1]
    mode: Literal["improve", "no_worse"]
    primary_metric: str = Field(min_length=1)
    margin_bp: int = Field(ge=0, le=10_000)
    critical_groups: list[CriticalGroup]
    max_units: int = Field(ge=1, le=MAX_SAFE)
    min_units: int = Field(ge=0, le=MAX_SAFE)
    look_every: int = Field(ge=1, le=MAX_SAFE)
    seed: int = Field(ge=0, le=MAX_SAFE)
    latency_budget_ms: int = Field(ge=0, le=MAX_SAFE)
    latency_margin_bp: int = Field(ge=0, le=10_000)
    cost_budget_nano_per_answer: int = Field(ge=0, le=MAX_SAFE)
    label_share_bp: int = Field(ge=0, le=10_000)
    hard_checks: list[str]

    @model_validator(mode="after")
    def names_are_unique(self) -> Self:
        for what, names in (
            ("critical group", [g.group for g in self.critical_groups]),
            ("hard check", self.hard_checks),
        ):
            if len(set(names)) != len(names):
                raise ValueError(f"Each {what} may be listed only once.")
        return self


def config_sha256(config: GateConfig) -> str:
    """Lowercase hex SHA-256 of the RFC 8785 form (contracts/canonical-json.md)."""
    text = json.dumps(config.model_dump(mode="json"), ensure_ascii=False)
    # Keys are our own ASCII field names, so normalising the whole text only changes the strings.
    normal = json.loads(unicodedata.normalize("NFC", text))
    return hashlib.sha256(rfc8785.dumps(normal)).hexdigest()


class LockError(Exception):
    """A change to something already locked."""


class FinalDecision(Strict):
    decision: Literal["promote", "roll_back", "inconclusive"]
    look: int
    units: int


class Lock(Strict):
    run_id: str
    config_sha256: str
    config: GateConfig
    locked_at: str
    final: FinalDecision | None = None


def _read(path: Path) -> Lock:
    try:
        return Lock.model_validate_json(path.read_text(encoding="utf-8"))
    except ValueError as error:
        raise LockError(
            f"The lock file {path} can't be read, so the run can't be trusted. Restore it."
        ) from error


def _body(lock: Lock) -> str:
    return json.dumps(lock.model_dump(mode="json"), indent=1) + "\n"


def take_lock(path: Path, run_id: str, config: GateConfig, now: datetime) -> Lock:
    """Lock the configuration, or check that it still matches the lock."""
    digest = config_sha256(config)
    fresh = Lock(run_id=run_id, config_sha256=digest, config=config, locked_at=now.isoformat())
    path.parent.mkdir(parents=True, exist_ok=True)
    staged = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    staged.write_text(_body(fresh), encoding="utf-8")
    try:
        # A hard link fails if the lock exists, so two first results can't both win.
        os.link(staged, path)
    except FileExistsError:
        pass
    finally:
        staged.unlink()
    lock = _read(path)
    if lock.run_id != run_id:
        raise LockError(f"{path} belongs to run {lock.run_id}, not {run_id}.")
    if lock.config_sha256 != digest or config_sha256(lock.config) != digest:
        raise LockError(
            "The gate configuration was locked at the first result and has changed since. "
            f"Locked {lock.config_sha256}, now {digest}. Start a new run to use other settings."
        )
    return lock


def record_final(path: Path, lock: Lock, final: FinalDecision, *, check_failed: bool = False) -> None:
    """A decision is final: later evaluations of the same run must reach the same one.

    Only a failed hard check may overrule it: a leak found late must still take the release down.
    """
    overruled = check_failed and lock.final is not None and lock.final.decision != "roll_back"
    if lock.final is not None and not overruled:
        if lock.final != final:
            raise LockError(
                f"This run was already decided as {lock.final.decision} at {lock.final.units} units. "
                f"It can't become {final.decision} at {final.units}. Start a new run."
            )
        return
    staged = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    staged.write_text(_body(lock.model_copy(update={"final": final})), encoding="utf-8")
    staged.replace(path)
