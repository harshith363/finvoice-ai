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
        "ncdex": "https://www.ncdex.com/nkrishi_component",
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


def quantity_units(item):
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


def bond_years(item, day):
    # Listed maturity year is sufficient for demo pricing when the exact date is unavailable.
    maturity = date.fromisoformat(item["maturity_date"]) if "maturity_date" in item else date(
        item["maturity_year"], 7, 1,
    )
    return max((maturity - day).days / 365.25, 1 / 365.25)


def bond_mark(item, day, rate_level, credit_level, noise, stress):
    corporate = item["category"] == "corporate_bond"
    years = bond_years(item, day)
    frequency = item.get("coupon_frequency", 1)
    coupon = item["coupon_rate"]
    spread = (0.007 + max(coupon - 7.0, 0) * 0.003 + credit_level - stress * 0.003) if corporate else 0
    annual_yield = max(0.015, 0.062 + 0.012 * (1 - math.exp(-years / 12))
                       + rate_level + spread + noise * 0.00022 + stress * 0.002)
    # Approximate level-coupon clean price per INR 100 of face value.
    periodic_yield = annual_yield / frequency
    discount = (1 + periodic_yield) ** (-years * frequency)
    clean_price = (coupon / frequency) * (1 - discount) / periodic_yield + 100 * discount
    return {"close_paise": round(clean_price * 100), "yield_bps": round(annual_yield * 10_000)}


def traded_asset_mark(item, close, market_move, sector_move, rng, day, stance):
    commodity = item["category"] == "commodity"
    sector = item["sector"]
    volatility = {"Bullion": 0.008, "Base metals": 0.012, "Energy": 0.021, "Agriculture": 0.014}
    noise = rng.gauss(0, volatility.get(sector, 0.010))
    beta = (0.18 if sector == "Bullion" else 0.45) if commodity else 0.95
    sensitivity = {"Bullion": -0.30, "Base metals": 0.8, "Energy": 0.7, "Agriculture": 0.25}.get(sector, 1)
    seasonality = 0.001 * math.cos(day.timetuple().tm_yday / 365.25 * 2 * math.pi) if sector == "Agriculture" else 0
    move = 0.0002 + beta * market_move + sector_move + noise + seasonality + stance * sensitivity * 0.0018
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
        market_move, rate, credit, sectors = FACTORS[index]
        if item["category"] in BOND_TYPES:
            stress = stance * (index - start + 1) / (end - start)
            mark = bond_mark(item, day, rate, credit, rng.gauss(0, 1), stress)
        else:
            close, mark = traded_asset_mark(item, close, market_move, sectors[item["sector"]], rng, day, stance)
        points.append({"date": day.isoformat(), **mark})
    return points


def build_series(item):
    history = price_path(item, 0, HISTORY_COUNT, False)
    last_close = history[-1]["close_paise"] / 100
    return {
        "history": history,
        "scenarios": {
            name: price_path(item, HISTORY_COUNT, len(DAYS), True, last_close, stance)
            for name, stance in (("baseline", 0), ("risk_on", 1), ("risk_off", -1))
        },
    }


SERIES = {item_id: build_series(item) for item_id, item in INSTRUMENTS.items()}


def name_key(value):
    return re.sub(r"[^a-z0-9]+", "", re.sub(r"\b(?:limited|ltd)\b", "", value.casefold()))


def instrument_matches():
    matches = {}
    for item in INSTRUMENTS.values():
        for key in ("id", "name", "symbol", "isin"):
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
    if item["category"] in BOND_TYPES:
        face = holding.get("details", {}).get("face_value") or item.get("face_value")
        return quantity * Decimal(str(face)) / 100 if face else None
    if item["category"] == "commodity":
        if holding.get("commodity_type") != "physical":
            return None
        held = BENCHMARK_UNITS.get(holding.get("quantity_unit"))
        quoted = BENCHMARK_UNITS[item["quantity_unit"]]
        if not held or held[0] != quoted[0]:
            return None
        return quantity * held[1] / (quoted[1] * item["quote_quantity"])
    return quantity


def holding_valuation(holding, category, valuation_date):
    item_id = market_id(holding, category)
    if not item_id:
        return None
    value = {"instrument_id": item_id}
    item = INSTRUMENTS[item_id]
    quantity = position_quantity(holding, item)
    index = bisect_right(DAYS, min(valuation_date, HISTORY_END)) - 1
    if quantity is None or index < 0 or DAYS[index].isoformat() < holding["purchase_date"]:
        return value
    mark = SERIES[item_id]["history"][index]
    market_value = int((quantity * mark["close_paise"]).quantize(Decimal(1), rounding=ROUND_HALF_UP))
    return {
        **value,
        "date": mark["date"],
        "value_paise": market_value,
        "gain_paise": market_value - holding["cost_paise"],
    }
