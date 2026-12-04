import os
import unittest
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

from finvoice.api import create_app
from finvoice.bonds import today


class TradeTest(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, {"FINVOICE_MODE": "local", "FINVOICE_LOCAL_VOICE": "0",
                                                "FINVOICE_MARKET_AUTO_REFRESH": "0",
                                                "FINVOICE_DB": str(Path(directory) / "trade.sqlite")}))
        self.client = self.enterContext(TestClient(create_app()))
        self.day = (today() - timedelta(days=2)).isoformat()

    def record(self, side, instrument, quantity, total, key=None, **fields):
        return self.client.put(f"/api/trade/{key or uuid4()}", json={
            "side": side, "instrument": instrument, "trade_date": self.day,
            "quantity": quantity, "total_amount": total, **fields,
        })

    def test_trade_updates_existing_holdings_and_retries_are_idempotent(self):
        draft = self.client.post("/api/drafts", json={"instrument": "RELIANCE", "units": 4,
                                 "purchase_date": (today() - timedelta(days=3)).isoformat(), "total_cost": 200})
        self.assertEqual(draft.status_code, 201, draft.text)
        original = draft.json()["id"]
        self.assertEqual(self.client.post(f"/api/drafts/{original}/confirm").status_code, 200)
        key = uuid4()
        buy = self.record("buy", "RELIANCE", 3, 180, key)
        self.assertEqual(buy.status_code, 200, buy.text)
        self.assertEqual(self.record("buy", "RELIANCE", 3, 180, key).json(), buy.json())
        self.assertEqual(self.record("buy", "RELIANCE", 4, 180, key).status_code, 409)

        sale = self.record("sell", "RELIANCE", 5, 300)
        self.assertEqual(sale.status_code, 200, sale.text)
        self.assertEqual(sale.json()["realized_paise"], 4000)
        holdings = self.client.get("/api/holdings").json()
        self.assertEqual([(holding["units"], holding["cost_paise"]) for holding in holdings], [(2, 12000)])
        self.assertEqual(self.record("sell", "RELIANCE", 3, 200).status_code, 422)
        self.assertEqual(len(self.client.get("/api/trade").json()), 2)
        self.assertEqual(self.client.get("/api/holdings").json(), holdings)

    def test_etf_and_fractional_commodity_are_distinct_holdings(self):
        etf = self.record("buy", "GOLDBEES", 4, 500)
        self.assertEqual(etf.status_code, 200, etf.text)
        physical = self.record("buy", "MCX-GOLD", "2.5", 4000, quantity_unit="g")
        self.assertEqual(physical.status_code, 200, physical.text)
        self.assertEqual(self.record("sell", "MCX-GOLD", "0.5", 1200, quantity_unit="g").status_code, 200)
        self.assertEqual(self.record("buy", "GOLDBEES", "0.5", 40).status_code, 422)
        holdings = {holding["instrument"]: holding for holding in self.client.get("/api/holdings").json()}
        self.assertEqual((holdings["GOLDBEES"]["commodity_type"], holdings["GOLDBEES"]["units"]), ("etf", 4))
        self.assertEqual((holdings["MCX-GOLD"]["commodity_type"], holdings["MCX-GOLD"]["units"]), ("physical", 2))

    def test_bond_shows_coupon_income_and_has_no_price_history(self):
        buy = self.record("buy", "IN0020220037", 10, 990)
        self.assertEqual(buy.status_code, 200, buy.text)
        holding, = self.client.get("/api/holdings").json()
        self.assertNotIn("value_paise", holding["valuation"])
        self.assertEqual(holding["income"]["coupon_rate"], 7.38)
        self.assertEqual(holding["income"]["annual_paise"], 7380)
        self.assertEqual(self.client.get(f'/api/holdings/{holding["id"]}/history').json(), [])
        self.assertEqual(self.client.get("/api/market/IN0020220037").json()["history"], [])
        snapshot = self.client.post("/api/plan/allocation").json()["recorded"]["snapshot"]
        self.assertEqual(snapshot["basis"], "Bond purchase costs")
        self.assertEqual(snapshot["values"]["government_bond"], 99000)
