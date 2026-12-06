import unittest
from datetime import date
from unittest.mock import patch

from finvoice.demo import DEMO_TOKEN_PREFIX, demo_portfolio, demo_workspace_uid
from finvoice.policy import BUCKETS


class DemoTest(unittest.TestCase):
    def test_seed_covers_the_demo_screens_and_trade_history_matches_holdings(self):
        with patch("finvoice.demo.today", return_value=date(2026, 12, 6)):
            holdings, trades, plan = demo_portfolio()
        self.assertEqual(len(holdings), 5)
        self.assertEqual({holding["category"] for holding in holdings.values()},
                         {"government_bond", "equity", "commodity", "mutual_fund"})
        purchase, sale = trades.values()
        reliance = next(holding for holding in holdings.values() if holding["instrument"] == "RELIANCE")
        self.assertEqual(reliance["units"], purchase["quantity"] - sale["quantity"])
        self.assertEqual(reliance["cost_paise"], purchase["total_paise"] - sale["cost_paise"])
        self.assertTrue(plan["goals"] and plan["profiles"]["current"])
        weights = plan["targets"]["recorded"]["weights"]
        self.assertEqual(set(weights), set(BUCKETS))
        self.assertEqual(sum(weights.values()), 10_000)

    def test_each_demo_token_scopes_to_a_different_workspace(self):
        first = DEMO_TOKEN_PREFIX + "a" * 64
        second = DEMO_TOKEN_PREFIX + "b" * 64
        workspace = demo_workspace_uid("demo", first)
        self.assertEqual(workspace, demo_workspace_uid("demo", first))
        self.assertNotEqual(workspace, demo_workspace_uid("demo", second))
        self.assertNotEqual(workspace, "demo")
        self.assertNotIn(first, workspace)
        self.assertIsNone(demo_workspace_uid("demo", DEMO_TOKEN_PREFIX + "z" * 64))
        self.assertIsNone(demo_workspace_uid("demo", "regular-firebase-token"))
