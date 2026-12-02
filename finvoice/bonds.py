from datetime import date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field


CATALOG = {
    "DEMO-GILT": "Demo Government Bond",
    "DEMO-CORP": "Demo Corporate Bond",
}
LANGUAGES = {
    "en-IN": "Indian English",
    "hi-IN": "Hindi",
    "ta-IN": "Tamil",
    "kn": "Kannada",
    "mr-IN": "Marathi",
}


class BondPurchase(BaseModel):
    model_config = ConfigDict(extra="forbid")

    instrument: str = Field(max_length=32)
    units: int = Field(gt=0, le=1_000_000)
    purchase_date: date
    total_cost: Decimal = Field(gt=0, max_digits=12, decimal_places=2)


def today() -> date:
    return datetime.now(ZoneInfo("Asia/Kolkata")).date()


def validate_purchase(purchase: BondPurchase) -> dict:
    if purchase.instrument not in CATALOG:
        raise ValueError("Select a bond from the demo catalogue.")
    if purchase.purchase_date > today():
        raise ValueError("The purchase date must be today or earlier.")
    return {
        "instrument": purchase.instrument,
        "name": CATALOG[purchase.instrument],
        "units": purchase.units,
        "purchase_date": purchase.purchase_date.isoformat(),
        "cost_paise": int(purchase.total_cost * 100),
    }
