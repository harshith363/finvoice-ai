import unittest
from unittest.mock import AsyncMock

from finvoice.analysis import requests_market_briefing
from finvoice.cloud import GoogleCloud


class VoiceBriefingTest(unittest.IsolatedAsyncioTestCase):
    def test_market_status_and_short_index_requests_open_briefing(self):
        for transcript in ("What’s the market status today?", "Nifty 50 today?", "Nifty 10 words. 10 nahi, 25 words."):
            with self.subTest(transcript=transcript):
                self.assertTrue(requests_market_briefing(transcript))
        for transcript in ("Headlines only, please", "I bought a Nifty 50 fund", "Should I buy Nifty 50 today?", "What?"):
            with self.subTest(transcript=transcript):
                self.assertFalse(requests_market_briefing(transcript))

    async def test_chart_is_published_before_headlines_are_ready(self):
        socket = AsyncMock()
        cloud = GoogleCloud("unused", "unused")
        benchmark = [{"date": "2026-12-03", "value_paise": 2564850}]

        async def briefing(period, language, publish):
            snapshot = {"intent": "market_briefing", "benchmark": benchmark, "portfolio": {},
                        "portfolio_news": {"status": "none", "items": []}}
            await publish({**snapshot, "news": {"status": "loading", "items": []}})
            event = socket.send_json.await_args.args[0]
            self.assertEqual((event["type"], event["id"], event["benchmark"]), ("analysis", 1, benchmark))
            return {**snapshot, "news": {"status": "ready", "items": [{"text": "Market headline"}]}}

        result = await cloud.live_analysis(socket, 1, "market_briefing", "week", "en-IN", None, get_briefing=briefing)
        events = [call.args[0] for call in socket.send_json.await_args_list if call.args[0]["type"] == "analysis"]
        self.assertEqual([(event["id"], event["news"]["status"]) for event in events], [(1, "loading"), (1, "ready")])
        self.assertEqual(result["news"], ["Market headline"])
