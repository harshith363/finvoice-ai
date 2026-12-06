"""Frozen reference instruments and reproducible simulated market data."""

import json
import math
import re
from bisect import bisect_right
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from random import Random


HISTORY_START = date(2025, 12, 3)
HISTORY_END = date(2026, 12, 2)
SCENARIO_END = date(2027, 3, 2)
PROVENANCE = {
    "seed": "finvoice-market-v1",
    "currency": "INR",
    "calendar": "Shared demo weekdays excluding selected Indian market holidays",
    "history_start": HISTORY_START.isoformat(),
    "history_end": HISTORY_END.isoformat(),
    "scenario_end": SCENARIO_END.isoformat(),
    "history_source": "synthetic_history",
    "scenarios": ["baseline", "risk_on", "risk_off"],
    "references": {
        "nifty50": "https://www.niftyindices.com/indices/equity/broad-based-indices/nifty--50",
        "rbi_far": "https://www.rbi.org.in/SCRIPTS/BS_ViewMasDirections.aspx?id=12765",
        "nse_bonds": "https://www.nseindia.com/all-reports-debt",
        "mcx": "https://www.mcxindia.com/site-map",
        "amfi": "https://www.amfiindia.com/net-asset-value/nav-download",
        "ncdex": "https://www.ncdex.com/nkrishi_component",
        "nse_etfs": "https://www.nseindia.com/static/products-services/about-etfs",
    },
}
HOLIDAYS = frozenset("""
2025-12-25 2026-01-26 2026-03-03 2026-03-26 2026-03-31 2026-04-03 2026-04-14
2026-05-01 2026-05-28 2026-06-26 2026-09-14 2026-10-02 2026-10-20 2026-11-10
2026-11-24 2026-12-25 2027-01-26
""".split())
BOND_TYPES = {"government_bond", "corporate_bond"}
BENCHMARK_UNITS = {
    "g": ("mass", Decimal("0.001")),
    "kg": ("mass", Decimal(1)),
    "lb": ("mass", Decimal("0.45359237")),
    "troy oz": ("mass", Decimal("0.0311034768")),
    "tonne": ("mass", Decimal(1000)),
    "barrel": ("barrel", Decimal(1)),
    "MMBtu": ("MMBtu", Decimal(1)),
}
INSTRUMENTS = {
    item["id"]: item
    for item in json.loads(Path(__file__).with_name("market_instruments.json").read_text(encoding="utf-8"))
}
for symbol, isin, name, anchor in (
    ("GOLDBEES", "INF204KB17I5", "Nippon India ETF Gold BeES", 100),
    ("SILVERBEES", "INF204KC1402", "Nippon India Silver ETF", 120),
):
    INSTRUMENTS[symbol] = {
        "id": symbol, "symbol": symbol, "name": name, "isin": isin, "category": "commodity",
        "commodity_type": "etf", "venue": "NSE", "sector": "Bullion", "quote_unit": "per fund unit",
        "reference": "nse_etfs", "anchor": anchor,
    }
for code, isin, name, sector, anchor in (
    ("154301", "INF2KCX01020", "Choice Nifty 50 Index Fund", "Index funds", 10),
    ("119091", "INF179KB1HP9", "HDFC Liquid Fund", "Liquid funds", 5350),
    ("118987", "INF179K01XD8", "HDFC Corporate Bond Fund", "Bond funds", 33),
):
    symbol = f"AMFI-{code}"
    INSTRUMENTS[symbol] = {
        "id": symbol, "name": f"{name} · Direct Growth", "isin": isin, "scheme_code": code,
        "category": "mutual_fund", "sector": sector, "quote_unit": "per fund unit",
        "reference": "amfi", "anchor": anchor,
    }


def quantity_units(item):
    if item.get("commodity_type") == "etf":
        return []
    dimension = BENCHMARK_UNITS[item["quantity_unit"]][0]
    return [unit for unit, (kind, _) in BENCHMARK_UNITS.items() if kind == dimension]


PUBLIC_INSTRUMENTS = [
    {key: value for key, value in item.items() if key != "anchor"}
    | ({"quantity_units": quantity_units(item)} if item["category"] == "commodity" else {})
    for item in INSTRUMENTS.values()
]


def demo_sessions():
    day = HISTORY_START
    while day <= SCENARIO_END:
        if day.weekday() < 5 and day.isoformat() not in HOLIDAYS:
            yield day
        day += timedelta(days=1)


DAYS = tuple(demo_sessions())
HISTORY_COUNT = bisect_right(DAYS, HISTORY_END)
SECTORS = tuple(sorted({item["sector"] for item in INSTRUMENTS.values() if "sector" in item}))


def market_factors():
    rng = Random(PROVENANCE["seed"])
    rate_level = 0.0
    credit_level = 0.0
    for day in DAYS:
        market_move = rng.gauss(0, 0.008)
        rate_level = 0.985 * rate_level + rng.gauss(0, 0.00038)
        credit_level = 0.98 * credit_level - 0.016 * market_move + rng.gauss(0, 0.00025)
        yield market_move, rate_level, credit_level, {sector: rng.gauss(0, 0.005) for sector in SECTORS}


FACTORS = tuple(market_factors())


def traded_asset_mark(item, close, market_move, sector_move, rng, day, stance):
    commodity = item["category"] == "commodity"
    sector = item["sector"]
    volatility = {"Bullion": 0.008, "Base metals": 0.012, "Energy": 0.021, "Agriculture": 0.014}
    noise = rng.gauss(0, volatility.get(sector, 0.010))
    beta = (0.18 if sector == "Bullion" else 0.45) if commodity else 0.95
    sensitivity = {"Bullion": -0.30, "Base metals": 0.8, "Energy": 0.7, "Agriculture": 0.25}.get(sector, 1)
    seasonality = 0.001 * math.cos(day.timetuple().tm_yday / 365.25 * 2 * math.pi) if sector == "Agriculture" else 0
    move = 0.0002 + beta * market_move + sector_move + noise + seasonality + stance * sensitivity * 0.0018
    if sector in {"Liquid funds", "Bond funds"}:
        move = 0.00023 + move * (0.015 if sector == "Liquid funds" else 0.08)
    opening = close * math.exp(rng.gauss(0, 0.003))
    closing = close * math.exp(move)
    high = max(opening, closing) * (1 + abs(rng.gauss(0, 0.004)))
    low = min(opening, closing) / (1 + abs(rng.gauss(0, 0.004)))
    return closing, {
        "open_paise": round(opening * 100), "high_paise": round(high * 100),
        "low_paise": round(low * 100), "close_paise": round(closing * 100),
    }


def price_path(item, start, end, scenario, last_close=None, stance=0):
    # Common random numbers isolate scenario assumptions from incidental chart noise.
    phase = "scenario" if scenario else "history"
    rng = Random(f"{PROVENANCE['seed']}:{item['id']}:{phase}")
    close = last_close if last_close is not None else item.get("anchor")
    points = []
    for index in range(start, end):
        day = DAYS[index]
        market_move, _, _, sectors = FACTORS[index]
        close, mark = traded_asset_mark(item, close, market_move, sectors[item["sector"]], rng, day, stance)
        points.append({"date": day.isoformat(), **mark})
    return points


def build_series(item):
    history = price_path(item, 0, HISTORY_COUNT, False)
    if item["category"] == "mutual_fund":
        for mark in history:
            mark["nav"] = format(Decimal(mark["close_paise"]) / 100, ".2f")
    last_close = history[-1]["close_paise"] / 100
    return {
        "history": history,
        "scenarios": {
            name: price_path(item, HISTORY_COUNT, len(DAYS), True, last_close, stance)
            for name, stance in (("baseline", 0), ("risk_on", 1), ("risk_off", -1))
        },
    }


SERIES = {item_id: build_series(item) for item_id, item in INSTRUMENTS.items() if item["category"] not in BOND_TYPES}


def name_key(value):
    return re.sub(r"[^a-z0-9]+", "", re.sub(r"\b(?:limited|ltd)\b", "", value.casefold()))


def instrument_matches():
    matches = {}
    for item in INSTRUMENTS.values():
        for key in ("id", "name", "symbol", "isin", "scheme_code"):
            if item.get(key):
                matches.setdefault((item["category"], name_key(item[key])), set()).add(item["id"])
    return {key: next(iter(ids)) for key, ids in matches.items() if len(ids) == 1}


MATCHES = instrument_matches()


def market_id(holding, category):
    details = holding.get("details", {})
    if category == "equity" and details.get("exchange", "NSE").strip().upper() not in {
        "NSE", "NSE INDIA", "NATIONAL STOCK EXCHANGE", "NATIONAL STOCK EXCHANGE OF INDIA",
    }:
        return None
    if category == "mutual_fund":
        if details.get("fund_plan", "direct") != "direct" or details.get("fund_option", "growth") != "growth":
            return None
        symbol = holding.get("instrument")
        identifiers = (symbol if symbol in INSTRUMENTS else None, details.get("isin"), details.get("scheme_code"))
    else:
        identifiers = (holding.get("instrument"), details.get("isin"), details.get("ticker"))
    keys = [value for value in identifiers if value]
    if not keys:
        keys = [holding.get("name") or ""]
    matches = {MATCHES.get((category, name_key(value))) for value in keys}
    if None in matches or len(matches) != 1:
        return None
    return next(iter(matches))


def position_quantity(holding, item):
    quantity = Decimal(str(holding["units"]))
    if item["category"] == "commodity":
        if item.get("commodity_type") == "etf":
            return quantity if holding.get("commodity_type") == "etf" else None
        if holding.get("commodity_type") != "physical":
            return None
        held = BENCHMARK_UNITS.get(holding.get("quantity_unit"))
        quoted = BENCHMARK_UNITS[item["quantity_unit"]]
        if not held or held[0] != quoted[0]:
            return None
        return quantity * held[1] / (quoted[1] * item["quote_quantity"])
    return quantity


class MarketView:
    def __init__(self, updates=None):
        updates = updates or {}
        self.observations = updates.get("observations", {})
        self.refresh = updates.get("refresh", {})

    def history(self, symbol):
        if INSTRUMENTS[symbol]["category"] in BOND_TYPES:
            return []
        seeded = SERIES[symbol]["history"]
        observed = self.observations.get(symbol)
        if not observed:
            return seeded
        first = min(observed)
        before = [point for point in seeded if point["date"] < first]
        if before:
            ratio = Decimal(observed[first]["close_paise"]) / before[-1]["close_paise"]
            before = [scale_mark(point, ratio) for point in before]
        return before + [observed[day] for day in sorted(observed)]

    def mark(self, symbol, on_date=None):
        candidates = self.history(symbol)
        if not candidates:
            return None
        if on_date is None:
            return candidates[-1]
        key = on_date.isoformat()
        index = bisect_right(candidates, key, key=lambda point: point["date"]) - 1
        return candidates[index] if index >= 0 else None

    def published_close(self, symbol, on_date):
        cutoff = on_date.isoformat()
        observed = self.observations.get(symbol, {})
        days = [day for day, mark in observed.items() if day <= cutoff and mark.get("source") in {"nse", "amfi"}]
        if not days:
            return None
        day = max(days)
        mark = observed[day]
        price = mark["nav"] if mark["source"] == "amfi" else format(Decimal(mark["close_paise"]) / 100, ".2f")
        return {"date": day, "source": mark["source"], "unit_price_inr": price}

    def series(self, symbol):
        if INSTRUMENTS[symbol]["category"] in BOND_TYPES:
            return {"history": [], "scenarios": {}}
        seeded = SERIES[symbol]
        history = self.history(symbol)
        latest = history[-1]
        if symbol not in self.observations:
            return seeded
        origin = date.fromisoformat(latest["date"])
        ratio = Decimal(latest["close_paise"]) / seeded["history"][-1]["close_paise"]
        scenarios = {}
        for name, path in seeded["scenarios"].items():
            rebased = []
            day = origin
            for point in path:
                day += timedelta(days=1)
                while day.weekday() >= 5 or day.isoformat() in HOLIDAYS:
                    day += timedelta(days=1)
                prices = {key: round(value * ratio) for key, value in point.items() if key.endswith("_paise")}
                rebased.append({"date": day.isoformat(), **prices})
            scenarios[name] = rebased
        return {"history": history, "scenarios": scenarios}

    def benchmark(self):
        points = self.observations.get("NIFTY-50", {})
        return [{"date": day, "value_paise": points[day]["close_paise"]} for day in sorted(points)]


def scale_mark(mark, ratio):
    adjusted = {key: max(1, round(value * ratio)) if key.endswith("_paise") else value for key, value in mark.items()}
    if "nav" in mark:
        adjusted["nav"] = format(Decimal(mark["nav"]) * ratio, ".6f")
    return adjusted


def holding_valuation(holding, category, valuation_date, market=None):
    item_id = market_id(holding, category)
    if not item_id:
        return None
    value = {"instrument_id": item_id}
    if category in BOND_TYPES:
        return value
    item = INSTRUMENTS[item_id]
    quantity = position_quantity(holding, item)
    mark = (market or MarketView()).mark(item_id, valuation_date)
    if quantity is None or not mark or mark["date"] < holding["purchase_date"]:
        return value
    return {"instrument_id": item_id, **value_at_mark(holding, quantity, mark)}


def value_at_mark(holding, quantity, mark):
    unit = Decimal(mark["nav"]) * 100 if "nav" in mark else Decimal(mark["close_paise"])
    market_value = int((quantity * unit).quantize(Decimal(1), rounding=ROUND_HALF_UP))
    return {
        "date": mark["date"],
        "source": mark.get("source", "simulation"),
        "value_paise": market_value,
        "gain_paise": market_value - holding["cost_paise"],
        **({"nav": mark["nav"]} if "nav" in mark else {}),
    }


def holding_history(holding, category, valuation_date, market):
    symbol = market_id(holding, category)
    if not symbol or category in BOND_TYPES:
        return []
    quantity = position_quantity(holding, INSTRUMENTS[symbol])
    if quantity is None:
        return []
    end = valuation_date.isoformat()
    return [value_at_mark(holding, quantity, mark) for mark in market.history(symbol)
            if holding["purchase_date"] <= mark["date"] <= end][-90:]
