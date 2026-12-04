import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi.testclient import TestClient

from finvoice.bonds import today
from finvoice.mock_orders import OPENING_CASH_PAISE, OrderTicket, confirm_order, preview_order
from finvoice.planning import ChangeRejected, allocation_report, contribution_periods
from finvoice.policy import BUCKETS, POLICY_VERSION, demo_policy_review, portfolio_review, valuation_snapshot
from finvoice.store import LocalStore


class WorkspaceTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = str(Path(self.tmp.name) / "workspace.sqlite3")
        settings = patch.dict(os.environ, {"FINVOICE_DB": self.db, "FINVOICE_MODE": "local", "FINVOICE_LOCAL_VOICE": "0",
                                           "FINVOICE_MARKET_AUTO_REFRESH": "0"})
        settings.start()
        self.addCleanup(settings.stop)
        from finvoice.api import create_app

        self.app_factory = create_app
        self.client = TestClient(self.app_factory())
        self.addCleanup(self.client.close)

    def test_policy_reports_dated_coverage_and_known_sources(self):
        empty = self.client.get("/api/portfolio-review").json()
        self.assertEqual(empty["policy_version"], POLICY_VERSION)
        self.assertEqual(empty["findings"][0]["status"], "empty")
        demo = demo_policy_review()
        self.assertEqual(demo["findings"][0]["status"], "complete")
        self.assertEqual(demo["findings"][1]["weight_bps"], 10_000)
        self.assertTrue(all(finding["rule"]["url"].startswith("https://www.cfainstitute.org/") for finding in demo["findings"]))
        holding = {"instrument": "unknown", "category": "mutual_fund", "name": "Unpriced Fund",
                   "purchase_date": "2026-11-20", "cost_paise": 10_000, "units": 1}
        partial = portfolio_review(valuation_snapshot([holding], date(2026, 12, 3)))
        self.assertEqual(partial["findings"][0]["status"], "partial")
        self.assertEqual(partial["snapshot"]["excluded"], ["Unpriced Fund"])

    def test_goal_revision_and_comparison_survive_restart(self):
        goal = {"name": "Car", "target_date": (today() + timedelta(days=28)).isoformat(),
                "target_paise": 500_000, "earmarked_paise": 100_000, "contribution_paise": 50_000,
                "cadence": "weekly"}
        comparison = self.client.post("/api/plan/goal-comparison", json=goal).json()
        self.assertEqual(comparison["periods"], 4)
        self.assertEqual(comparison["needed_paise"], 100_000)
        self.assertEqual(comparison["gap_paise"], 200_000)
        saved = self.client.post("/api/plan/goals", json=goal)
        self.assertEqual(saved.status_code, 201)
        key = saved.json()["id"]
        self.assertEqual(self.client.put(f"/api/plan/goals/{key}", json=goal).status_code, 409)
        updated = self.client.put(f"/api/plan/goals/{key}", json={**goal, "revision": 1, "contribution_paise": 100_000})
        self.assertEqual(updated.status_code, 200)
        with TestClient(self.app_factory()) as reloaded:
            stored = reloaded.get("/api/plan").json()["goals"][0]
        self.assertEqual((stored["revision"], stored["comparison"]["gap_paise"]), (2, 0))
        self.assertEqual(contribution_periods(date(2027, 1, 31), date(2027, 2, 28), "monthly"), 1)

    def test_target_alert_reuses_id_and_marks_read(self):
        weights = {bucket: 0 for bucket in (*BUCKETS, "cash")}
        weights.update(equity=500, cash=9500)
        target = {"weights": weights, "band_bps": 500, "scope": "mock"}
        self.assertEqual(self.client.put("/api/plan/targets", json=target).status_code, 200)
        first = self.client.post("/api/plan/allocation", json={}).json()["mock"]
        self.assertEqual({row["drift_bps"] for row in first["alerts"]}, {-500, 500})
        key = first["alerts"][0]["id"]
        self.assertEqual(self.client.post(f"/api/plan/alerts/{key}/read", json={}).status_code, 200)
        after = self.client.post("/api/plan/allocation", json={}).json()["mock"]
        self.assertTrue(next(row for row in after["alerts"] if row["id"] == key)["read"])
        stale = allocation_report({**first["snapshot"], "stale": True}, first["target"])
        self.assertFalse(any(row["breached"] for row in stale["rows"]))

    def test_mock_fills_are_retry_safe_and_recorded_holdings_are_isolated(self):
        def order(side, quantity):
            draft = self.client.post("/api/mock-orders/previews", json={
                "side": side, "instrument": "RELIANCE", "quantity": quantity,
            })
            self.assertEqual(draft.status_code, 201, draft.text)
            path = f"/api/mock-orders/{draft.json()['id']}/confirm"
            filled = self.client.post(path, json={})
            self.assertEqual(filled.status_code, 200, filled.text)
            self.assertEqual(self.client.post(path, json={}).json(), filled.json())
            return filled.json()

        first = order("buy", 3)
        second = order("buy", 2)
        partial = order("sell", 4)
        final = order("sell", 1)
        self.assertEqual(partial["position_quantity"], 1)
        self.assertEqual(final["position_quantity"], 0)
        self.assertEqual(final["cash_paise"], OPENING_CASH_PAISE - sum(item["fee_paise"] for item in (first, second, partial, final)))
        self.assertEqual(partial["realized_paise"] + final["realized_paise"], -400)
        with TestClient(self.app_factory()) as reloaded:
            self.assertEqual(reloaded.get("/api/holdings").json(), [])
            self.assertEqual(len(reloaded.get("/api/mock-orders").json()["orders"]), 4)

    def test_concurrent_sales_and_account_isolation(self):
        store = LocalStore(self.db)

        def preview(uid, side, quantity):
            return store.update_workspace(uid, "mock", lambda state: preview_order(
                state, OrderTicket(side=side, instrument="RELIANCE", quantity=quantity),
            ))["id"]

        def confirm(uid, key):
            return store.update_workspace(uid, "mock", lambda state: confirm_order(state, key))

        buy = preview("first", "buy", 2)
        with self.assertRaises(ChangeRejected):
            confirm("second", buy)
        confirm("first", buy)
        tickets = [preview("first", "sell", 2) for _ in range(2)]
        with ThreadPoolExecutor(2) as pool:
            jobs = [pool.submit(confirm, "first", key) for key in tickets]
        self.assertEqual({job.result()["status"] for job in jobs}, {"filled", "rejected"})
        self.assertEqual(store.workspace("second", "mock"), {})

    def test_expired_order_preserves_cash_and_holdings(self):
        with patch("finvoice.mock_orders.time", return_value=1_000):
            preview = self.client.post("/api/mock-orders/previews", json={
                "side": "buy", "instrument": "RELIANCE", "quantity": 1,
            }).json()
        with patch("finvoice.mock_orders.time", return_value=1_301):
            response = self.client.post(f"/api/mock-orders/{preview['id']}/confirm", json={})
        self.assertEqual(response.status_code, 422)
        account = self.client.get("/api/mock-orders").json()
        self.assertEqual((account["cash_paise"], account["positions"], account["orders"]), (OPENING_CASH_PAISE, [], []))

    def test_recorded_purchase_preview_and_confirmation(self):
        catalogue = self.client.get("/api/market").json()["instruments"]
        instrument = next(item for item in catalogue if item["category"] == "government_bond")["id"]
        draft = {"instrument": instrument, "units": 1, "purchase_date": "2026-11-25", "total_cost": "1000"}
        initial = self.client.post("/api/drafts", json=draft)
        self.assertEqual(initial.status_code, 201, initial.text)
        revised = self.client.post("/api/drafts", json={**draft, "units": 2, "total_cost": "2000"}).json()
        path = f"/api/drafts/{revised['id']}/confirm"
        holding = self.client.post(path, json={}).json()
        self.assertEqual(holding["cost_paise"], 200_000)
        self.assertEqual(self.client.post(path, json={}).json()["id"], holding["id"])
        with TestClient(self.app_factory()) as reloaded:
            self.assertEqual(len(reloaded.get("/api/holdings").json()), 1)


if __name__ == "__main__":
    unittest.main()
