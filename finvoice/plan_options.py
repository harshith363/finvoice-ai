"""Goal-level educational comparisons with explicit timing and risk filters."""

from calendar import monthrange
from datetime import date
from decimal import Decimal, ROUND_CEILING, ROUND_HALF_UP

from .market import BOND_TYPES, INSTRUMENTS

RBI = "https://www.rbi.org.in/scripts/FS_FAQs.aspx?Id=145"
DICGC = "https://www.rbi.org.in/scripts/FS_FAQs.aspx?Id=64&fn=2"
POST = "https://www.indiapost.gov.in/banking-services/savings"
SCSS = "https://www.indiapost.gov.in/documents/offerings/schemesandservices/posb/SeniorCitizensSavingsScheme2019English.pdf"
SEBI = "https://investor.sebi.gov.in/riskometer.html"
RISK = {"low": 0, "medium": 1, "high": 2}
# Annual effective planning assumptions in basis points, before taxes and charges.
# They are editable in code and deliberately independent of vendor quotes.
RETURNS = {
    "savings": (300, 200), "fd": (650, 500), "rd": (600, 450), "tbill": (550, 400),
    "post_td": (700, 550), "post_rd": (650, 500), "nsc": (750, 600), "ppf": (700, 550),
    "scss": (800, 650), "liquid": (550, 300), "debt": (650, 100),
    "hybrid": (850, -300), "index": (1000, -700),
}

# The risk tiers and fund horizons are demo planning filters. Each fund's published
# Riskometer, fees and redemption terms govern its actual characteristics.
OPTIONS = {
    "savings": ("Bank savings account", "bank", "low", "on_demand", "On demand", None, DICGC,
                "Check the bank’s deposit insurance and account terms."),
    "fd": ("Bank fixed deposit (FD)", "bank", "low", "conditional", "Choose a maturity date", None, DICGC,
           "Select a maturity before the goal. Check premature withdrawal terms."),
    "rd": ("Bank recurring deposit (RD)", "bank", "low", "conditional", "Choose a contribution term", None, DICGC,
           "Check the bank’s instalment schedule, maturity and missed-payment terms."),
    "tbill": ("Treasury bills (T-bills)", "government", "low", "conditional", "91, 182 or 364 days", 91, RBI,
              "Maturity can match a short goal. Selling early exposes you to the market price."),
    "post_td": ("Post Office Time Deposit", "post", "low", "conditional", "1, 2, 3 or 5 years", 365, POST,
                "Choose a term that finishes before the goal and check early closure rules."),
    "post_rd": ("Post Office Recurring Deposit", "post", "low", "conditional", "5 years", 1825, POST,
                "Monthly deposits with a five-year maturity. Early closure rules apply."),
    "nsc": ("National Savings Certificate (NSC)", "post", "low", "restricted", "5 years", 1825, POST,
            "Plan to hold to maturity. Premature encashment is restricted."),
    "ppf": ("Public Provident Fund (PPF)", "post", "low", "restricted", "15 years after the opening financial year",
            None, POST, "Check withdrawals and the actual maturity date before earmarking funds."),
    "scss": ("Senior Citizens Savings Scheme (SCSS)", "post", "low", "conditional", "5 years", 1825, SCSS,
             "General entry begins at age 60. Some retirees can qualify earlier under separate rules."),
    "liquid": ("Overnight or liquid mutual fund", "fund", "medium", "conditional", "Check settlement time", 30, SEBI,
               "NAV can move. Check the scheme Riskometer, exit load and redemption timing."),
    "debt": ("Short-duration debt mutual fund", "fund", "medium", "conditional", "2+ years in this comparison", 730, SEBI,
             "Credit quality and interest-rate moves can affect NAV."),
    "hybrid": ("Diversified hybrid mutual fund", "fund", "medium", "conditional", "5+ years in this comparison", 1825, SEBI,
               "Equity exposure and risk vary by scheme. Check the current Riskometer."),
    "index": ("Broad equity index mutual fund", "fund", "high", "conditional", "7+ years in this comparison", 2555, SEBI,
              "Equity can decline materially near the goal deadline. Check the current Riskometer."),
}


def instrument_catalogue():
    return [
        {"id": key, "name": name, "group": group, "risk": risk, "access": access,
         "term": term, "source": source, "detail": detail, "return_bps": RETURNS[key][0],
         "lower_return_bps": RETURNS[key][1]}
        for key, (name, group, risk, access, term, _, source, detail) in OPTIONS.items()
    ]


def deadline_age(age, on_date, deadline):
    if age is None or deadline < on_date:
        return None
    years = deadline.year - on_date.year
    anniversary = date(deadline.year, on_date.month,
                       min(on_date.day, monthrange(deadline.year, on_date.month)[1]))
    return age + years - (deadline < anniversary)


def filter_option(key, access, min_days, on_date, deadline, profile, risk_limit):
    days_left = (deadline - on_date).days
    if days_left < 0:
        return "goal_ended"
    if key == "scss" and (profile.get("age") is None or profile["age"] < 60):
        return "check_age"
    if key == "ppf":
        opening_financial_year = on_date.year - (on_date.month < 4)
        if deadline < date(opening_financial_year + 16, 4, 1):
            return "too_long"
    if min_days and days_left < min_days:
        return "too_long"
    if min_days in (365, 730, 1825, 2555):
        years = min_days // 365
        year = on_date.year + years
        anniversary = date(year, on_date.month, min(on_date.day, monthrange(year, on_date.month)[1]))
        if deadline < anniversary:
            return "too_long"
    risk = OPTIONS[key][2]
    if RISK[risk] > risk_limit:
        return "risk_limit"
    if profile.get("cash_access") == "early" and access != "on_demand":
        return "check_access"
    return "compare"


def goal_guidance(goal, comparison, profile, on_date):
    profile = profile or {}
    willingness = goal.get("risk_tolerance") or profile.get("willingness")
    profile = {**profile, "willingness": willingness,
               "cash_access": goal.get("cash_access") or profile.get("cash_access")}
    deadline = date.fromisoformat(goal["target_date"])
    willingness, capacity = profile.get("willingness"), profile.get("capacity")
    risk_complete = willingness in RISK and capacity in RISK
    risk_limit = min(RISK[willingness], RISK[capacity]) if risk_complete else 0
    age = profile.get("age")
    periods = comparison["periods"]
    if comparison["gap_paise"] <= 0:
        status = "funded" if goal["earmarked_paise"] >= goal["target_paise"] else "on_track"
    else:
        status = "shortfall" if periods else "due"
    options = {}
    for key, (_, _, _, access, _, min_days, _, _) in OPTIONS.items():
        option_status = filter_option(key, access, min_days, on_date, deadline, profile, risk_limit)
        if option_status == "risk_limit" and not risk_complete:
            option_status = "profile_needed"
        options[key] = option_status
    days_left = max(0, (deadline - on_date).days)
    selected = goal.get("instrument_option") or next((key for key, flag in options.items() if flag == "compare"), "savings")
    projections = {key: {"base": compounded_projection(goal, periods, base),
                         "lower": compounded_projection(goal, periods, lower)}
                   for key, (base, lower) in RETURNS.items()}
    return {
        "status": status, "days_left": days_left, "age_at_goal": deadline_age(age, on_date, deadline),
        "risk_limit": next((band for band, level in RISK.items() if level == risk_limit), None) if risk_complete else None,
        "risk_conflict": risk_complete and willingness != capacity,
        "early_access": profile.get("cash_access") == "early",
        "extra_per_period_paise": (max(0, comparison["gap_paise"]) + periods - 1) // periods if periods else None,
        "options": options,
        "selected_option": selected,
        "projections": projections,
    }


def compounded_projection(goal, periods, annual_bps):
    periods_per_year = 52 if goal["cadence"] == "weekly" else 12
    periodic = (1 + Decimal(annual_bps) / 10_000) ** (Decimal(1) / periods_per_year) - 1
    growth = (1 + periodic) ** periods
    annuity = (growth - 1) / periodic if periodic else Decimal(periods)
    balance = Decimal(goal["earmarked_paise"]) * growth
    remaining = max(Decimal(goal["target_paise"]) - balance, Decimal(0))
    projected = int((balance + goal["contribution_paise"] * annuity).quantize(Decimal(1), rounding=ROUND_HALF_UP))
    needed = int((remaining / annuity).quantize(Decimal(1), rounding=ROUND_CEILING)) if annuity else None
    return {"return_bps": annual_bps, "projected_paise": projected, "needed_paise": needed,
            "gap_paise": goal["target_paise"] - projected,
            "extra_paise": max(0, needed - goal["contribution_paise"]) if needed is not None else None}


def compare_portfolio(goal, holdings):
    guidance = goal["guidance"]
    days = guidance["days_left"]
    ceiling = guidance["risk_limit"]
    outside, unknown = [], []
    risk = {"equity": "high", "commodity": "high", "corporate_bond": "medium", "government_bond": "low"}
    fund_risk = {"AMFI-154301": "high", "AMFI-118987": "medium", "AMFI-119091": "medium"}
    if not holdings:
        return {"status": "empty", "outside": [], "unknown": []}
    if not ceiling:
        return {"status": "profile_needed", "outside": [], "unknown": []}
    for holding in holdings:
        value = holding.get("valuation") or {}
        label = holding.get("name") or holding.get("instrument") or "Holding"
        category = holding.get("category")
        band = fund_risk.get(value.get("instrument_id")) if category == "mutual_fund" else risk.get(category)
        is_known_bond = category in BOND_TYPES and value.get("instrument_id") in INSTRUMENTS
        if not band or (value.get("value_paise") is None and not is_known_bond):
            unknown.append(label)
            continue
        due = (holding.get("details", {}).get("maturity_date")
               or INSTRUMENTS.get(value.get("instrument_id"), {}).get("maturity_date"))
        if (RISK[band] > RISK[ceiling] or (days < 3 * 365 and band != "low")
                or (due and due > goal["target_date"]) or guidance["early_access"]):
            outside.append(label)
    return {"status": "review" if outside else "partial" if unknown else "aligned",
            "outside": list(dict.fromkeys(outside)), "unknown": list(dict.fromkeys(unknown))}
