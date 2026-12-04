"""A paper-trading ledger with dated mark-to-market replay."""

from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from time import time
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

from .market import HISTORY_START, INSTRUMENTS, MarketView
from .planning import ChangeRejected

OPENING_CASH_PAISE = 10_000_000
FEE_PAISE = 100
QUOTE_SECONDS = 300
ELIGIBLE = ("RELIANCE", "INFY", "TCS", "HDFCBANK", "ICICIBANK")


class OrderTicket(BaseModel):
    model_config = ConfigDict(extra="forbid")
    side: Literal["buy", "sell"]
    instrument: Literal["RELIANCE", "INFY", "TCS", "HDFCBANK", "ICICIBANK"]
    quantity: int = Field(strict=True, gt=0, le=100_000)


def balance(state):
    return state.get("cash_paise", OPENING_CASH_PAISE)


def positions(state):
    return [{"instrument": symbol, "name": INSTRUMENTS[symbol]["name"],
             "quantity": sum(lot["quantity"] for lot in lots),
             "cost_paise": sum(lot["cost_paise"] for lot in lots)}
            for symbol, lots in state.get("lots", {}).items() if lots]


def account_view(state, market=None, on_date=None, reprice_open=False):
    market = market or MarketView()
    orders = sorted(state.get("orders", {}).values(), key=lambda order: order["completed_at"], reverse=True)
    latest = max(market.mark(symbol)["date"] for symbol in ELIGIBLE)
    end = min(on_date, date.fromisoformat(latest)) if on_date else date.fromisoformat(latest)
    mark_date = max((mark["date"] for symbol in ELIGIBLE if (mark := market.mark(symbol, end))), default=None)
    shown = replay_account(orders, mark_date) if on_date and not reprice_open else state
    open_positions = positions(shown)
    for position in open_positions:
        mark = market.mark(position["instrument"], end)
        if not mark:
            continue
        value = mark["close_paise"] * position["quantity"]
        position.update(value_paise=value, unrealized_paise=value - position["cost_paise"],
                        mark_date=mark["date"], source=mark.get("source", "simulation"))
    equity = sum(position.get("value_paise", 0) for position in open_positions)
    cash = balance(shown)
    return {"cash_paise": cash, "positions": open_positions, "equity_value_paise": equity,
            "account_value_paise": cash + equity,
            "unrealized_paise": sum(position.get("unrealized_paise", 0) for position in open_positions),
            "mark_date": mark_date, "first_date": HISTORY_START.isoformat(), "latest_date": latest,
            "historical": on_date is not None, "repriced_current_positions": on_date is not None and reprice_open,
            "orders": orders if not on_date else [order for order in orders if mark_date and order["mark_date"] <= mark_date]}


def replay_account(orders, through):
    result = {"cash_paise": OPENING_CASH_PAISE, "lots": {}}
    for order in reversed(orders):
        if not through or order["status"] != "filled" or order["mark_date"] > through:
            continue
        cash_delta = order["cash_delta_paise"]
        result["cash_paise"] += cash_delta
        lots = result["lots"].setdefault(order["instrument"], [])
        if order["side"] == "buy":
            lots.append({"quantity": order["quantity"], "cost_paise": -cash_delta})
        else:
            consume_lots(lots, order["quantity"])
    return result


def check_balance(state, side, symbol, quantity, gross):
    if side == "buy" and gross + FEE_PAISE > balance(state):
        raise ChangeRejected("There is insufficient mock cash for this order.")
    if side == "sell":
        available = sum(lot["quantity"] for lot in state.get("lots", {}).get(symbol, []))
        if quantity > available:
            raise ChangeRejected("There are insufficient mock shares for this sale.")


def preview_order(state, ticket, market=None):
    market = market or MarketView()
    now = time()
    mark = market.mark(ticket.instrument)
    gross = mark["close_paise"] * ticket.quantity
    check_balance(state, ticket.side, ticket.instrument, ticket.quantity, gross)
    drafts = {key: entry for key, entry in state.get("drafts", {}).items() if entry["expires"] > now}
    if len(drafts) >= 30:
        raise ChangeRejected("Too many active order previews. Wait for a preview to expire.")
    key = uuid4().hex
    buying = ticket.side == "buy"
    cash_delta = -gross - FEE_PAISE if buying else gross - FEE_PAISE
    projected_cash = balance(state) + cash_delta
    projected_equity = account_view(state, market)["equity_value_paise"] + (gross if buying else -gross)
    projected_total = projected_cash + projected_equity
    order = {**ticket.model_dump(), "id": key, "status": "preview", "order_type": "market",
             "mark_date": mark["date"], "mark_source": mark.get("source", "simulation"),
             "unit_paise": mark["close_paise"], "gross_paise": gross,
             "fee_paise": FEE_PAISE, "expires": now + QUOTE_SECONDS,
             "cash_delta_paise": cash_delta, "projected_cash_paise": projected_cash,
             "projected_equity_bps": round(Decimal(projected_equity * 10_000) / projected_total) if projected_total else None}
    drafts[key] = order
    state["drafts"] = drafts
    return order


def consume_lots(lots, quantity):
    cost = 0
    while quantity:
        lot = lots[0]
        used = min(quantity, lot["quantity"])
        portion = int((Decimal(lot["cost_paise"] * used) / lot["quantity"]).quantize(Decimal(1), rounding=ROUND_HALF_UP))
        cost += portion
        quantity -= used
        lot["quantity"] -= used
        lot["cost_paise"] -= portion
        if not lot["quantity"]:
            lots.pop(0)
    return cost


def confirm_order(state, key, market=None):
    orders = state.setdefault("orders", {})
    if key in orders:
        return orders[key]
    draft = state.get("drafts", {}).get(key)
    if not draft or draft["expires"] <= time():
        raise ChangeRejected("This preview is unavailable. Create a new one.")
    if len(orders) >= 200:
        raise ChangeRejected("This mock account has reached its 200-order demo limit.")
    symbol = draft["instrument"]
    mark = (market or MarketView()).mark(symbol)
    if (draft["mark_date"] != mark["date"] or draft["unit_paise"] != mark["close_paise"]
            or draft.get("mark_source", "simulation") != mark.get("source", "simulation") or draft["fee_paise"] != FEE_PAISE):
        raise ChangeRejected("The simulation quote changed. Create a new preview.")
    side, quantity = draft["side"], draft["quantity"]
    try:
        check_balance(state, side, symbol, quantity, draft["gross_paise"])
    except ChangeRejected as error:
        result = {**draft, "status": "rejected", "completed_at": time(), "reason": str(error)}
        orders[key] = result
        del state["drafts"][key]
        return result
    cash = balance(state) + draft["cash_delta_paise"]
    lots = state.setdefault("lots", {}).setdefault(symbol, [])
    realized = None
    if side == "buy":
        lots.append({"quantity": quantity, "cost_paise": -draft["cash_delta_paise"]})
    else:
        realized = draft["cash_delta_paise"] - consume_lots(lots, quantity)
    result = {**draft, "status": "filled", "completed_at": time(), "fill_id": key, "realized_paise": realized,
              "cash_paise": cash, "position_quantity": sum(lot["quantity"] for lot in lots)}
    state["cash_paise"] = cash
    orders[key] = result
    del state["drafts"][key]
    return result


def mock_snapshot(state, market=None):
    view = account_view(state, market)
    count = len(view["positions"])
    return {"as_of": view["mark_date"], "basis": "Mock replay values",
            "holdings": count, "priced_holdings": count, "value_paise": view["account_value_paise"],
            "values": {"equity": view["equity_value_paise"], "cash": view["cash_paise"]},
            "excluded": [], "stale": False}
