from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from .market import BOND_TYPES, INSTRUMENTS, quantity_units
from .portfolio_details import DETAIL_TEXT_LIMIT, validate_details


ASSET_CATEGORIES = {
    "DEMO-GILT": "government_bond",
    "DEMO-CORP": "corporate_bond",
    "DEMO-EQUITY": "equity",
    "RELIANCE": "equity",
    "DEMO-GOLD": "commodity",
    "DEMO-SILVER": "commodity",
}
PORTFOLIO_CATALOG = {key: item["name"] for key, item in INSTRUMENTS.items()}
ASSET_CATEGORIES.update({key: item["category"] for key, item in INSTRUMENTS.items()})
LANGUAGES = {
    "en-IN": "Indian English",
    "hi-IN": "Hindi",
    "ta-IN": "Tamil",
    "kn": "Kannada",
    "mr-IN": "Marathi",
}


class PurchaseDetails(BaseModel):
    model_config = ConfigDict(extra="forbid")

    instrument: str = Field(max_length=32)
    units: int = Field(gt=0, le=1_000_000)
    purchase_date: date


class BondPurchase(PurchaseDetails):
    total_cost: Decimal = Field(gt=0, max_digits=12, decimal_places=2)


DetailValues = dict[str, Annotated[str, StringConstraints(max_length=DETAIL_TEXT_LIMIT)]]


class PortfolioPurchase(BaseModel):
    model_config = ConfigDict(extra="forbid")
    instrument: str | None = Field(default=None, max_length=32)
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)] | None = None
    category: str | None = None
    commodity_type: Literal["physical", "etf", "futures"] | None = None
    quantity_unit: str | None = Field(default=None, max_length=16)
    units: Decimal = Field(gt=0, le=1_000_000, decimal_places=6)
    purchase_date: date
    total_cost: Decimal | None = Field(default=None, gt=0, max_digits=12, decimal_places=2)
    unit_price: Decimal | None = Field(default=None, gt=0, max_digits=16, decimal_places=6)
    details: DetailValues = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_entry(self):
        item = INSTRUMENTS.get(self.instrument)
        if not item:
            raise ValueError("Select an instrument from the demo catalogue.")
        if self.category and self.category != item["category"]:
            raise ValueError("Choose a catalogue instrument in the selected asset type.")
        self.category = item["category"]
        self.name = item["name"]
        if self.category == "commodity":
            if item.get("commodity_type") == "etf":
                if self.commodity_type != "etf" or self.quantity_unit:
                    raise ValueError("Use ETF units for this instrument.")
            elif self.commodity_type != "physical" or self.quantity_unit not in quantity_units(item):
                raise ValueError("Choose a compatible physical commodity unit.")
        elif self.commodity_type or self.quantity_unit:
            raise ValueError("Commodity holding type and unit are only used for commodities.")
        if self.category != "mutual_fund" and self.commodity_type != "physical":
            if self.units != self.units.to_integral_value():
                raise ValueError("Enter a whole quantity for this asset.")
        if self.purchase_date > today():
            raise ValueError("The purchase date must be today or earlier.")
        if (self.total_cost is None) == (self.unit_price is None):
            raise ValueError("Enter either the total paid or the price per unit.")
        if not Decimal("0.01") <= self.cost <= Decimal("9999999999.99"):
            raise ValueError("The calculated total is outside the supported range.")
        self.details = validate_details(self.category, self.commodity_type, self.details)
        for field, catalogue_field in (("isin", "isin"), ("ticker", "symbol"), ("exchange", "venue"),
                                       ("scheme_code", "scheme_code")):
            value = self.details.get(field)
            if value and value.upper() != item.get(catalogue_field):
                raise ValueError("Instrument identifiers must match the catalogue selection.")
        if self.category == "mutual_fund" and (
            self.details.get("fund_plan", "direct") != "direct" or self.details.get("fund_option", "growth") != "growth"
        ):
            raise ValueError("The selected fund is the Direct Growth scheme.")
        return self

    @property
    def cost(self):
        if self.total_cost is not None:
            return self.total_cost
        return (self.units * self.unit_price).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    def holding(self):
        payload = {
            "instrument": self.instrument,
            "name": self.name,
            "category": self.category,
            "units": int(self.units) if self.units == self.units.to_integral_value() else format(self.units, "f"),
            "purchase_date": self.purchase_date.isoformat(),
            "cost_paise": int(self.cost * 100),
            "currency": "INR",
            "details": self.details,
        }
        if self.commodity_type:
            payload.update(commodity_type=self.commodity_type, quantity_unit=self.quantity_unit)
        if self.unit_price is not None:
            payload["unit_price"] = format(self.unit_price, "f")
            if self.unit_price * 100 == int(self.unit_price * 100):
                payload["unit_price_paise"] = int(self.unit_price * 100)
        return payload


def today() -> date:
    return datetime.now(ZoneInfo("Asia/Kolkata")).date()


def validate_purchase(purchase: BondPurchase) -> dict:
    if INSTRUMENTS.get(purchase.instrument, {}).get("category") not in BOND_TYPES:
        raise ValueError("Select a bond from the demo catalogue.")
    if purchase.purchase_date > today():
        raise ValueError("The purchase date must be today or earlier.")
    return {
        "instrument": purchase.instrument,
        "name": PORTFOLIO_CATALOG[purchase.instrument],
        "units": purchase.units,
        "purchase_date": purchase.purchase_date.isoformat(),
        "cost_paise": int(purchase.total_cost * 100),
    }
