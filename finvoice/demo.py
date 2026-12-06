"""Synthetic portfolio shared as the starting point for isolated demo sessions."""

from datetime import timedelta
from hashlib import sha256
from uuid import UUID

from .bonds import PortfolioPurchase, today
from .planning import Goal, Profile, Target, save_version
from .trades import TradeTicket, apply_trade

DEMO_TOKEN_PREFIX = "finvoice_demo_"
DEMO_DURATION_SECONDS = 7200


def demo_portfolio():
    day = today()
    holdings = {}
    lots = (
        ("IN0020230010", 1200, 150, "118800.00", {}),
        ("TCS", 22, 100, "68420.00", {}),
        ("GOLDBEES", 350, 85, "34300.00", {"commodity_type": "etf"}),
        ("AMFI-119091", "10.25", 60, "55000.00", {}),
    )
    for index, (instrument, units, days_ago, cost, extra) in enumerate(lots, 1):
        purchase = PortfolioPurchase(instrument=instrument, units=units, total_cost=cost,
                                     purchase_date=day - timedelta(days=days_ago), **extra)
        holdings[UUID(int=index).hex] = purchase.holding()

    trades = {}
    for index, (side, quantity, days_ago, total) in enumerate((
        ("buy", 45, 90, "63225.00"), ("sell", 8, 20, "11920.00"),
    ), 1):
        ticket = TradeTicket(side=side, instrument="RELIANCE", quantity=quantity,
                             trade_date=day - timedelta(days=days_ago), total_amount=total)
        key = UUID(int=100 + index).hex
        trade, changed = apply_trade(key, ticket, [{"id": key, **value} for key, value in holdings.items()])
        trades[key] = trade
        holdings.update(changed)

    plan = {}
    save_version(plan, "goals", "demo-home-goal", Goal(
        name="Home down payment", target_paise=80_000_000, target_date=day + timedelta(days=730),
        earmarked_paise=26_000_000, contribution_paise=1_500_000, priority="high",
        risk_tolerance="medium", cash_access="at_goal",
    ))
    save_version(plan, "profiles", "current", Profile(
        age=34, horizon="Two years", liquidity="Keep emergency savings accessible",
        cash_access="early", experience="some", willingness="medium", capacity="medium",
    ))
    save_version(plan, "targets", "recorded", Target(band_bps=400, weights={
        "government_bond": 2200, "corporate_bond": 0, "equity": 4800, "commodity": 1200, "mutual_fund": 1800,
    }))
    return holdings, trades, plan


def demo_workspace_uid(uid, token):
    if not token.startswith(DEMO_TOKEN_PREFIX):
        return None
    value = token.removeprefix(DEMO_TOKEN_PREFIX)
    if len(value) != 64 or any(character not in "0123456789abcdef" for character in value):
        return None
    return f"{uid}:{sha256(value.encode()).hexdigest()}"
