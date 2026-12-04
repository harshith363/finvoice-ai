from datetime import date
from decimal import Decimal
from typing import Annotated

from pydantic import Field, TypeAdapter


ASSET_TYPES = {
    "government_bond": "Government bonds",
    "corporate_bond": "Corporate bonds",
    "equity": "Listed equities",
    "commodity": "Commodities",
    "mutual_fund": "Mutual funds",
}
COMMODITY_UNITS = {
    "physical": ["g", "kg", "troy oz", "lb", "tonne", "barrel", "MMBtu", "unit"],
    "etf": ["unit"],
    "futures": ["contract"],
}
DETAIL_TEXT_LIMIT = 160

BOND_TERMS = {
    "isin": "ISIN",
    "issue": "Issue or tranche",
    "maturity_date": "Maturity date",
    "coupon_rate": "Annual coupon (%)",
    "coupon_frequency": "Coupon frequency",
    "face_value": "Face value per bond (₹)",
    "accrued_interest": "Total accrued interest paid (₹)",
    "coupons_received": "Confirmed coupons received (₹)",
}
LISTING = {"ticker": "Ticker", "exchange": "Exchange", "isin": "ISIN"}
DETAIL_FIELDS = {
    "government_bond": BOND_TERMS,
    "corporate_bond": {
        **BOND_TERMS,
        "credit_rating": "Credit rating",
        "rating_date": "Rating date",
        "seniority": "Seniority",
        "early_redemption": "Early redemption terms",
    },
    "equity": {**LISTING, "share_class": "Share class"},
    "commodity": {},
    "mutual_fund": {
        "scheme_code": "AMFI scheme code",
        "isin": "ISIN",
        "fund_plan": "Plan",
        "fund_option": "Distribution option",
        "allotment_nav": "Allotment NAV (₹)",
        "folio_label": "Masked folio reference",
    },
}
COMMODITY_DETAILS = {
    "physical": {"purity": "Purity (such as 22K or 999)"},
    "etf": LISTING,
    "futures": {
        "exchange": "Exchange",
        "contract_code": "Contract code",
        "expiry_date": "Contract expiry date",
    },
}
COMMON_DETAILS = {
    "custodian": "Broker or custodian",
    "trade_reference": "Trade reference",
    "settlement_date": "Settlement date",
    "fees": "Fees (₹)",
    "taxes": "Taxes (₹)",
    "notes": "Notes",
}
IDENTIFIER_HELP = {
    "government_bond": "A maturity date, coupon rate, or ISIN helps match the bond and estimate its payments.",
    "corporate_bond": "An issue, ISIN, or maturity date helps match the bond. A credit rating helps assess risk.",
    "equity": "A ticker and exchange or an ISIN helps match prices and dividends.",
    "commodity": "Purity helps value physical metal. A listing or contract code helps match exchange prices.",
    "mutual_fund": "A scheme code or plan and distribution option help match the correct NAV history.",
}
CHOICES = {
    "fund_plan": {"direct": "Direct", "regular": "Regular"},
    "fund_option": {"growth": "Growth", "idcw_payout": "IDCW payout", "idcw_reinvestment": "IDCW reinvestment"},
}
MONEY = TypeAdapter(Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=2)])
DETAIL_NUMBERS = {
    "coupon_rate": TypeAdapter(Annotated[Decimal, Field(ge=0, max_digits=9, decimal_places=6)]),
    "face_value": TypeAdapter(Annotated[Decimal, Field(gt=0, max_digits=12, decimal_places=2)]),
    "allotment_nav": TypeAdapter(Annotated[Decimal, Field(gt=0, max_digits=16, decimal_places=6)]),
    "accrued_interest": MONEY,
    "coupons_received": MONEY,
    "fees": MONEY,
    "taxes": MONEY,
}
ALL_DETAIL_FIELDS = {**COMMON_DETAILS, **{
    key: label
    for fields in (*DETAIL_FIELDS.values(), *COMMODITY_DETAILS.values())
    for key, label in fields.items()
}}


def detail_schema():
    return {
        field: {
            "label": label,
            "type": "date" if field.endswith("_date") else "number" if field in DETAIL_NUMBERS else "text",
            "choices": CHOICES.get(field),
        }
        for field, label in ALL_DETAIL_FIELDS.items()
    }


def validate_details(category, commodity_type, details):
    allowed = {**DETAIL_FIELDS[category], **COMMON_DETAILS}
    if category == "commodity" and commodity_type:
        allowed.update(COMMODITY_DETAILS[commodity_type])
    result = {}
    for field, raw in details.items():
        if field not in allowed:
            raise ValueError("An optional field does not apply to this asset type.")
        value = raw.strip()
        if not value:
            continue
        try:
            if field.endswith("_date"):
                value = date.fromisoformat(value).isoformat()
            elif field in DETAIL_NUMBERS:
                value = format(DETAIL_NUMBERS[field].validate_python(value), "f")
            elif field in CHOICES and value not in CHOICES[field]:
                raise ValueError()
            elif field == "isin":
                value = value.upper()
                if len(value) != 12 or not value.isascii() or not value.isalnum():
                    raise ValueError()
        except ValueError:
            raise ValueError(f"Enter a valid value for {allowed[field]}.") from None
        result[field] = value
    return result
