import asyncio
import unittest
from contextlib import asynccontextmanager
from datetime import date
from types import SimpleNamespace
from unittest.mock import AsyncMock

from finvoice.cloud import GoogleCloud, ticket_close
from finvoice.market import INSTRUMENTS, MarketView


class TicketCloseTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.cutoff = date(2026, 12, 6)
        self.fund = next(key for key, item in INSTRUMENTS.items() if item["category"] == "mutual_fund")
        self.bond = next(key for key, item in INSTRUMENTS.items() if item["category"] == "government_bond")
        self.market = MarketView({"observations": {
            "RELIANCE": {
                "2026-12-04": {"source": "nse", "close_paise": 144725},
                "2026-12-05": {"source": "simulation", "close_paise": 150000},
                "2026-12-07": {"source": "nse", "close_paise": 160000},
            },
            self.fund: {"2026-12-03": {"source": "amfi", "nav": "82.0456", "close_paise": 8205}},
        }})
        self.get_close = AsyncMock(side_effect=lambda instrument: self.market.published_close(instrument, self.cutoff))

    async def test_uses_latest_published_price_and_preserves_nav_precision(self):
        trade = await ticket_close({}, {}, "RELIANCE", self.get_close)
        self.assertEqual((trade["ticket"], trade["date"], trade["source"], trade["unit_price_inr"]),
                         ("trade", "2026-12-04", "nse", "1447.25"))
        purchase = await ticket_close({}, {"instrument": self.fund}, None, self.get_close)
        self.assertEqual((purchase["ticket"], purchase["source"], purchase["unit_price_inr"]),
                         ("purchase", "amfi", "82.0456"))

    async def test_unavailable_or_different_instruments_leave_ticket_unchanged(self):
        draft = {"instrument": self.bond, "total_cost": "2000"}
        self.assertEqual((await ticket_close({}, draft, None, self.get_close))["status"], "no_published_close")
        self.assertEqual((await ticket_close({"instrument": "RELIANCE"}, draft, None, self.get_close))["status"],
                         "different_instrument")
        self.assertEqual((await ticket_close({}, {}, None, self.get_close))["status"], "choose_instrument")
        self.assertEqual(draft["total_cost"], "2000")

    async def quote_events(self, draft, trade_instrument=None):
        try:
            from google.genai import types
        except ImportError:
            self.skipTest("Install requirements-gcp.txt to test the Gemini Live tool loop.")

        async def receive():
            yield types.LiveServerMessage(tool_call=types.LiveServerToolCall(function_calls=[
                types.FunctionCall(id="quote", name="quote_ticket_close", args={}),
            ]))

        @asynccontextmanager
        async def connect(**kwargs):
            yield SimpleNamespace(receive=receive, send_tool_response=AsyncMock())

        async def wait_for_audio():
            await asyncio.Future()

        socket = SimpleNamespace(send_json=AsyncMock(), receive=wait_for_audio)
        cloud = GoogleCloud("unused", "unused")
        cloud.live_client = SimpleNamespace(aio=SimpleNamespace(live=SimpleNamespace(connect=connect)))
        await cloud.live_voice(socket, draft, True, None, None, None, None, None, self.get_close, trade_instrument)
        return [call.args[0] for call in socket.send_json.await_args_list]

    async def test_live_quote_fills_purchase_or_trade_without_confirmation(self):
        purchase = await self.quote_events({"instrument": "RELIANCE", "total_cost": "9500"})
        fields = next(event["fields"] for event in purchase if event["type"] == "fields")
        self.assertEqual((fields["unit_price"], fields["total_cost"]), ("1447.25", ""))
        trade = await self.quote_events({}, "RELIANCE")
        update = next(event for event in trade if event["type"] == "workspace")
        self.assertEqual((update["workflow"], update["fields"], update["closing_price"]),
                         ("trade", {"instrument": "RELIANCE"}, "1447.25"))
        missing = await self.quote_events({"instrument": self.bond, "total_cost": "2000"})
        self.assertTrue(all(event["type"] not in ("fields", "workspace") for event in missing))
