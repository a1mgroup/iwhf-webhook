import os
from datetime import datetime, timezone
from typing import Dict, Optional, Annotated

import uvicorn
from fastapi import FastAPI, Request, HTTPException, Header, Depends
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, ConfigDict

app = FastAPI(title="IWHF Trading Bridge", version="2.0.0")

# ── CORS CONFIGURATION ────────────────────────────────────────────────────────
# Automatically allows your Netlify app and local development.
# Pro-tip: Set 'FRONTEND_URL' in Railway environment variables.
ALLOWED_ORIGINS = [
    os.environ.get("FRONTEND_URL", "https://your-app.netlify.app"), 
    "http://localhost:3000",
    "http://127.0.0.1:5500",
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)

# ── DATA STORAGE ──────────────────────────────────────────────────────────────
# In-memory store: resets on server restart (Standard for Railway free tier).
store: Dict[str, dict] = {
    "coaches": {},  # {ticker: data}
    "ewo": {},      # {ticker_tf: data}
}

# ── MODERN PYDANTIC V2 MODELS ─────────────────────────────────────────────────
# Updated to use model_config instead of class Config for Pydantic V2.

class CoachesAlert(BaseModel):
    ticker: str
    signal: str
    price: float
    channel: Optional[str] = "Neutral"
    model_config = ConfigDict(populate_by_name=True)

class EWOAlert(BaseModel):
    ticker: str
    tf: str
    ewo: float
    signal: str
    bar: Optional[str] = "update"
    model_config = ConfigDict(populate_by_name=True)

# ── SECURITY DEPENDENCY ───────────────────────────────────────────────────────
# FastAPI standard: This runs before your route logic.

def verify_webhook_secret(x_webhook_secret: Annotated[Optional[str], Header()] = None):
    secret = os.environ.get("WEBHOOK_SECRET", "")
    if secret and x_webhook_secret != secret:
        raise HTTPException(status_code=401, detail="Unauthorized Webhook")
    return True

# ── WEBHOOK ENDPOINTS ─────────────────────────────────────────────────────────

@app.post("/api/coaches-alert", dependencies=[Depends(verify_webhook_secret)])
async def handle_coaches(payload: CoachesAlert):
    ticker = payload.ticker.upper().replace("$", "")
    is_bull = payload.signal.lower() in ["buy", "long", "bullish"]
    
    data = {
        "ticker": ticker,
        "signal": "BULLISH" if is_bull else "BEARISH",
        "price": payload.price,
        "channel": payload.channel,
        "indicator": "Coach's Indicator",
        "last_updated": datetime.now(timezone.utc).isoformat()
    }
    store["coaches"][ticker] = data
    return {"status": "success", "received": ticker}

@app.post("/api/ewo-alert", dependencies=[Depends(verify_webhook_secret)])
async def handle_ewo(payload: EWOAlert):
    ticker = payload.ticker.upper().replace("$", "")
    key = f"{ticker}_{payload.tf}"
    
    data = {
        "ticker": ticker,
        "tf": payload.tf,
        "ewo_value": payload.ewo,
        "is_first_bar": payload.bar.lower() == "first",
        "status": "🟢 POSITIVE" if payload.ewo > 0 else "🔴 NEGATIVE",
        "last_updated": datetime.now(timezone.utc).isoformat()
    }
    store["ewo"][key] = data
    return {"status": "success", "received": key}

# ── UNIFIED FRONTEND POLLING ──────────────────────────────────────────────────
# One call from Netlify gets ALL the data for a ticker.

@app.get("/api/state/{ticker}")
async def get_ticker_state(ticker: str):
    t = ticker.upper().replace("$", "")
    
    # Collect all timeframes for EWO
    ewo_data = {k.split("_")[1]: v for k, v in store["ewo"].items() if k.startswith(t)}
    
    return {
        "ticker": t,
        "coaches": store["coaches"].get(t, {"status": "No Signal"}),
        "ewo": ewo_data or {"status": "Waiting for Alert"}
    }

@app.get("/health")
def health():
    return {"status": "online", "timestamp": datetime.now(timezone.utc)}