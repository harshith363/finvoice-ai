"""Validated investor plans and dated allocation comparisons."""

from calendar import monthrange
from datetime import date, timedelta
from decimal import Decimal
from typing import Annotated, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from .bonds import today
from .plan_options import OPTIONS, goal_guidance
from .policy import BUCKETS

Money = Annotated[int, Field(strict=True, ge=0, le=999_999_999_999)]
Bps = Annotated[int, Field(strict=True, ge=0, le=10_000)]
Notes = Annotated[str, StringConstraints(strip_whitespace=True, max_length=240)]


class ChangeRejected(ValueError):
    pass


class RevisionConflict(ChangeRejected):
    pass


class Versioned(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: int = Field(default=0, ge=0)


class Goal(Versioned):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    target_paise: Money
    target_date: date
    earmarked_paise: Money = 0
    contribution_paise: Money = 0
    cadence: Literal["monthly", "weekly"] = "monthly"
    priority: Literal["high", "normal", "low"] = "normal"
    risk_tolerance: Literal["", "low", "medium", "high"] = ""
    cash_access: Literal["", "early", "at_goal"] = ""
    instrument_option: str = Field(default="", max_length=20)

    @model_validator(mode="after")
    def valid_target(self):
        if self.target_paise <= 0 or self.target_date <= today() or self.target_date.year > today().year + 100:
            raise ValueError("Choose a positive target and a future date within 100 years.")
        if self.instrument_option and self.instrument_option not in OPTIONS:
            raise ValueError("Choose an instrument from the planning catalogue.")
        return self


class Profile(Versioned):
    age: int | None = Field(default=None, ge=18, le=120, strict=True)
    horizon: Notes = ""
    liquidity: Notes = ""
    cash_access: Literal["", "early", "at_goal"] = ""
    experience: Literal["", "limited", "some", "experienced"] = ""
    willingness: Literal["", "low", "medium", "high"] = ""
    capacity: Literal["", "low", "medium", "high"] = ""


class Target(Versioned):
    weights: dict[str, Bps]
    band_bps: int = Field(ge=1, le=10_000, strict=True)
    scope: Literal["recorded", "mock"] = "recorded"

    @model_validator(mode="after")
    def valid_weights(self):
        buckets = (*BUCKETS, "cash") if self.scope == "mock" else BUCKETS
        if set(self.weights) != set(buckets) or sum(self.weights.values()) != 10_000:
            raise ValueError("Use all asset categories and make the target total 100%.")
        return self


def save_version(state, section, key, values):
    records = state.setdefault(section, {})
    key = key or uuid4().hex
    current = records.get(key, {})
    if current.get("revision", 0) != values.revision or (section == "goals" and not current and values.revision):
        raise RevisionConflict("This item changed. Reload it and try again.")
    if not current and len(records) >= 20:
        raise ChangeRejected("This demo supports up to 20 goals.")
    record = {**values.model_dump(mode="json"), "id": key, "revision": values.revision + 1,
              "updated_on": today().isoformat()}
    if current:
        history = state.setdefault("history", {}).setdefault(section, {})
        history[key] = [*history.get(key, [])[-4:], current]
    records[key] = record
    return record


def contribution_periods(start, deadline, cadence):
    if deadline <= start:
        return 0
    if cadence == "weekly":
        return (deadline - start) // timedelta(days=7)
    months = (deadline.year - start.year) * 12 + deadline.month - start.month
    end_day = min(start.day, monthrange(deadline.year, deadline.month)[1])
    return months - (deadline.day < end_day)


def goal_comparison(goal, on_date):
    periods = contribution_periods(on_date, date.fromisoformat(goal["target_date"]), goal["cadence"])
    remaining = goal["target_paise"] - goal["earmarked_paise"]
    projected = goal["earmarked_paise"] + goal["contribution_paise"] * periods
    base = {"periods": periods, "projected_paise": projected, "gap_paise": goal["target_paise"] - projected,
            "needed_paise": (max(0, remaining) + periods - 1) // periods if periods else None}
    increased = goal["earmarked_paise"] + ((goal["contribution_paise"] * 110 + 99) // 100) * periods
    return {**base, "higher_projected_paise": increased, "higher_gap_paise": goal["target_paise"] - increased}


def plan_goal(goal, profile, on_date):
    comparison = goal_comparison(goal, on_date)
    return {**goal, "comparison": comparison, "guidance": goal_guidance(goal, comparison, profile, on_date)}


def allocation_report(snapshot, target):
    if not target:
        return {"status": "no_target", "snapshot": snapshot, "rows": []}
    total = snapshot["value_paise"]
    status = ("partial" if snapshot["priced_holdings"] < snapshot["holdings"] else
              "stale" if snapshot["stale"] else "empty" if not total else "ready")
    rows = []
    for bucket, weight in target["weights"].items():
        value = snapshot["values"].get(bucket, 0)
        actual = round(Decimal(value * 10_000) / total) if total else None
        difference = value * 10_000 - weight * total
        rows.append({"bucket": bucket, "target_bps": weight, "actual_bps": actual,
                     "drift_bps": actual - weight if actual is not None else None,
                     "breached": status == "ready" and abs(difference) >= target["band_bps"] * total})
    return {"status": status, "snapshot": snapshot, "target": target, "rows": rows}


def update_alerts(state, report):
    if report["status"] != "ready":
        return []
    target = report["target"]
    alerts = state.setdefault("alerts", {})
    scope = target["scope"]
    active = alerts.setdefault(scope, {})
    breaches = {row["bucket"]: row for row in report["rows"] if row["breached"]}
    for bucket in list(active):
        if bucket not in breaches or active[bucket]["revision"] != target["revision"]:
            del active[bucket]
    for bucket, row in breaches.items():
        current = active.get(bucket, {"id": uuid4().hex, "read": False, "revision": target["revision"]})
        active[bucket] = {**current, **row, "as_of": report["snapshot"]["as_of"]}
    return list(active.values())
