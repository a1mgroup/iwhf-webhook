import os
from datetime import datetime, timezone
from typing import Dict, Optional, Annotated

import uvicorn
from fastapi import FastAPI, Request, HTTPException, Header, Depends
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, ConfigDict

app = FastAPI(title="IWHF Trading Bridge", version="2.1.0")

# ── CORS CONFIGURATION ────────────────────────────────────────────────────────
ALLOWED_ORIGINS = [
    os.environ.get("FRONTEND_URL", "https://stocksoptionsfuturescrypto.com"),
    "https://stocksoptionsfuturescrypto.com",
    "https://your-app.netlify.app",
    "http://localhost:3000",
    "http://127.0.0.1:5500",
    "*",  # for testing — tighten this in production
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],   # allow all for now to debug; lock down later
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)

# ── DATA STORAGE ──────────────────────────────────────────────────────────────
store: Dict[str, dict] = {
    "coaches": {},
    "ewo": {},
}

# ── MODELS ────────────────────────────────────────────────────────────────────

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

# ── SECURITY ──────────────────────────────────────────────────────────────────

def verify_webhook_secret(x_webhook_secret: Annotated[Optional[str], Header()] = None):
    secret = os.environ.get("WEBHOOK_SECRET", "")
    if secret and x_webhook_secret != secret:
        raise HTTPException(status_code=401, detail="Unauthorized Webhook")
    return True


# ── HELPERS ───────────────────────────────────────────────────────────────────

def tf_label(tf: str) -> str:
    """Convert TradingView interval codes into readable labels."""
    mapping = {
        "1": "1m", "3": "3m", "5": "5m", "15": "15m", "30": "30m",
        "60": "1H", "120": "2H", "240": "4H",
        "D": "Daily", "W": "Weekly", "M": "Monthly"
    }
    return mapping.get(tf, tf)


# ── ROOT & HEALTH ENDPOINTS ───────────────────────────────────────────────────

@app.get("/")
def root():
    return {
        "service": "IWHF Webhook Server",
        "version": "2.1.0",
        "status": "online",
        "endpoints": {
            "coaches_alert": "POST /api/coaches-alert",
            "ewo_alert":     "POST /api/ewo-alert",
            "get_combined":  "GET  /api/state/{ticker}",
            "get_coaches":   "GET  /api/state/coaches/{ticker}",
            "get_ewo":       "GET  /api/state/ewo/{ticker}",
            "get_all":       "GET  /api/state/all",
            "health":        "GET  /health",
        },
        "stored": {
            "coaches_count": len(store["coaches"]),
            "ewo_count":     len(store["ewo"]),
        }
    }


@app.get("/health")
def health():
    return {"status": "online", "timestamp": datetime.now(timezone.utc).isoformat()}


# ── WEBHOOK ENDPOINTS (POST from TradingView) ─────────────────────────────────

@app.post("/api/coaches-alert", dependencies=[Depends(verify_webhook_secret)])
async def handle_coaches(payload: CoachesAlert):
    ticker  = payload.ticker.upper().replace("$", "")
    is_bull = payload.signal.lower() in ["buy", "long", "bullish"]

    data = {
        "ticker":      ticker,
        "signal":      "bullish" if is_bull else "bearish",
        "bias":        "BULLISH" if is_bull else "BEARISH",
        "price":       payload.price,
        "channel":     payload.channel,
        "trending":    "UP" if is_bull else "DOWN",
        "regression":  "Bull" if is_bull else "Bear",
        "cross_921":   "Bullish Cross ▲" if is_bull else "Bearish Cross ▼",
        "indicator":   "Coach's Indicator",
        "received_at": datetime.now(timezone.utc).isoformat(),
        "last_updated": datetime.now(timezone.utc).isoformat(),
    }
    store["coaches"][ticker] = data
    print(f"[COACHES] {ticker} | {data['signal']} | ${payload.price}")
    return {"status": "success", "received": ticker, "data": data}


@app.post("/api/ewo-alert", dependencies=[Depends(verify_webhook_secret)])
async def handle_ewo(payload: EWOAlert):
    ticker  = payload.ticker.upper().replace("$", "")
    tf      = tf_label(payload.tf)
    is_bull = payload.ewo >= 0
    is_first = (payload.bar or "").lower() == "first"
    key = f"{ticker}_{tf}"

    data = {
        "ticker":      ticker,
        "tf":          payload.tf,
        "timeframe":   tf,
        "ewo_value":   payload.ewo,
        "signal":      "bullish" if is_bull else "bearish",
        "first_bar":   is_first,
        "is_first_bar": is_first,
        "momentum":    "Strong Bull" if payload.ewo > 3
                      else "Weak Bull" if payload.ewo > 0
                      else "Weak Bear" if payload.ewo > -3
                      else "Strong Bear",
        "bar_pct":     min(abs(payload.ewo) / 5 * 100, 100),
        "status":      "🟢 POSITIVE" if is_bull else "🔴 NEGATIVE",
        "alert_msg":   f"EWO changed {'bullish' if is_bull else 'bearish'} on {tf} — 1st bar confirmed" if is_first else None,
        "received_at": datetime.now(timezone.utc).isoformat(),
        "last_updated": datetime.now(timezone.utc).isoformat(),
    }
    store["ewo"][key] = data
    print(f"[EWO] {ticker} | {tf} | ewo={payload.ewo:.2f} | first={is_first}")
    return {"status": "success", "received": key, "data": data}


# ── COMBINED ENDPOINT (your existing v2 endpoint) ─────────────────────────────

@app.get("/api/state/{ticker}")
async def get_ticker_state(ticker: str):
    t = ticker.upper().replace("$", "")
    ewo_data = {k.split("_", 1)[1]: v for k, v in store["ewo"].items() if k.startswith(t + "_")}
    return {
        "ticker":  t,
        "coaches": store["coaches"].get(t, {"status": "No Signal"}),
        "ewo":     ewo_data or {"status": "Waiting for Alert"},
    }


# ── SEPARATE ENDPOINTS (what your Netlify frontend expects) ───────────────────

@app.get("/api/state/coaches/{ticker}")
def get_coaches_state(ticker: str):
    t    = ticker.upper().replace("$", "")
    data = store["coaches"].get(t)
    if not data:
        return {"status": "no_data", "ticker": t}
    return {"status": "ok", "data": data}


@app.get("/api/state/ewo/{ticker}")
def get_ewo_state(ticker: str):
    t = ticker.upper().replace("$", "")
    timeframes = ["1m", "5m", "15m", "30m", "1H", "4H", "Daily", "Weekly"]
    result = {}
    for tf in timeframes:
        key  = f"{t}_{tf}"
        data = store["ewo"].get(key)
        if data:
            result[tf] = data
    if not result:
        return {"status": "no_data", "ticker": t}
    return {"status": "ok", "ticker": t, "timeframes": result}


@app.get("/api/state/all")
def get_all_state():
    return {
        "status":  "ok",
        "coaches": store["coaches"],
        "ewo":     store["ewo"],
    }


# ── DEBUG ENDPOINTS ───────────────────────────────────────────────────────────

@app.delete("/api/state/clear")
def clear_state():
    """Clear all stored alerts — useful for testing."""
    store["coaches"] = {}
    store["ewo"] = {}
    return {"status": "cleared"}


# ── RUN ───────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8000))
    uvicorn.run("main:app", host="0.0.0.0", port=port, reload=False)
