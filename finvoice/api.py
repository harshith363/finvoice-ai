import asyncio
import binascii
import logging
import os
from base64 import b64decode
from contextlib import asynccontextmanager, suppress
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from secrets import token_hex
from time import time
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import Depends, FastAPI, Header, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ValidationError
from starlette.concurrency import run_in_threadpool

from .analysis import holdings_news_subjects, instrument_snapshot, portfolio_snapshot
from .bond_income import bond_income
from .bonds import (ASSET_CATEGORIES, LANGUAGES, PORTFOLIO_CATALOG,
                    BondPurchase, DetailValues, PortfolioPurchase, today, validate_purchase)
from .cloud import GoogleCloud, VOICE_FIELDS, safe_trade_instrument, safe_voice_draft, voice_field_limit
from .demo import DEMO_DURATION_SECONDS, DEMO_TOKEN_PREFIX, demo_portfolio, demo_workspace_uid
from .localization import ENGLISH, TRANSLATABLE_DETAILS, translatable_text, uses_latin_script
from .market import (BOND_TYPES, HISTORY_START, INSTRUMENTS, PROVENANCE, PUBLIC_INSTRUMENTS,
                     MarketView, holding_history, holding_valuation, market_id)
from .market_refresh import scheduled_refresh
from .mock_orders import ELIGIBLE, OrderTicket, account_view, confirm_order, mock_snapshot, preview_order
from .plan_options import compare_portfolio, instrument_catalogue
from .planning import (ChangeRejected, Goal, Profile, RevisionConflict, Target, allocation_report,
                       plan_goal, save_version, update_alerts)
from .policy import BUCKETS, portfolio_review, valuation_snapshot
from .portfolio_details import (ASSET_TYPES, COMMODITY_DETAILS, COMMODITY_UNITS, COMMON_DETAILS,
                                DETAIL_FIELDS, IDENTIFIER_HELP, detail_schema, validate_details)
from .store import DraftUnavailable, FirestoreStore, LocalStore
from .trades import TradeTicket, apply_trade


class VoiceTurn(BaseModel):
    language: str
    audio: str = Field(max_length=1_280_000)
    draft: dict[str, str] = Field(default_factory=dict)
    last_reply: str = Field(default="", max_length=600)


class VoiceSession(BaseModel):
    token: str = Field(max_length=4096)
    draft: dict[str, str] = Field(default_factory=dict, max_length=len(VOICE_FIELDS))
    show_transcript: bool | None = None
    trade_instrument: str | None = Field(default=None, max_length=32)


def holding_category(holding):
    return holding.get("category") or ASSET_CATEGORIES[holding["instrument"]]


def valid_record_key(key):
    return 16 <= len(key) <= 32 and key.isascii() and key.isalnum()


def local_voice_request(socket):
    if not socket.client or socket.client.host not in {"127.0.0.1", "::1"}:
        return False
    host = socket.headers.get("host", "")
    origin = socket.headers.get("origin")
    return urlsplit(f"//{host}").hostname in {"localhost", "127.0.0.1", "::1"} and (
        not origin or urlsplit(origin).netloc == host
    )


def create_app():
    mode = os.getenv("FINVOICE_MODE", "local")
    if mode not in {"local", "gcp"}:
        raise ValueError("FINVOICE_MODE must be local or gcp")
    cloud = None
    firebase_key = None
    demo_uid = None
    if mode == "gcp":
        import firebase_admin
        from firebase_admin import auth

        project = os.environ["GOOGLE_CLOUD_PROJECT"]
        demo_uid = os.getenv("FINVOICE_DEMO_UID")
        firebase_key = os.environ["FIREBASE_WEB_API_KEY"]
        resource = os.environ["FINVOICE_AGENT_RESOURCE"]
        firebase_app = firebase_admin.initialize_app(options={"projectId": project})
        store = FirestoreStore(project)
        cloud = GoogleCloud(project, os.getenv("FINVOICE_LIVE_REGION", "asia-south1"),
                            resource.split("/")[3], resource)
    else:
        store = LocalStore(os.getenv("FINVOICE_DB", "finvoice.sqlite3"))
        if os.getenv("FINVOICE_LOCAL_VOICE") == "1":
            cloud = GoogleCloud(os.environ["GOOGLE_CLOUD_PROJECT"], os.getenv("FINVOICE_LIVE_REGION", "asia-south1"))

    @asynccontextmanager
    async def lifespan(_app):
        task = None
        if mode == "local" and os.getenv("FINVOICE_MARKET_AUTO_REFRESH", "1") == "1":
            task = asyncio.create_task(scheduled_refresh(store))
        try:
            yield
        finally:
            if task:
                task.cancel()
                with suppress(asyncio.CancelledError):
                    await task

    app = FastAPI(title="FinVoice · Portfolio", lifespan=lifespan)

    async def english_text(fields):
        prose = {key: value for key, value in fields.items()
                 if key in TRANSLATABLE_DETAILS | {"name"} and value.strip()}
        if cloud and prose:
            try:
                translated = await cloud.translate_text(prose, ENGLISH)
                for key, value in zip(prose, translated, strict=True):
                    if len(value) > voice_field_limit(key) or not uses_latin_script(value):
                        raise ValueError("Invalid English text")
                    fields[key] = value
            except Exception as error:
                logging.getLogger(__name__).warning("English text conversion failed: %s", type(error).__name__)
                raise HTTPException(502, "Couldn’t convert the text to English. Check the text and try again.") from None
        if any(not uses_latin_script(value) for value in fields.values()):
            raise HTTPException(422, "Use English for names and text, and keep identifiers in their original Latin format.")
        return fields

    async def localized_holdings(holdings, language):
        if language not in LANGUAGES:
            return holdings
        localized = []
        for start in range(0, len(holdings), 20):
            batch = holdings[start:start + 20]
            fields = [
                (index, key, value)
                for index, holding in enumerate(batch)
                for key, value in translatable_text(holding).items()
                if language != ENGLISH or not uses_latin_script(value)
            ]
            if not fields:
                localized.extend(batch)
                continue
            try:
                values = await cloud.translate_text(
                    {f"{index}_{key}": value for index, key, value in fields}, language,
                ) if cloud else []
            except Exception as error:
                logging.getLogger(__name__).warning("Display translation failed: %s", type(error).__name__)
                values = []
            displays = [{} for _ in batch]
            for (index, key, _), value in zip(fields, values):
                if language != ENGLISH or uses_latin_script(value):
                    displays[index][key] = value
            pending = {index for index, key, _ in fields if key not in displays[index]}
            for index, (holding, display) in enumerate(zip(batch, displays, strict=True)):
                if display:
                    holding = {**holding, "display": display}
                if index in pending:
                    holding = {**holding, "display_unavailable": True}
                localized.append(holding)
        return localized

    def get_market():
        return MarketView(store.market_data())

    def valued_holding(holding, market):
        category = holding_category(holding)
        day = today()
        value = holding_valuation(holding, category, day, market)
        result = {**holding, "category": category, "valuation": value}
        if category in BOND_TYPES:
            instrument = INSTRUMENTS.get(market_id(holding, category), {})
            result["income"] = bond_income(holding, instrument, day)
        return result

    def portfolio_report(holdings, period, market):
        report = portfolio_snapshot(holdings, today(), period, market)
        bonds = [holding for holding in holdings if holding_category(holding) in BOND_TYPES]
        report["bond_holdings"] = len(bonds)
        report["bond_income"] = [
            {"instrument": holding.get("instrument") or holding.get("name"), "name": holding.get("name"),
             **valued_holding(holding, market)["income"]} for holding in bonds[:20]
        ]
        return report

    def current_user(authorization: str = Header(default="")):
        if mode == "local":
            return "local-demo"
        scheme, _, token = authorization.partition(" ")
        if scheme.lower() != "bearer" or not token:
            raise HTTPException(401, "Sign in to access your portfolio.")
        if demo_uid and (uid := demo_workspace_uid(demo_uid, token)):
            if store.active_demo(uid):
                return uid
            raise HTTPException(401, "Your demo session expired. Open the demo again.")
        try:
            return auth.verify_id_token(token, app=firebase_app)["uid"]
        except (ValueError, auth.InvalidIdTokenError):
            raise HTTPException(401, "Sign in again to access your portfolio.") from None

    def review_for(uid):
        plan = store.workspace(uid, "plan")
        snapshot = valuation_snapshot(store.holdings(uid), today(), get_market())
        return portfolio_review(snapshot, plan.get("profiles", {}).get("current"),
                                bool(plan.get("goals")), bool(plan.get("targets", {}).get("recorded")))

    def allocation_for(uid):
        market = get_market()
        recorded = valuation_snapshot(store.holdings(uid), today(), market)
        mock = mock_snapshot(store.workspace(uid, "mock"), market)

        def refresh(state):
            targets = state.get("targets", {})
            reports = {scope: allocation_report(snapshot, targets.get(scope))
                       for scope, snapshot in (("recorded", recorded), ("mock", mock))}
            for report in reports.values():
                report["alerts"] = update_alerts(state, report)
            return reports

        return store.update_workspace(uid, "plan", refresh)

    def change(uid, kind, update):
        try:
            return store.update_workspace(uid, kind, update)
        except RevisionConflict as error:
            raise HTTPException(409, str(error)) from None
        except ChangeRejected as error:
            raise HTTPException(422, str(error)) from None

    @app.get("/api/portfolio-review")
    def portfolio_policy_review(uid=Depends(current_user)):
        return review_for(uid)

    @app.get("/api/plan")
    def get_plan(uid=Depends(current_user)):
        state = store.workspace(uid, "plan")
        on_date = today()
        profile = state.get("profiles", {}).get("current")
        market = get_market()
        holdings = [valued_holding(holding, market) for holding in store.holdings(uid)]
        goals = []
        for goal in state.get("goals", {}).values():
            result = plan_goal(goal, profile, on_date)
            result["alignment"] = compare_portfolio(result, holdings)
            goals.append(result)
        return {"profile": profile, "buckets": BUCKETS, "instruments": instrument_catalogue(),
                "goals": goals}

    @app.post("/api/plan/goal-comparison")
    def compare_goal(goal: Goal, uid=Depends(current_user)):
        profile = store.workspace(uid, "plan").get("profiles", {}).get("current")
        preview = plan_goal(goal.model_dump(mode="json"), profile, today())
        return {**preview["comparison"], "guidance": preview["guidance"]}

    @app.post("/api/plan/goals", status_code=201)
    def create_goal(goal: Goal, uid=Depends(current_user)):
        return change(uid, "plan", lambda state: save_version(state, "goals", None, goal))

    @app.put("/api/plan/goals/{key}")
    def edit_goal(key: str, goal: Goal, uid=Depends(current_user)):
        def edit(state):
            if key not in state.get("goals", {}):
                raise HTTPException(404, "This goal is unavailable.")
            return save_version(state, "goals", key, goal)

        return change(uid, "plan", edit)

    @app.put("/api/plan/profile")
    def edit_profile(profile: Profile, uid=Depends(current_user)):
        return change(uid, "plan", lambda state: save_version(state, "profiles", "current", profile))

    @app.put("/api/plan/targets")
    def edit_target(target: Target, uid=Depends(current_user)):
        return change(uid, "plan", lambda state: save_version(state, "targets", target.scope, target))

    @app.post("/api/plan/allocation")
    def refresh_allocation(uid=Depends(current_user)):
        return allocation_for(uid)

    @app.post("/api/plan/alerts/{key}/read")
    def read_alert(key: str, uid=Depends(current_user)):
        def acknowledge(state):
            for scoped in state.get("alerts", {}).values():
                for alert in scoped.values():
                    if alert["id"] == key:
                        alert["read"] = True
                        return alert
            raise HTTPException(404, "This alert is unavailable.")

        return change(uid, "plan", acknowledge)

    @app.get("/api/mock-orders")
    def mock_account(as_of: date | None = None, reprice_open: bool = False, uid=Depends(current_user)):
        if as_of and not HISTORY_START <= as_of <= today():
            raise HTTPException(422, "Choose a replay date inside the available history.")
        return {**account_view(store.workspace(uid, "mock"), get_market(), as_of, reprice_open), "instruments": [
            {"id": symbol, "name": INSTRUMENTS[symbol]["name"]} for symbol in ELIGIBLE]}

    @app.post("/api/mock-orders/previews", status_code=201)
    def mock_preview(ticket: OrderTicket, uid=Depends(current_user)):
        market = get_market()
        return change(uid, "mock", lambda state: preview_order(state, ticket, market))

    @app.post("/api/mock-orders/{key}/confirm")
    def mock_confirm(key: str, uid=Depends(current_user)):
        market = get_market()
        return change(uid, "mock", lambda state: confirm_order(state, key, market))

    @app.get("/api/trade")
    def trade_history(uid=Depends(current_user)):
        return store.trades(uid)

    @app.put("/api/trade/{trade_id}")
    def save_trade(trade_id: UUID, ticket: TradeTicket, uid=Depends(current_user)):
        key = trade_id.hex
        try:
            trade = store.record_trade(uid, key, lambda holdings: apply_trade(key, ticket, holdings))
        except ChangeRejected as error:
            raise HTTPException(422, str(error)) from None
        if (trade["side"], trade["instrument"], Decimal(str(trade["quantity"])), trade["trade_date"],
                trade["total_paise"], trade["quantity_unit"], Decimal(trade["face_value"]) if trade["face_value"] else None) != (
                ticket.side, ticket.instrument, ticket.quantity, ticket.trade_date.isoformat(),
                int(ticket.total_amount * 100), ticket.quantity_unit, ticket.face_value):
            raise HTTPException(409, "This trade was already recorded with different details.")
        return trade

    @app.get("/api/config")
    def config():
        return {"mode": mode, "voice": cloud is not None, "firebase_key": firebase_key, "demo_available": bool(demo_uid),
                "catalog": PORTFOLIO_CATALOG, "categories": ASSET_CATEGORIES, "languages": LANGUAGES,
                "purchase_instruments": PUBLIC_INSTRUMENTS,
                "asset_types": ASSET_TYPES, "commodity_units": COMMODITY_UNITS,
                "detail_schema": detail_schema(), "identifier_help": IDENTIFIER_HELP,
                "detail_fields": {key: list(fields) for key, fields in DETAIL_FIELDS.items()},
                "commodity_details": {key: list(fields) for key, fields in COMMODITY_DETAILS.items()},
                "common_details": list(COMMON_DETAILS)}

    @app.post("/api/demo/session", status_code=201)
    def start_demo_session():
        if not demo_uid:
            raise HTTPException(404, "The demo is unavailable.")
        token = DEMO_TOKEN_PREFIX + token_hex(32)
        expires_at = int(time()) + DEMO_DURATION_SECONDS
        store.seed_demo(demo_workspace_uid(demo_uid, token), demo_portfolio, expires_at)
        return JSONResponse({"token": token, "expires_at": expires_at}, status_code=201,
                            headers={"Cache-Control": "no-store"})

    @app.get("/api/holdings")
    async def holdings(uid=Depends(current_user), x_finvoice_language: str = Header(default="")):
        saved = await run_in_threadpool(store.holdings, uid)
        market = await run_in_threadpool(get_market)
        return await localized_holdings(
            [valued_holding(holding, market) for holding in saved], x_finvoice_language,
        )

    @app.get("/api/holdings/{key}/history")
    def get_holding_history(key: str, uid=Depends(current_user)):
        holding = next((item for item in store.holdings(uid) if item["id"] == key), None)
        if holding is None:
            raise HTTPException(404, "This holding is unavailable.")
        return holding_history(holding, holding_category(holding), today(), get_market())

    @app.get("/api/market")
    def market_catalogue(_uid=Depends(current_user)):
        return {"metadata": {**PROVENANCE, "refresh": get_market().refresh}, "instruments": PUBLIC_INSTRUMENTS}

    @app.get("/api/market/dataset")
    def market_dataset(_uid=Depends(current_user)):
        market = get_market()
        return JSONResponse(
            {"metadata": {**PROVENANCE, "refresh": market.refresh}, "instruments": PUBLIC_INSTRUMENTS,
             "series": {symbol: market.series(symbol) for symbol in INSTRUMENTS}},
            headers={"Content-Disposition": 'attachment; filename="finvoice-demo-market.json"'},
        )

    async def get_briefing(uid, period, language, publish=None):
        holdings = await run_in_threadpool(store.holdings, uid)
        market = await run_in_threadpool(get_market)
        portfolio = await run_in_threadpool(portfolio_report, holdings, period, market)
        subjects = holdings_news_subjects(holdings)
        result = {"intent": "market_briefing", "period": period, "portfolio": portfolio,
                  "benchmark": market.benchmark()[-25:]}

        def feed(status):
            return {"status": status, "items": [], "queries": []}

        async def headlines(topics=None):
            status = "none" if topics == [] else "unavailable"
            if cloud and status != "none":
                try:
                    return await cloud.market_news(language, topics or ())
                except Exception as error:
                    logging.getLogger(__name__).warning("Briefing headlines unavailable: %s", type(error).__name__)
            return feed(status)

        if publish and cloud:
            await publish({**result, "news": feed("loading"),
                           "portfolio_news": feed("loading" if subjects else "none")})
        news, portfolio_news = await asyncio.gather(headlines(), headlines(subjects))
        return {**result, "news": news, "portfolio_news": portfolio_news}

    @app.get("/api/market/briefing")
    async def market_briefing(uid=Depends(current_user), x_finvoice_language: str = Header(default=ENGLISH)):
        return await get_briefing(uid, "week", x_finvoice_language)

    @app.get("/api/market/{instrument_id}")
    def market_series(instrument_id: str, _uid=Depends(current_user)):
        if instrument_id not in INSTRUMENTS:
            raise HTTPException(404, "This market instrument is unavailable.")
        return get_market().series(instrument_id)

    @app.patch("/api/holdings/{key}/details")
    async def edit_details(key: str, changes: DetailValues, uid=Depends(current_user),
                           x_finvoice_language: str = Header(default="")):
        if not valid_record_key(key):
            raise HTTPException(404, "This holding is unavailable.")

        changes = await english_text(changes)

        def apply_changes(holding):
            category = holding_category(holding)
            details = validate_details(category, holding.get("commodity_type"), {
                **holding.get("details", {}), **changes,
            })
            return {**holding, "category": category, "details": details}

        try:
            saved = await run_in_threadpool(store.update_holding, uid, key, apply_changes)
        except DraftUnavailable:
            raise HTTPException(404, "This holding is unavailable.") from None
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
        market = await run_in_threadpool(get_market)
        return (await localized_holdings([valued_holding(saved, market)], x_finvoice_language))[0]

    @app.post("/api/drafts", status_code=201)
    async def draft(entry: PortfolioPurchase, uid=Depends(current_user), x_finvoice_language: str = Header(default="")):
        payload = entry.holding()
        payload["details"] = await english_text(payload["details"])
        bond = entry.category in BOND_TYPES
        policy = "bond-entry-v1" if bond else "portfolio-entry-v1"
        if mode == "gcp" and bond:
            purchase = BondPurchase(instrument=entry.instrument, units=int(entry.units),
                                    purchase_date=entry.purchase_date, total_cost=entry.cost)
            try:
                policy = await cloud.review(uid, purchase, validate_purchase(purchase))
            except Exception as error:
                logging.getLogger(__name__).warning("Agent review failed: %s", type(error).__name__)
                raise HTTPException(502, "The review agent is unavailable. Try again.") from None
        preview = await run_in_threadpool(store.draft, uid, {**payload, "policy": policy})
        return (await localized_holdings([preview], x_finvoice_language))[0]

    @app.post("/api/drafts/{key}/confirm")
    async def confirm(key: str, uid=Depends(current_user), x_finvoice_language: str = Header(default="")):
        if not valid_record_key(key):
            raise HTTPException(404, "This preview is unavailable. Create a new one.")
        try:
            holding = await run_in_threadpool(store.confirm, uid, key, INSTRUMENTS)
        except DraftUnavailable:
            raise HTTPException(404, "This preview is unavailable. Create a new one.") from None
        market = await run_in_threadpool(get_market)
        return (await localized_holdings([valued_holding(holding, market)], x_finvoice_language))[0]

    @app.post("/api/voice")
    async def voice(turn: VoiceTurn, _uid=Depends(current_user)):
        if mode != "gcp":
            raise HTTPException(503, "Start voice chat with the microphone button.")
        if turn.language not in LANGUAGES:
            raise HTTPException(422, "Choose a supported voice language.")
        try:
            audio = b64decode(turn.audio, validate=True)
        except (ValueError, binascii.Error):
            raise HTTPException(422, "Invalid recording.") from None
        if len(audio) % 2 or not 3200 <= len(audio) <= 960_000:
            raise HTTPException(422, "Record between 0.1 and 30 seconds of audio.")
        try:
            return await cloud.voice(audio, turn.language, safe_voice_draft(turn.draft), turn.last_reply)
        except Exception as error:
            logging.getLogger(__name__).warning("Live voice failed: %s", type(error).__name__)
            raise HTTPException(502, "The voice service is unavailable. Try again or use the form.") from None

    @app.websocket("/api/voice/live")
    async def voice_live(socket: WebSocket):
        if cloud is None or (mode == "local" and not local_voice_request(socket)):
            await socket.close(code=1008)
            return
        await socket.accept()
        try:
            async with asyncio.timeout(10):
                hello = await socket.receive_text()
            if len(hello) > 8192:
                await socket.close(code=1009)
                return
            settings = VoiceSession.model_validate_json(hello)
            uid = await run_in_threadpool(current_user, f"Bearer {settings.token}")
        except WebSocketDisconnect:
            return
        except (HTTPException, ValidationError, TimeoutError, KeyError):
            await socket.close(code=1008, reason="Couldn’t start voice. Sign in again and retry.")
            return

        try:
            async def get_portfolio(period):
                saved = await run_in_threadpool(store.holdings, uid)
                market = await run_in_threadpool(get_market)
                return await run_in_threadpool(portfolio_report, saved, period, market)

            async def get_instrument(item, period):
                market = await run_in_threadpool(get_market)
                return instrument_snapshot(item, today(), period, market)

            async def get_close(instrument):
                market = await run_in_threadpool(get_market)
                return market.published_close(instrument, today())

            async def voice_briefing(period, language, publish):
                return await get_briefing(uid, period, language, publish)

            async def workspace_read(workflow, fields):
                if workflow == "portfolio_review":
                    return await run_in_threadpool(review_for, uid)
                if workflow == "allocation":
                    reports = await run_in_threadpool(allocation_for, uid)
                    return {"recorded": reports["recorded"]}
                if workflow == "trade_history":
                    trades = await run_in_threadpool(store.trades, uid)
                    return {"trades": trades[:10]}
                plan = await run_in_threadpool(get_plan, uid)
                if workflow in {"compare_goal", "personalized_plan"}:
                    fields = fields if isinstance(fields, dict) else {}
                    name = fields.get("name")
                    goals = plan["goals"]
                    matches = [goal for goal in goals if isinstance(name, str) and goal["name"].casefold() == name.strip().casefold()]
                    if not name and len(goals) == 1:
                        matches = goals
                    if len(matches) != 1:
                        return {"error": "Choose a saved goal for the comparison."}
                    if workflow == "personalized_plan":
                        return {"goals": matches, "instruments": plan["instruments"]}
                    try:
                        rupees = Decimal(str(fields.get("contribution_amount"))[:40])
                        paise = rupees * 100
                        if not paise.is_finite() or not 0 <= paise <= 999_999_999_999 or paise != paise.to_integral_value():
                            raise ValueError
                    except (InvalidOperation, ValueError):
                        return {"error": "Give a contribution amount in rupees."}
                    scenario = {**matches[0], "contribution_paise": int(paise)}
                    scenario = plan_goal(scenario, plan["profile"], today())
                    return {"goals": [scenario], "hypothetical": True}
                return {"goals": plan["goals"]}

            async def get_trade(key):
                if not valid_record_key(key):
                    return None
                return await run_in_threadpool(store.trade, uid, key)

            close_code = await cloud.live_voice(
                socket, safe_voice_draft(settings.draft), settings.show_transcript,
                get_portfolio, workspace_read, get_trade, get_instrument, voice_briefing,
                get_close, safe_trade_instrument(settings.trade_instrument),
            )
            if close_code is not None:
                reason = ("Voice session ended. Tap to speak again." if close_code == 1000
                          else "The microphone sent an invalid audio frame.")
                await socket.close(code=close_code, reason=reason)
        except WebSocketDisconnect:
            return
        except Exception as error:
            logging.getLogger(__name__).warning("Live conversation failed: %s", type(error).__name__)
            await socket.close(code=1011, reason="Voice is unavailable. Try again or use the form.")

    if Path("dist/index.html").is_file():
        @app.get("/holdings", include_in_schema=False)
        @app.get("/market-analysis", include_in_schema=False)
        @app.get("/plan", include_in_schema=False)
        @app.get("/trade", include_in_schema=False)
        @app.get("/mock-orders", include_in_schema=False)
        def portfolio_page():
            return FileResponse("dist/index.html")

        app.mount("/", StaticFiles(directory="dist", html=True), name="web")
    return app


app = create_app()
