"""Versioned demo investment policy and deterministic portfolio findings."""

from collections import defaultdict
from datetime import date

from .analysis import price_window
from .bonds import ASSET_CATEGORIES
from .market import BOND_TYPES, DAYS, MarketView, holding_valuation

POLICY_VERSION = "finvoice-ips-v1"
EFFECTIVE_DATE = "2026-12-03"
PLANNING = "https://www.cfainstitute.org/insights/professional-learning/refresher-readings/2026/basics-of-portfolio-planning-and-construction"
SUITABILITY = "https://www.cfainstitute.org/standards/professionals/code-ethics-standards/standards-of-practice-iii-c"
BUCKETS = ("government_bond", "corporate_bond", "equity", "commodity", "mutual_fund")
RULES = {
    "IPS-01": ("Valuation coverage", "Base weight findings on dated market marks and recorded purchase costs for bonds.", "Basics of Portfolio Planning and Construction", PLANNING),
    "IPS-02": ("Diversification", "Review the largest asset-class weight as a starting point for diversification. A 60% share is a FinVoice demo review threshold.", "Standard III(C) · Developing an Investment Policy", SUITABILITY),
    "IPS-03": ("Investor objectives and constraints", "Collect the investor’s objectives, time horizon, liquidity needs, willingness and capacity for loss before discussing suitability.", "Standard III(C) · Developing an Investment Policy", SUITABILITY),
    "IPS-04": ("Target allocation", "Compare portfolio weights with the investor’s approved target and review bands.", "Basics of Portfolio Planning and Construction", PLANNING),
}


def policy_rule(rule_id):
    rule = RULES.get(rule_id)
    if rule is None:
        return None
    title, text, source, url = rule
    return {"id": rule_id, "title": title, "text": text, "source": source, "url": url}


def valuation_snapshot(holdings, on_date, market=None):
    _, end = price_window(on_date, "session")
    fallback_day = DAYS[end] if end >= 0 else None
    market = market or MarketView()
    values = defaultdict(int)
    excluded = []
    priced = 0
    dates = []
    sources = set()
    bonds_at_cost = False
    for holding in holdings:
        category = holding.get("category") or ASSET_CATEGORIES.get(holding.get("instrument"))
        if category in BOND_TYPES and holding["purchase_date"] <= on_date.isoformat():
            values[category] += holding["cost_paise"]
            priced += 1
            bonds_at_cost = True
            continue
        mark = holding_valuation(holding, category, on_date, market) if category in BUCKETS else None
        if not mark or "value_paise" not in mark:
            excluded.append(holding.get("name") or holding.get("instrument") or "Unidentified holding")
            continue
        values[category] += mark["value_paise"]
        priced += 1
        dates.append(date.fromisoformat(mark["date"]))
        sources.add(mark["source"])
    as_of = max(dates, default=on_date if bonds_at_cost else fallback_day)
    basis = ("Market marks and bond purchase costs" if dates else "Bond purchase costs") if bonds_at_cost else (
        "Market marks and NAVs" if sources - {"simulation"} else "Simulated market values")
    return {
        "as_of": as_of.isoformat() if as_of else None,
        "basis": basis,
        "bonds_at_cost": bonds_at_cost,
        "holdings": len(holdings),
        "priced_holdings": priced,
        "value_paise": sum(values.values()),
        "values": dict(values),
        "excluded": excluded,
        "stale": as_of is None or (on_date - min(dates, default=as_of)).days > 7,
    }


def portfolio_review(snapshot, profile=None, has_goals=False, has_target=False):
    findings = []
    total = snapshot["holdings"]
    priced = snapshot["priced_holdings"]
    if not total:
        status = "empty"
    elif priced < total:
        status = "partial"
    elif snapshot["stale"]:
        status = "stale"
    elif snapshot["value_paise"] <= 0:
        status = "zero"
    else:
        status = "complete"
    findings.append({"rule": policy_rule("IPS-01"), "status": status})
    if status == "complete":
        bucket, value = max(snapshot["values"].items(), key=lambda item: item[1])
        findings.append({"rule": policy_rule("IPS-02"), "status": "review" if value * 100 >= snapshot["value_paise"] * 60 else "observed",
                         "bucket": bucket, "weight_bps": round(10_000 * value / snapshot["value_paise"])})
    missing = [field for field in ("horizon", "liquidity", "experience", "willingness", "capacity")
               if not (profile or {}).get(field)]
    if not has_goals:
        missing.insert(0, "goals")
    findings.append({"rule": policy_rule("IPS-03"), "status": "missing" if missing else "recorded", "missing": missing})
    findings.append({"rule": policy_rule("IPS-04"), "status": "recorded" if has_target else "missing"})
    return {"policy_version": POLICY_VERSION, "effective_date": EFFECTIVE_DATE, "snapshot": snapshot, "findings": findings}


def demo_policy_review():
    holdings = [
        {"instrument": "RELIANCE", "category": "equity", "units": 10, "purchase_date": "2026-11-25", "cost_paise": 1_400_000},
        {"instrument": "INFY", "category": "equity", "units": 3, "purchase_date": "2026-11-25", "cost_paise": 450_000},
    ]
    return portfolio_review(valuation_snapshot(holdings, date(2026, 12, 3)))
