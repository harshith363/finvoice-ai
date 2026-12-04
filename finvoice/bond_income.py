"""Coupon schedule and income for fixed-rate bond holdings."""

from calendar import monthrange
from datetime import date
from decimal import Decimal, ROUND_HALF_UP


def paise(amount):
    return int(amount.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def coupon_date(maturity, months_back):
    year, month = divmod(maturity.year * 12 + maturity.month - 1 - months_back, 12)
    day = min(maturity.day, monthrange(year, month + 1)[1])
    return date(year, month + 1, day)

def period_at(maturity, day, months_per_coupon):
    months_back = (maturity.year - day.year) * 12 + maturity.month - day.month
    index = max(0, months_back // months_per_coupon)
    return index + (coupon_date(maturity, index * months_per_coupon) > day)


def bond_income(holding, item, as_of):
    details = holding.get("details", {})
    face = details.get("face_value") or item.get("face_value")
    annual_rate = details.get("coupon_rate", item.get("coupon_rate"))
    maturity = details.get("maturity_date") or item.get("maturity_date")
    frequency = details.get("coupon_frequency") or item.get("coupon_frequency")
    frequencies = {"annual": 1, "annually": 1, "semiannual": 2, "halfyearly": 2,
                   "semiannually": 2, "quarterly": 4, "monthly": 12, "1": 1, "2": 2, "4": 4, "12": 12}
    frequency = frequency if isinstance(frequency, int) else frequencies.get(str(frequency).casefold().replace(" ", "").replace("-", ""))
    received = details.get("coupons_received")
    received_paise = paise(Decimal(received) * 100) if received is not None else None
    result = {
        "as_of": as_of.isoformat(), "received_paise": received_paise,
        "coupon_rate": annual_rate, "remaining_paise": None,
        "annual_paise": None, "accrued_paise": None, "scheduled_paise": None, "next_date": None,
        "next_paise": None, "schedule_available": False,
    }
    if face is None or annual_rate is None:
        return result
    annual = Decimal(str(face)) * Decimal(str(holding["units"])) * Decimal(str(annual_rate))
    result["annual_paise"] = paise(annual)
    if not maturity or frequency not in (1, 2, 4, 12):
        return result
    maturity = date.fromisoformat(maturity)
    owned_from = date.fromisoformat(details.get("settlement_date") or holding["purchase_date"])
    if maturity < owned_from:
        return result
    months = 12 // frequency
    coupon = annual / frequency
    period = period_at(maturity, max(as_of, owned_from), months)
    scheduled = max(0, period_at(maturity, owned_from, months) - period)
    previous = coupon_date(maturity, period * months)
    next_payment = coupon_date(maturity, (period - 1) * months) if period else None
    # The accrued balance follows the full scheduled coupon period. Purchase accrued
    # interest is already included when the user records the total they actually paid.
    accrued = (coupon * max(0, (as_of - previous).days) / (next_payment - previous).days
               if next_payment and owned_from <= as_of else Decimal(0))
    result.update(schedule_available=True, accrued_paise=paise(accrued), scheduled_paise=paise(coupon * scheduled),
                  remaining_paise=paise(coupon * period),
                  next_date=next_payment.isoformat() if next_payment and next_payment > owned_from else None,
                  next_paise=paise(coupon) if next_payment and next_payment > owned_from else None)
    return result
