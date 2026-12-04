import unittest
from datetime import date

from pydantic import ValidationError

from finvoice.plan_options import compare_portfolio, compounded_projection, instrument_catalogue
from finvoice.planning import Profile, plan_goal

ON_DATE = date(2026, 12, 4)


class PlanOptionsTest(unittest.TestCase):
    def guidance(self, profile, deadline):
        return plan_goal({
            "target_date": deadline, "target_paise": 100_000, "earmarked_paise": 5000,
            "contribution_paise": 100, "cadence": "monthly",
        }, profile, ON_DATE)["guidance"]

    def test_lower_of_willingness_and_capacity_sets_risk_limit(self):
        guidance = self.guidance({"age": 34, "willingness": "high", "capacity": "low"}, "2036-12-04")
        self.assertEqual(guidance["risk_limit"], "low")
        self.assertTrue(guidance["risk_conflict"])
        self.assertEqual(guidance["age_at_goal"], 44)
        self.assertEqual(guidance["options"]["index"], "risk_limit")
        self.assertGreater(guidance["extra_per_period_paise"], 0)

    def test_age_checks_eligibility_without_overriding_risk_limit(self):
        profile = {"age": 60, "willingness": "high", "capacity": "high"}
        older = self.guidance(profile, "2034-12-04")
        younger = self.guidance({**profile, "age": 38}, "2034-12-04")
        self.assertEqual(older["risk_limit"], younger["risk_limit"])
        self.assertEqual(older["options"]["scss"], "compare")
        self.assertEqual(younger["options"]["scss"], "check_age")
        self.assertEqual(older["options"]["index"], "compare")

    def test_short_goal_and_early_access_are_flagged(self):
        guidance = self.guidance({"willingness": "medium", "capacity": "medium", "cash_access": "early"}, "2027-04-04")
        self.assertEqual(guidance["options"]["savings"], "compare")
        self.assertEqual(guidance["options"]["post_td"], "too_long")
        self.assertEqual(guidance["options"]["tbill"], "check_access")
        self.assertEqual(guidance["options"]["ppf"], "too_long")

    def test_legacy_profile_is_provisional_and_age_validation_is_strict(self):
        guidance = self.guidance({}, "2036-12-04")
        self.assertIsNone(guidance["risk_limit"])
        self.assertEqual(guidance["options"]["index"], "profile_needed")
        self.assertEqual(guidance["options"]["tbill"], "compare")
        self.assertIsNone(Profile(horizon="Retirement").age)
        with self.assertRaises(ValidationError):
            Profile(age="40")
        with self.assertRaises(ValidationError):
            Profile(age=17)
        self.assertEqual({row["group"] for row in instrument_catalogue()}, {"bank", "government", "post", "fund"})

    def test_projections_compound_and_keep_zero_growth_as_a_comparison(self):
        goal = {"cadence": "monthly", "target_paise": 100_000, "earmarked_paise": 10_000, "contribution_paise": 1000}
        base = compounded_projection(goal, 12, 0)
        fund = compounded_projection(goal, 12, 1000)
        low = compounded_projection(goal, 12, -700)
        self.assertEqual(base["projected_paise"], 22_000)
        self.assertGreater(fund["projected_paise"], base["projected_paise"])
        self.assertLess(fund["needed_paise"], base["needed_paise"])
        self.assertLess(low["projected_paise"], base["projected_paise"])

    def test_alignment_checks_risk_maturity_and_unpriced_holdings(self):
        goal = {"target_date": "2031-12-03", "guidance": {"days_left": 1825, "risk_limit": "low", "early_access": False}}
        report = compare_portfolio(goal, [
            {"category": "equity", "name": "Equity", "valuation": {"value_paise": 100}},
            {"category": "government_bond", "name": "Long bond", "details": {"maturity_date": "2032-11-12"},
             "valuation": {"value_paise": 100}},
            {"category": "mutual_fund", "name": "Unknown fund", "valuation": {}},
        ])
        self.assertEqual(report, {"status": "review", "outside": ["Equity", "Long bond"], "unknown": ["Unknown fund"]})
