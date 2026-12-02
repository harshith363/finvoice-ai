import asyncio
import binascii
import logging
import os
from base64 import b64decode
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ValidationError
from starlette.concurrency import run_in_threadpool

from .bonds import (ASSET_CATEGORIES, CATALOG, LANGUAGES, PORTFOLIO_CATALOG,
                    BondPurchase, DetailValues, PortfolioPurchase, validate_purchase)
from .cloud import GoogleCloud, VOICE_FIELDS, voice_field_limit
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
    language: str = "auto"
    draft: dict[str, str] = Field(default_factory=dict, max_length=len(VOICE_FIELDS))
    show_transcript: bool | None = None


def safe_voice_draft(draft):
    return {field: draft[field][:voice_field_limit(field)] for field in VOICE_FIELDS if field in draft}


def holding_category(holding):
    return holding.get("category") or ASSET_CATEGORIES[holding["instrument"]]


def valid_record_key(key):
    return 16 <= len(key) <= 32 and key.isascii() and key.isalnum()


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

    def current_user(authorization: str = Header(default="")):
        if cloud is None:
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
                "asset_types": ASSET_TYPES, "commodity_units": COMMODITY_UNITS,
                "detail_schema": detail_schema(), "identifier_help": IDENTIFIER_HELP,
                "detail_fields": {key: list(fields) for key, fields in DETAIL_FIELDS.items()},
                "commodity_details": {key: list(fields) for key, fields in COMMODITY_DETAILS.items()},
                "common_details": list(COMMON_DETAILS)}

    @app.get("/api/holdings")
    def holdings(uid=Depends(current_user)):
        return [{**holding, "category": holding_category(holding)}
                for holding in store.holdings(uid)]

    @app.patch("/api/holdings/{key}/details")
    def edit_details(key: str, changes: DetailValues, uid=Depends(current_user)):
        if not valid_record_key(key):
            raise HTTPException(404, "This holding is unavailable.")

        def apply_changes(holding):
            category = holding_category(holding)
            details = validate_details(category, holding.get("commodity_type"), {
                **holding.get("details", {}), **changes,
            })
            return {**holding, "category": category, "details": details}

        try:
            return store.update_holding(uid, key, apply_changes)
        except DraftUnavailable:
            raise HTTPException(404, "This holding is unavailable.") from None
        except ValueError as error:
            raise HTTPException(422, str(error)) from None

    @app.post("/api/drafts", status_code=201)
    async def draft(entry: PortfolioPurchase, uid=Depends(current_user)):
        payload = entry.holding()
        policy = "portfolio-entry-v1"
        if entry.instrument in CATALOG:
            policy = "bond-entry-v1"
        if cloud and entry.instrument in CATALOG:
            purchase = BondPurchase(instrument=entry.instrument, units=int(entry.units),
                                    purchase_date=entry.purchase_date, total_cost=entry.cost)
            try:
                policy = await cloud.review(uid, purchase, validate_purchase(purchase))
            except Exception as error:
                logging.getLogger(__name__).warning("Agent review failed: %s", type(error).__name__)
                raise HTTPException(502, "The review agent is unavailable. Try again.") from None
        return await run_in_threadpool(store.draft, uid, {**payload, "policy": policy})

    @app.post("/api/drafts/{key}/confirm")
    def confirm(key: str, uid=Depends(current_user)):
        if not valid_record_key(key):
            raise HTTPException(404, "This preview is unavailable. Create a new one.")
        try:
            holding = store.confirm(uid, key)
            return {**holding, "category": holding_category(holding)}
        except DraftUnavailable:
            raise HTTPException(404, "This preview is unavailable. Create a new one.") from None

    @app.post("/api/voice")
    async def voice(turn: VoiceTurn, _uid=Depends(current_user)):
        if not cloud:
            raise HTTPException(503, "Voice is available in Google Cloud mode.")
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
        if cloud is None:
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
            await run_in_threadpool(current_user, f"Bearer {settings.token}")
            if settings.language != "auto" and settings.language not in LANGUAGES:
                await socket.close(code=1008, reason="Choose a supported voice language.")
                return
        except WebSocketDisconnect:
            return
        except (HTTPException, ValidationError, TimeoutError, KeyError):
            await socket.close(code=1008, reason="Couldn’t start voice. Sign in again and retry.")
            return

        try:
            close_code = await cloud.live_voice(
                socket, settings.language, safe_voice_draft(settings.draft), settings.show_transcript,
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
