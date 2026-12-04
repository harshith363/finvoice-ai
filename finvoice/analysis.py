"""Deterministic portfolio analysis for the voice conversation."""

import re
from bisect import bisect_right
from datetime import date, timedelta

from .bonds import ASSET_CATEGORIES
from .market import BOND_TYPES, DAYS, HISTORY_END, INSTRUMENTS, MarketView, holding_valuation, market_id


PERIODS = {"session": 1, "week": 7, "month": 30, "quarter": 90}
ANALYSIS_INTENTS = ("portfolio_update", "portfolio_movers", "market_news", "market_briefing", "instrument_info")


def requests_market_briefing(transcript):
    text = " ".join(re.findall(r"[\w']+", transcript.casefold().replace("’", "'")))
    if re.search(r"\b(?:headlines|fund|etf|bought|buy|sell|record)\b", text):
        return False
    return bool(re.search(
        r"\b(?:market(?:s)? (?:status|briefing|overview|outlook|today)|(?:stock )?markets? (?:doing|do|performing)|"
        r"how (?:is|are|did) (?:the )?(?:stock )?markets?|nifty\s?50(?: index)? (?:today|status|chart|close))\b", text,
    ) or re.fullmatch(r"nifty(?:\s?50)?(?: (?:today|status|chart|close))?(?: (?:in )?\d+ words?(?: .*)?)?", text))


def price_window(valuation_date, period, days=None):
    days = days if days is not None else [day for day in DAYS if day <= HISTORY_END]
    end_index = bisect_right(days, valuation_date) - 1
    if end_index < 0:
        return 0, end_index
    if period == "session":
        return max(0, end_index - 1), end_index
    start = days[end_index] - timedelta(days=PERIODS[period])
    return max(0, bisect_right(days, start) - 1), end_index


def instrument_snapshot(item, valuation_date, period, market=None):
    details = {key: value for key, value in item.items() if key != "anchor"}
    if item["category"] in BOND_TYPES:
        return details
    history = (market or MarketView()).history(item["id"])
    days = [date.fromisoformat(point["date"]) for point in history]
    start, end = price_window(valuation_date, period, days)
    points = history[start:end + 1]
    details["trend"] = [{"date": point["date"], "value_paise": point["close_paise"],
                         "source": point.get("source", "simulation")} for point in points]
    return details


def portfolio_snapshot(holdings, valuation_date, period, market=None):
    market = market or MarketView()
    days = sorted({day for day in DAYS if day <= HISTORY_END} |
                  {date.fromisoformat(day) for marks in market.observations.values() for day in marks})
    start_index, end_index = price_window(valuation_date, period, days)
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

    end = days[end_index]
    start = days[start_index]
    totals.update(as_of=end.isoformat(), from_date=start.isoformat())
    latest, comparable = [], []
    movers = {}
    for holding in holdings:
        category = holding.get("category") or ASSET_CATEGORIES.get(holding.get("instrument"))
        closing = holding_valuation(holding, category, end, market)
        if not closing or "value_paise" not in closing:
            continue
        latest.append(closing)
        opening = holding_valuation(holding, category, start, market)
        # A discontinuity between synthetic and published prices is not an investment return.
        if start >= end or not opening or "value_paise" not in opening or opening["source"] != closing["source"]:
            continue
        comparable.append((holding, category, opening["value_paise"]))
        item_id = closing["instrument_id"]
        movers[item_id] = movers.get(item_id, 0) + closing["value_paise"] - opening["value_paise"]

    totals.update(priced_holdings=len(latest), comparable_holdings=len(comparable))
    if latest:
        totals.update(value_paise=sum(mark["value_paise"] for mark in latest),
                      price_pl_paise=sum(mark["gain_paise"] for mark in latest),
                      sources=sorted({mark["source"] for mark in latest}))
    if comparable:
        opening_value = sum(row[2] for row in comparable)
        change = sum(movers.values())
        step = max(1, (end_index - start_index) // 24)
        points = [*days[start_index:end_index:step], end]
        ordered = sorted(movers, key=lambda key: abs(movers[key]), reverse=True)
        totals.update(
            change_paise=change,
            change_bps=round(10_000 * change / opening_value) if opening_value else None,
            contributors=[{"id": key, "name": INSTRUMENTS[key]["name"], "change_paise": movers[key]}
                          for key in ordered[:5] if movers[key]],
            trend=[{"date": day.isoformat(), "value_paise": sum(
                holding_valuation(holding, category, day, market)["value_paise"] for holding, category, _ in comparable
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


def holdings_news_subjects(holdings):
    subjects = []
    for holding in sorted(holdings, key=lambda item: item["cost_paise"], reverse=True):
        category = holding.get("category") or ASSET_CATEGORIES.get(holding.get("instrument"))
        symbol = market_id(holding, category)
        if not symbol:
            continue
        topic = instrument_news_subject(INSTRUMENTS[symbol])
        if topic not in subjects:
            subjects.append(topic)
        if len(subjects) == 3:
            break
    return subjects


def instrument_news_subject(item):
    if item["category"] == "government_bond":
        return "Reserve Bank of India monetary policy and Indian government bond yields"
    return item.get("issuer") or item["name"]
