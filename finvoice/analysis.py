"""Deterministic portfolio analysis for the voice conversation."""

from bisect import bisect_right
from datetime import timedelta

from .bonds import ASSET_CATEGORIES
from .market import BOND_TYPES, DAYS, HISTORY_END, INSTRUMENTS, SERIES, holding_valuation


PERIODS = {"session": 1, "week": 7, "month": 30, "quarter": 90}
ANALYSIS_INTENTS = ("portfolio_update", "portfolio_movers", "market_news", "instrument_info")


def price_window(valuation_date, period):
    end_index = bisect_right(DAYS, min(valuation_date, HISTORY_END)) - 1
    if end_index < 0:
        return 0, end_index
    if period == "session":
        return max(0, end_index - 1), end_index
    start = DAYS[end_index] - timedelta(days=PERIODS[period])
    return max(0, bisect_right(DAYS, start) - 1), end_index


def instrument_snapshot(item, valuation_date, period):
    details = {key: value for key, value in item.items() if key != "anchor"}
    if item["category"] in BOND_TYPES:
        return details
    start, end = price_window(valuation_date, period)
    points = SERIES[item["id"]]["history"][start:end + 1]
    details["trend"] = [{"date": point["date"], "value_paise": point["close_paise"]} for point in points]
    return details


def portfolio_snapshot(holdings, valuation_date, period):
    start_index, end_index = price_window(valuation_date, period)
    totals = {
        "holdings": len(holdings),
        "invested_paise": sum(holding["cost_paise"] for holding in holdings),
        "priced_holdings": 0,
        "comparable_holdings": 0,
        "as_of": None,
        "from_date": None,
        "value_paise": None,
        "price_pl_paise": None,
        "change_paise": None,
        "change_bps": None,
        "contributors": [],
        "trend": [],
    }
    if end_index < 0:
        return totals

    end = DAYS[end_index]
    start = DAYS[start_index]
    totals.update(as_of=end.isoformat(), from_date=start.isoformat())
    latest, comparable = [], []
    movers = {}
    for holding in holdings:
        category = holding.get("category") or ASSET_CATEGORIES.get(holding.get("instrument"))
        closing = holding_valuation(holding, category, end)
        if not closing or "value_paise" not in closing:
            continue
        latest.append(closing)
        opening = holding_valuation(holding, category, start)
        if start >= end or not opening or "value_paise" not in opening:
            continue
        comparable.append((holding, category, opening["value_paise"]))
        item_id = closing["instrument_id"]
        movers[item_id] = movers.get(item_id, 0) + closing["value_paise"] - opening["value_paise"]

    totals.update(priced_holdings=len(latest), comparable_holdings=len(comparable))
    if latest:
        totals.update(value_paise=sum(mark["value_paise"] for mark in latest),
                      price_pl_paise=sum(mark["gain_paise"] for mark in latest))
    if comparable:
        opening_value = sum(row[2] for row in comparable)
        change = sum(movers.values())
        step = max(1, (end_index - start_index) // 24)
        points = [*DAYS[start_index:end_index:step], end]
        ordered = sorted(movers, key=lambda key: abs(movers[key]), reverse=True)
        totals.update(
            change_paise=change,
            change_bps=round(10_000 * change / opening_value) if opening_value else None,
            contributors=[{"id": key, "name": INSTRUMENTS[key]["name"], "change_paise": movers[key]}
                          for key in ordered[:5] if movers[key]],
            trend=[{"date": day.isoformat(), "value_paise": sum(
                holding_valuation(holding, category, day)["value_paise"] for holding, category, _ in comparable
            )} for day in points],
        )
    return totals


def public_news_subjects(snapshot):
    subjects = []
    # Each name comes from the public instrument catalogue. Holdings and prices stay private.
    for mover in snapshot["contributors"]:
        subject = instrument_news_subject(INSTRUMENTS[mover["id"]])
        if subject not in subjects:
            subjects.append(subject)
    return subjects[:3]


def instrument_news_subject(item):
    if item["category"] == "government_bond":
        return "Reserve Bank of India monetary policy and Indian government bond yields"
    return item.get("issuer") or item["name"]
