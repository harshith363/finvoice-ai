import asyncio
import binascii
import logging
import os
from base64 import b64decode
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, Header, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ValidationError
from starlette.concurrency import run_in_threadpool

from .analysis import portfolio_snapshot
from .bonds import (ASSET_CATEGORIES, LANGUAGES, PORTFOLIO_CATALOG,
                    BondPurchase, DetailValues, PortfolioPurchase, today, validate_purchase)
from .cloud import GoogleCloud, VOICE_FIELDS, voice_field_limit
from .localization import ENGLISH, TRANSLATABLE_DETAILS, translatable_text, uses_latin_script
from .market import BOND_TYPES, INSTRUMENTS, PROVENANCE, PUBLIC_INSTRUMENTS, SERIES, holding_valuation
from .portfolio_details import (ASSET_TYPES, COMMODITY_DETAILS, COMMODITY_UNITS, COMMON_DETAILS,
                                DETAIL_FIELDS, IDENTIFIER_HELP, detail_schema, validate_details)
from .store import DraftUnavailable, FirestoreStore, LocalStore


class VoiceTurn(BaseModel):
    language: str
    audio: str = Field(max_length=1_280_000)
    draft: dict[str, str] = Field(default_factory=dict)
    last_reply: str = Field(default="", max_length=600)


class VoiceSession(BaseModel):
    token: str = Field(max_length=4096)
    language: str = ENGLISH
    draft: dict[str, str] = Field(default_factory=dict, max_length=len(VOICE_FIELDS))
    show_transcript: bool | None = None


def safe_voice_draft(draft):
    fields = {field: draft[field][:voice_field_limit(field)] for field in VOICE_FIELDS if field in draft}
    item = INSTRUMENTS.get(fields.get("instrument"))
    fields.pop("name", None)
    if item and fields.get("commodity_type") not in {"etf", "futures"}:
        fields["category"] = item["category"]
    else:
        fields.pop("instrument", None)
    return fields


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
    app = FastAPI(title="FinVoice · Portfolio")
    mode = os.getenv("FINVOICE_MODE", "local")
    if mode not in {"local", "gcp"}:
        raise ValueError("FINVOICE_MODE must be local or gcp")
    cloud = None
    firebase_key = None
    if mode == "gcp":
        import firebase_admin
        from firebase_admin import auth

        project = os.environ["GOOGLE_CLOUD_PROJECT"]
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

    def valued_holding(holding):
        category = holding_category(holding)
        return {**holding, "category": category, "valuation": holding_valuation(holding, category, today())}

    def current_user(authorization: str = Header(default="")):
        if mode == "local":
            return "local-demo"
        scheme, _, token = authorization.partition(" ")
        if scheme.lower() != "bearer" or not token:
            raise HTTPException(401, "Sign in to access your portfolio.")
        try:
            return auth.verify_id_token(token, app=firebase_app)["uid"]
        except (ValueError, auth.InvalidIdTokenError):
            raise HTTPException(401, "Sign in again to access your portfolio.") from None

    @app.get("/api/config")
    def config():
        return {"mode": mode, "voice": cloud is not None, "firebase_key": firebase_key,
                "catalog": PORTFOLIO_CATALOG, "categories": ASSET_CATEGORIES, "languages": LANGUAGES,
                "purchase_instruments": PUBLIC_INSTRUMENTS,
                "asset_types": ASSET_TYPES, "commodity_units": COMMODITY_UNITS,
                "detail_schema": detail_schema(), "identifier_help": IDENTIFIER_HELP,
                "detail_fields": {key: list(fields) for key, fields in DETAIL_FIELDS.items()},
                "commodity_details": {key: list(fields) for key, fields in COMMODITY_DETAILS.items()},
                "common_details": list(COMMON_DETAILS)}

    @app.get("/api/holdings")
    async def holdings(uid=Depends(current_user), x_finvoice_language: str = Header(default="")):
        saved = await run_in_threadpool(store.holdings, uid)
        return await localized_holdings(
            [valued_holding(holding) for holding in saved], x_finvoice_language,
        )

    @app.get("/api/market")
    def market_catalogue(_uid=Depends(current_user)):
        return {"metadata": PROVENANCE, "instruments": PUBLIC_INSTRUMENTS}

    @app.get("/api/market/dataset")
    def market_dataset(_uid=Depends(current_user)):
        return JSONResponse(
            {"metadata": PROVENANCE, "instruments": PUBLIC_INSTRUMENTS, "series": SERIES},
            headers={"Content-Disposition": 'attachment; filename="finvoice-demo-market.json"'},
        )

    @app.get("/api/market/{instrument_id}")
    def market_series(instrument_id: str, _uid=Depends(current_user)):
        if instrument_id not in SERIES:
            raise HTTPException(404, "This market instrument is unavailable.")
        return SERIES[instrument_id]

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
        return (await localized_holdings([valued_holding(saved)], x_finvoice_language))[0]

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
        return (await localized_holdings(
            [valued_holding(holding)], x_finvoice_language,
        ))[0]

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
            if settings.language != "auto" and settings.language not in LANGUAGES:
                await socket.close(code=1008, reason="Choose a supported voice language.")
                return
        except WebSocketDisconnect:
            return
        except (HTTPException, ValidationError, TimeoutError, KeyError):
            await socket.close(code=1008, reason="Couldn’t start voice. Sign in again and retry.")
            return

        try:
            async def get_portfolio(period):
                saved = await run_in_threadpool(store.holdings, uid)
                return await run_in_threadpool(portfolio_snapshot, saved, today(), period)

            close_code = await cloud.live_voice(
                socket, settings.language, safe_voice_draft(settings.draft), settings.show_transcript, get_portfolio,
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
        app.mount("/", StaticFiles(directory="dist", html=True), name="web")
    return app


app = create_app()
