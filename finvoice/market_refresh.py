"""Fetch public end-of-day observations and atomically update the replay anchors."""

import argparse
import asyncio
import csv
import io
import logging
import os
import ssl
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from zipfile import ZipFile
from zoneinfo import ZoneInfo

import certifi

from .market import INSTRUMENTS
from .store import FirestoreStore, LocalStore

INDIA = ZoneInfo("Asia/Kolkata")
AMFI_URL = "https://portal.amfiindia.com/spages/NAVAll.txt"
NSE_URL = "https://archives.nseindia.com/content/cm/BhavCopy_NSE_CM_0_0_0_{day:%Y%m%d}_F_0000.csv.zip"
INDEX_URL = "https://archives.nseindia.com/content/indices/ind_close_all_{day:%d%m%Y}.csv"
MAX_DOWNLOAD = 8_000_000
MARKS_PER_INSTRUMENT = 90
DEFAULT_REFRESH = "23:30"
LOGGER = logging.getLogger(__name__)


def download(url):
    context = ssl.create_default_context(cafile=certifi.where())
    request = Request(url, headers={"User-Agent": "FinVoice demo market-data refresh"})
    with urlopen(request, timeout=12, context=context) as response:
        payload = response.read(MAX_DOWNLOAD + 1)
    if len(payload) > MAX_DOWNLOAD:
        raise ValueError("Market download exceeds the size limit")
    return payload


def price(value):
    amount = Decimal(value)
    if not amount.is_finite() or not 0 < amount < 1_000_000_000:
        raise ValueError("Invalid market price")
    return amount


def price_paise(value):
    return int((price(value) * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def parse_nse(data, requested_date):
    fields = {"OpnPric": "open_paise", "HghPric": "high_paise",
              "LwPric": "low_paise", "ClsPric": "close_paise"}
    marks = {}
    with ZipFile(io.BytesIO(data)) as archive:
        members = [entry for entry in archive.infolist() if entry.filename.lower().endswith(".csv")]
        if len(members) != 1 or members[0].file_size > 4 * MAX_DOWNLOAD:
            raise ValueError("Unexpected NSE archive format")
        with archive.open(members[0]) as file, io.TextIOWrapper(file, encoding="utf-8-sig") as rows:
            reader = csv.DictReader(rows)
            if not {"TradDt", "TckrSymb", "SctySrs", "ISIN", *fields}.issubset(reader.fieldnames or ()):
                raise ValueError("Unexpected NSE columns")
            for row in reader:
                symbol = row["TckrSymb"].strip()
                item = INSTRUMENTS.get(symbol)
                if (not item or (item["category"] != "equity" and item.get("commodity_type") != "etf")
                        or row["ISIN"].strip() != item["isin"]):
                    continue
                if row["TradDt"].strip() != requested_date.isoformat() or row["SctySrs"].strip() != "EQ":
                    continue
                try:
                    mark = {key: price_paise(row[column]) for column, key in fields.items()}
                except (InvalidOperation, ValueError):
                    continue
                if mark["low_paise"] <= min(mark["open_paise"], mark["close_paise"]) <= max(
                    mark["open_paise"], mark["close_paise"]
                ) <= mark["high_paise"]:
                    marks[symbol] = {"date": requested_date.isoformat(), "source": "nse", **mark}
    if not marks:
        raise ValueError("The NSE file contains no matched equity closes")
    return marks


def parse_amfi(data, cutoff):
    marks = {}
    for row in csv.reader(io.StringIO(data.decode("utf-8-sig")), delimiter=";"):
        if len(row) not in (6, 8):
            continue
        symbol = "AMFI-" + row[0].strip()
        item = INSTRUMENTS.get(symbol)
        if not item or item["isin"] != row[1].strip():
            continue
        try:
            day = datetime.strptime(row[-1].strip(), "%d-%b-%Y").date()
            nav = price(row[-2].strip())
            close = price_paise(nav)
        except (InvalidOperation, ValueError):
            continue
        if day <= cutoff and day.isoformat() >= marks.get(symbol, {}).get("date", ""):
            marks[symbol] = {"date": day.isoformat(), "source": "amfi", "nav": format(nav, "f"), "close_paise": close,
                             "open_paise": close, "high_paise": close, "low_paise": close}
    if not marks:
        raise ValueError("The AMFI file contains no matched scheme NAVs")
    return marks


def nse_marks(cutoff):
    for delta in range(7):
        session = cutoff - timedelta(days=delta)
        if session.weekday() >= 5:
            continue
        try:
            return parse_nse(download(NSE_URL.format(day=session)), session)
        except HTTPError as error:
            if error.code != 404:
                raise
    return {}


def index_marks(cutoff, existing):
    days = [cutoff - timedelta(days=offset) for offset in range(28 if len(existing) < 10 else 8)]

    def get_day(day):
        try:
            rows = csv.DictReader(io.StringIO(download(INDEX_URL.format(day=day)).decode("utf-8-sig")))
            for row in rows:
                if row.get("Index Name", "").strip().casefold() == "nifty 50":
                    published = datetime.strptime(row["Index Date"].strip(), "%d-%m-%Y").date()
                    if published == day:
                        close = price_paise(row["Closing Index Value"].strip())
                        return {"date": day.isoformat(), "close_paise": close, "source": "nse_index"}
        except (OSError, ValueError, KeyError, InvalidOperation):
            return None
        return None

    candidates = [day for day in days if day.weekday() < 5 and day.isoformat() not in existing]
    with ThreadPoolExecutor(max_workers=5) as pool:
        return {mark["date"]: mark for mark in pool.map(get_day, candidates) if mark}


def refresh_market(store, current_time=None):
    now = current_time or datetime.now(INDIA)
    as_of = now.date()
    existing_index = store.market_data().get("observations", {}).get("NIFTY-50", {})
    with ThreadPoolExecutor(max_workers=3) as pool:
        jobs = {"nse": pool.submit(nse_marks, as_of),
                "amfi": pool.submit(lambda: parse_amfi(download(AMFI_URL), as_of))}
        index_job = pool.submit(index_marks, as_of, existing_index)
        feeds = {}
        observations = {}
        for source, job in jobs.items():
            try:
                marks = job.result()
                observations.update(marks)
                feeds[source] = {"status": "available" if marks else "no_report",
                                 "as_of": max((mark["date"] for mark in marks.values()), default=None),
                                 "instruments": len(marks)}
            except Exception as error:
                LOGGER.warning("Daily %s data unavailable: %s", source, type(error).__name__)
                feeds[source] = {"status": "unavailable", "as_of": None, "instruments": 0}
        benchmark = index_job.result()

    def publish(state):
        previous = state.get("refresh", {})
        if previous.get("checked_at", "") > now.isoformat():
            return previous
        dates = state.setdefault("observations", {})
        if benchmark:
            rows = dates.setdefault("NIFTY-50", {})
            rows.update(benchmark)
            for day in sorted(rows)[:-MARKS_PER_INSTRUMENT]:
                del rows[day]
        for symbol, mark in observations.items():
            existing = dates.setdefault(symbol, {})
            existing[mark["date"]] = mark
            for day in sorted(existing)[:-MARKS_PER_INSTRUMENT]:
                del existing[day]
        for source, report in feeds.items():
            old = previous.get("feeds", {}).get(source, {})
            # Keep the source's last successfully published date through failures.
            report["last_available"] = max(filter(None, (report["as_of"], old.get("last_available"))), default=None)
        refresh = {"checked_at": now.isoformat(), "feeds": feeds}
        state["refresh"] = refresh
        return refresh

    return store.update_market_data(publish)


def refresh_time():
    configured = time.fromisoformat(os.getenv("FINVOICE_MARKET_REFRESH_TIME", DEFAULT_REFRESH))
    if configured.tzinfo is not None:
        raise ValueError("Market refresh uses an India local time without a timezone suffix")
    return configured


async def scheduled_refresh(store):
    scheduled = refresh_time()
    while True:
        now = datetime.now(INDIA)
        due = datetime.combine(now.date(), scheduled, INDIA)
        if now >= due:
            try:
                state = await asyncio.to_thread(store.market_data)
                checked = state.get("refresh", {}).get("checked_at")
                if not checked or datetime.fromisoformat(checked) < due:
                    await asyncio.to_thread(refresh_market, store, now)
            except Exception:
                LOGGER.exception("Could not update the daily market snapshot")
            due += timedelta(days=1)
        await asyncio.sleep(max(1, (due - datetime.now(INDIA)).total_seconds()))


def main():
    parser = argparse.ArgumentParser(description="Publish the FinVoice market snapshot.")
    parser.parse_args()
    store = (FirestoreStore(os.environ["GOOGLE_CLOUD_PROJECT"]) if os.getenv("FINVOICE_MODE") == "gcp"
             else LocalStore(os.getenv("FINVOICE_DB", "finvoice.sqlite3")))
    result = refresh_market(store)
    for source, feed in result["feeds"].items():
        print(source, feed["status"], feed["last_available"] or "—", feed["instruments"])
    if all(feed["status"] == "unavailable" for feed in result["feeds"].values()):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
