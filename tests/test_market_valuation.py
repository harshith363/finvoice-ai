import io
import unittest
from datetime import date, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile

from finvoice.bond_income import bond_income
from finvoice.bonds import PortfolioPurchase
from finvoice.market import MarketView, holding_history, holding_valuation
from finvoice.market_refresh import INDIA, parse_amfi, parse_nse, refresh_market
from finvoice.mock_orders import OrderTicket, account_view, confirm_order, preview_order
from finvoice.planning import ChangeRejected
from finvoice.store import LocalStore

DAY = date(2026, 12, 3)
RELIANCE_ISIN = "INE002A01018"
EQUITY = {"date": DAY.isoformat(), "source": "nse", "close_paise": 150_000,
          "open_paise": 149_000, "low_paise": 148_000, "high_paise": 151_000}
NAV = {"date": DAY.isoformat(), "source": "amfi", "nav": "35.2774", "close_paise": 3528,
       "open_paise": 3528, "low_paise": 3528, "high_paise": 3528}


class MarketValuationTest(unittest.TestCase):
    def test_bond_receipts_accrual_and_schedule_are_distinct(self):
        holding = {"units": 3, "cost_paise": 299_000, "purchase_date": "2026-02-15",
                   "details": {"coupons_received": "120"}}
        issue = {"face_value": 1000, "coupon_rate": 8, "maturity_date": "2028-12-31", "coupon_frequency": 2}
        result = bond_income(holding, issue, date(2026, 9, 30))
        self.assertEqual(result["next_date"], "2026-12-31")
        self.assertEqual(result["annual_paise"], 24_000)
        self.assertEqual(result["received_paise"], 12_000)
        self.assertEqual(result["scheduled_paise"], 12_000)
        self.assertEqual(result["accrued_paise"], 6000)
        self.assertEqual(result["remaining_paise"], 60_000)
        del issue["maturity_date"]
        missing = bond_income(holding, issue, date(2026, 9, 30))
        self.assertFalse(missing["schedule_available"])
        self.assertIsNone(missing["remaining_paise"])

    def test_fractional_fund_values_use_full_nav_precision(self):
        entry = PortfolioPurchase(instrument="AMFI-118987", units="12.345678",
                                  purchase_date="2026-11-26", total_cost="400")
        view = MarketView({"observations": {entry.instrument: {DAY.isoformat(): NAV}}})
        mark = holding_valuation(entry.holding(), "mutual_fund", DAY, view)
        self.assertEqual((mark["value_paise"], mark["gain_paise"], mark["nav"]), (43_552, 3552, "35.2774"))
        points = holding_history(entry.holding(), "mutual_fund", DAY, view)
        self.assertGreater(len(points), 1)
        self.assertEqual(points[-1]["source"], "amfi")
        self.assertEqual(view.series(entry.instrument)["scenarios"]["baseline"][0]["date"], "2026-12-04")

    def test_paper_repricing_and_history_preserve_fills(self):
        state = {}
        ticket = OrderTicket(side="buy", instrument="RELIANCE", quantity=5)
        preview = preview_order(state, ticket)
        fill = confirm_order(state, preview["id"])
        view = MarketView({"observations": {"RELIANCE": {DAY.isoformat(): EQUITY}}})
        self.assertEqual(view.history("RELIANCE")[-2]["close_paise"], EQUITY["close_paise"])
        self.assertEqual(view.history("RELIANCE")[-1], EQUITY)
        current = account_view(state, view)
        self.assertEqual(current["equity_value_paise"], 750_000)
        self.assertEqual(current["account_value_paise"], fill["cash_paise"] + 750_000)
        self.assertEqual(current["orders"][0]["unit_paise"], fill["unit_paise"])
        historical = account_view(state, view, date(2026, 11, 26))
        self.assertEqual(historical["positions"], [])
        repriced = account_view(state, view, date(2026, 11, 26), reprice_open=True)
        self.assertEqual(repriced["positions"][0]["quantity"], 5)
        self.assertNotEqual(current["equity_value_paise"], repriced["equity_value_paise"])
        stale = preview_order(state, ticket)
        with self.assertRaisesRegex(ChangeRejected, "quote changed"):
            confirm_order(state, stale["id"], view)

    def test_official_feeds_keep_dates_and_scheme_identifiers(self):
        zipped = io.BytesIO()
        with ZipFile(zipped, "w") as archive:
            archive.writestr("data.csv", "TradDt,TckrSymb,SctySrs,ISIN,OpnPric,HghPric,LwPric,ClsPric\n"
                             f"2026-12-03,RELIANCE,EQ,{RELIANCE_ISIN},1490,1510,1480,1500\n"
                             "2026-12-03,INFY,EQ,INCORRECT,1,2,1,2\n")
        nse = parse_nse(zipped.getvalue(), DAY)
        self.assertEqual(nse, {"RELIANCE": EQUITY})
        amfi = parse_amfi(
            b"118987;INF179K01XD8;-;HDFC Corporate Bond Fund;Direct Plan;Growth Option;35.2774;03-Dec-2026\n"
            b"118987;INF179K01XD8;-;HDFC Corporate Bond Fund;40.0000;04-Dec-2026\n", DAY,
        )
        self.assertEqual(amfi, {"AMFI-118987": NAV})

    def test_failed_refresh_retains_last_good_observations(self):
        with TemporaryDirectory() as temporary:
            store = LocalStore(str(Path(temporary) / "state.sqlite"))
            with patch("finvoice.market_refresh.nse_marks", return_value={"RELIANCE": EQUITY}), patch(
                "finvoice.market_refresh.parse_amfi", return_value={"AMFI-118987": NAV},
            ), patch("finvoice.market_refresh.download", return_value=b""):
                refresh_market(store, datetime(2026, 12, 3, 23, 30, tzinfo=INDIA))
            with patch("finvoice.market_refresh.nse_marks", side_effect=OSError), patch(
                "finvoice.market_refresh.download", side_effect=OSError,
            ):
                refresh_market(store, datetime(2026, 12, 4, 23, 30, tzinfo=INDIA))
            state = store.market_data()
            self.assertEqual(state["refresh"]["feeds"]["nse"]["last_available"], DAY.isoformat())
            self.assertEqual(MarketView(state).mark("RELIANCE"), EQUITY)
            self.assertEqual(MarketView(state).mark("AMFI-118987"), NAV)
