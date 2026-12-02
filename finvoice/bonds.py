from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from .portfolio_details import ASSET_TYPES, COMMODITY_UNITS, DETAIL_TEXT_LIMIT, validate_details


CATALOG = {
    "DEMO-GILT": "Demo Government Bond",
    "DEMO-CORP": "Demo Corporate Bond",
}
ASSET_CATEGORIES = {
    "DEMO-GILT": "government_bond",
    "DEMO-CORP": "corporate_bond",
    "DEMO-EQUITY": "equity",
    "RELIANCE": "equity",
    "DEMO-GOLD": "commodity",
    "DEMO-SILVER": "commodity",
}
PORTFOLIO_CATALOG = {
    **CATALOG,
    "DEMO-EQUITY": "Demo Equity",
    "RELIANCE": "Reliance Industries Limited",
    "DEMO-GOLD": "Demo Gold",
    "DEMO-SILVER": "Demo Silver",
}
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
        if self.instrument:
            catalog_category = ASSET_CATEGORIES.get(self.instrument)
            if not catalog_category or (self.category and self.category != catalog_category):
                raise ValueError("Choose a catalogue instrument in the selected asset type.")
            legacy_commodity = self.category is None and catalog_category == "commodity"
            self.category = catalog_category
            self.name = PORTFOLIO_CATALOG[self.instrument]
        else:
            legacy_commodity = False
        if not self.name or self.category not in ASSET_TYPES:
            raise ValueError("Enter an instrument name and asset type.")
        if self.category == "commodity" and not legacy_commodity:
            if self.commodity_type is None or self.quantity_unit not in COMMODITY_UNITS[self.commodity_type]:
                raise ValueError("Choose a commodity holding type and quantity unit.")
        elif self.commodity_type or self.quantity_unit:
            raise ValueError("Commodity holding type and unit are only used for commodities.")
        if self.category in {"government_bond", "corporate_bond", "equity"} or self.commodity_type == "futures" or legacy_commodity:
            if self.units != self.units.to_integral_value():
                raise ValueError("Enter a whole quantity for this asset.")
        if self.purchase_date > today():
            raise ValueError("The purchase date must be today or earlier.")
        if (self.total_cost is None) == (self.unit_price is None):
            raise ValueError("Enter either the total paid or the price per unit.")
        if not Decimal("0.01") <= self.cost <= Decimal("9999999999.99"):
            raise ValueError("The calculated total is outside the supported range.")
        self.details = validate_details(self.category, self.commodity_type, self.details)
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
    if purchase.instrument not in CATALOG:
        raise ValueError("Select a bond from the demo catalogue.")
    return validate_portfolio_purchase(purchase)


def validate_portfolio_purchase(purchase: BondPurchase) -> dict:
    if purchase.instrument not in PORTFOLIO_CATALOG:
        raise ValueError("Select an instrument from the demo catalogue.")
    if purchase.purchase_date > today():
        raise ValueError("The purchase date must be today or earlier.")
    return {
        "instrument": purchase.instrument,
        "name": PORTFOLIO_CATALOG[purchase.instrument],
        "units": purchase.units,
        "purchase_date": purchase.purchase_date.isoformat(),
        "cost_paise": int(purchase.total_cost * 100),
    }
