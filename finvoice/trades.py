"""Record completed transactions against the user's portfolio lots."""

from datetime import date
from decimal import Decimal
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .bond_income import paise
from .bonds import PortfolioPurchase
from .market import BOND_TYPES, INSTRUMENTS, market_id
from .planning import ChangeRejected


TRADE_INSTRUMENTS = {key for key, item in INSTRUMENTS.items() if item["category"] != "mutual_fund"}


class TradeTicket(BaseModel):
    model_config = ConfigDict(extra="forbid")
    side: Literal["buy", "sell"]
    instrument: str = Field(max_length=32)
    quantity: Decimal = Field(gt=0, le=1_000_000, decimal_places=6)
    trade_date: date
    total_amount: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    quantity_unit: str | None = Field(default=None, max_length=16)
    face_value: Decimal | None = Field(default=None, gt=0, max_digits=12, decimal_places=2)

    def purchase(self):
        item = INSTRUMENTS[self.instrument]
        commodity_type = item.get("commodity_type", "physical") if item["category"] == "commodity" else None
        return PortfolioPurchase(instrument=self.instrument, units=self.quantity, purchase_date=self.trade_date,
                                 total_cost=self.total_amount, commodity_type=commodity_type,
                                 quantity_unit=self.quantity_unit,
                                 details={"face_value": format(self.face_value, "f")} if self.face_value else {})

    @model_validator(mode="after")
    def check_trade(self):
        if self.instrument not in TRADE_INSTRUMENTS:
            raise ValueError("Choose an instrument from the Trade catalogue.")
        if self.face_value is not None and (self.side != "buy" or INSTRUMENTS[self.instrument]["category"] not in BOND_TYPES):
            raise ValueError("Face value applies to bond purchases.")
        self.purchase()
        return self


def apply_trade(key, ticket, holdings):
    entry = ticket.purchase().holding()
    record = {"id": key, "side": ticket.side, "instrument": ticket.instrument, "name": entry["name"],
              "quantity": entry["units"], "trade_date": entry["purchase_date"], "total_paise": entry["cost_paise"],
              "quantity_unit": ticket.quantity_unit, "face_value": entry["details"].get("face_value")}
    if ticket.side == "buy":
        return record, {uuid4().hex: entry}

    category = entry["category"]
    lots = sorted((holding for holding in holdings if (
        holding["purchase_date"] <= entry["purchase_date"]
        and market_id(holding, holding.get("category") or category) == ticket.instrument
        and holding.get("quantity_unit") == ticket.quantity_unit
    )), key=lambda holding: (holding["purchase_date"], holding["id"]))
    remaining = ticket.quantity
    if sum(Decimal(str(lot["units"])) for lot in lots) < remaining:
        raise ChangeRejected("The portfolio did not hold enough units on that date in the selected unit.")

    changes = {}
    sold_cost = 0
    for lot in lots:
        if remaining == 0:
            break
        quantity = Decimal(str(lot["units"]))
        used = min(quantity, remaining)
        cost = paise(lot["cost_paise"] * used / quantity)
        sold_cost += cost
        remaining -= used
        key = lot["id"]
        updated = {field: value for field, value in lot.items() if field != "id"}
        if used == quantity:
            updated["closed"] = True
        else:
            left = quantity - used
            updated["units"] = int(left) if left == left.to_integral_value() else format(left, "f")
            updated["cost_paise"] -= cost
            details = updated.get("details", {})
            if "coupons_received" in details:
                received = paise(Decimal(details["coupons_received"]) * 100 * left / quantity)
                updated["details"] = {**details, "coupons_received": format(Decimal(received) / 100, ".2f")}
        changes[key] = updated
    return {**record, "cost_paise": sold_cost, "realized_paise": record["total_paise"] - sold_cost}, changes
