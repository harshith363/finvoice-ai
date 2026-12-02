import binascii
import logging
import os
from base64 import b64decode
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .bonds import CATALOG, LANGUAGES, BondPurchase, validate_purchase
from .cloud import GoogleCloud
from .store import DraftUnavailable, FirestoreStore, LocalStore


class VoiceTurn(BaseModel):
    language: str
    audio: str = Field(max_length=1_280_000)
    draft: dict[str, str] = Field(default_factory=dict)
    last_reply: str = Field(default="", max_length=600)


def create_app():
    app = FastAPI(title="FinVoice · Bond holdings")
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
                "catalog": CATALOG, "languages": LANGUAGES}

    @app.get("/api/holdings")
    def holdings(uid=Depends(current_user)):
        return store.holdings(uid)

    @app.post("/api/drafts", status_code=201)
    async def draft(purchase: BondPurchase, uid=Depends(current_user)):
        from starlette.concurrency import run_in_threadpool

        try:
            payload = validate_purchase(purchase)
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
        policy = "bond-entry-v1"
        if cloud:
            try:
                policy = await cloud.review(uid, purchase, payload)
            except Exception as error:
                logging.getLogger(__name__).warning("Agent review failed: %s", type(error).__name__)
                raise HTTPException(502, "The review agent is unavailable. Try again.") from None
        return await run_in_threadpool(store.draft, uid, {**payload, "policy": policy})

    @app.post("/api/drafts/{key}/confirm")
    def confirm(key: str, uid=Depends(current_user)):
        if not 16 <= len(key) <= 32 or not key.isascii() or not key.isalnum():
            raise HTTPException(404, "This preview is unavailable. Create a new one.")
        try:
            return store.confirm(uid, key)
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
        allowed_fields = (*BondPurchase.model_fields, "unclassified_amount")
        safe_draft = {field: turn.draft[field][:32] for field in allowed_fields
                      if field in turn.draft}
        try:
            return await cloud.voice(audio, turn.language, safe_draft, turn.last_reply)
        except Exception as error:
            logging.getLogger(__name__).warning("Live voice failed: %s", type(error).__name__)
            raise HTTPException(502, "The voice service is unavailable. Try again or use the form.") from None

    if Path("dist/index.html").is_file():
        app.mount("/", StaticFiles(directory="dist", html=True), name="web")
    return app


app = create_app()
