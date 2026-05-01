"""
IWHF Trading Dashboard — TradingView Webhook Backend
=====================================================
Receives alerts from:
  - American Dream Trading: Coach's Indicator  → POST /api/coaches-alert
  - American Dream Trading: EWO Scanner        → POST /api/ewo-alert

Stores the latest alert data in memory and exposes it via GET endpoints
so your Netlify frontend can poll for updates.

Deploy this on Railway.app (free tier) or Render.com (free tier).
Then set your TradingView webhook URLs to:
  https://<your-railway-url>/api/coaches-alert
  https://<your-railway-url>/api/ewo-alert
"""

from fastapi import FastAPI, Request, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Optional
from datetime import datetime, timezone
import uvicorn
import os
import hmac
import hashlib

app = FastAPI(title="IWHF Webhook Server", version="1.0.0")

# ── CORS ──────────────────────────────────────────────────────────────────────
# Allow your Netlify domain to call this API.
# Replace the placeholder with your actual Netlify URL.
ALLOWED_ORIGINS = [
    "https://your-app.netlify.app",   # ← replace with your Netlify URL
    "http://localhost:3000",           # for local dev
    "http://127.0.0.1:5500",          # for VS Code Live Server
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)

# ── OPTIONAL SECURITY ─────────────────────────────────────────────────────────
# Set WEBHOOK_SECRET as an environment variable on Railway for extra security.
# Leave blank to skip verification (fine for getting started).
WEBHOOK_SECRET = os.environ.get("WEBHOOK_SECRET", "")


# ── IN-MEMORY STORE ───────────────────────────────────────────────────────────
# Stores the latest alert for each indicator.
# In production you'd swap this for Redis or a small DB.
store = {
    "coaches": {},   # latest Coach's Indicator alert
    "ewo":     {},   # latest EWO Scanner alert (by ticker+timeframe)
}


# ── MODELS ────────────────────────────────────────────────────────────────────

class CoachesAlert(BaseModel):
    """
    TradingView alert payload format for Coach's Indicator.
    Set your TradingView alert message to:
      {"ticker":"{{ticker}}","signal":"{{strategy.order.action}}","price":"{{close}}","channel":"{{plot_0}}"}
    """
    ticker:  str
    signal:  str                    # "buy" | "sell" | "long" | "short"
    price:   float
    channel: Optional[str] = None  # regression channel value from plot_0


class EWOAlert(BaseModel):
    """
    TradingView alert payload format for EWO Scanner.
    Set your TradingView alert message to:
      {"ticker":"{{ticker}}","tf":"{{interval}}","ewo":"{{plot_0}}","signal":"{{strategy.order.action}}","bar":"first"}
    """
    ticker: str
    tf:     str                    # timeframe: "1", "60", "240", "D", "W"
    ewo:    float                  # EWO value from plot_0
    signal: str                    # "buy" | "sell"
    bar:    Optional[str] = None   # "first" when first bar of new EWO


# ── HELPERS ───────────────────────────────────────────────────────────────────

def verify_secret(secret_header: Optional[str]) -> bool:
    """Simple shared-secret check. Skip if WEBHOOK_SECRET not set."""
    if not WEBHOOK_SECRET:
        return True
    if not secret_header:
        return False
    return hmac.compare_digest(secret_header, WEBHOOK_SECRET)


def normalize_signal(signal: str) -> str:
    """Map TradingView strategy signals to bull/bear."""
    s = signal.lower()
    if s in ("buy", "long", "entry long", "open long"):
        return "bullish"
    if s in ("sell", "short", "entry short", "open short"):
        return "bearish"
    return s


def tf_label(tf: str) -> str:
    """Convert TradingView interval codes to readable labels."""
    mapping = {
        "1": "1m", "3": "3m", "5": "5m", "15": "15m", "30": "30m",
        "60": "1H", "120": "2H", "240": "4H",
        "D": "Daily", "W": "Weekly", "M": "Monthly"
    }
    return mapping.get(tf, tf)


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


# ── ROUTES ────────────────────────────────────────────────────────────────────

@app.get("/")
def root():
    return {
        "service": "IWHF Webhook Server",
        "status":  "online",
        "endpoints": {
            "coaches_alert": "POST /api/coaches-alert",
            "ewo_alert":     "POST /api/ewo-alert",
            "get_coaches":   "GET  /api/state/coaches/{ticker}",
            "get_ewo":       "GET  /api/state/ewo/{ticker}",
            "get_all":       "GET  /api/state/all",
        }
    }


@app.post("/api/coaches-alert")
async def coaches_alert(request: Request, payload: CoachesAlert):
    """
    Receives Coach's Indicator alerts from TradingView.
    Updates trending direction, 9/21 cross status, and regression channel.
    """
    secret = request.headers.get("X-Webhook-Secret")
    if not verify_secret(secret):
        raise HTTPException(status_code=401, detail="Invalid webhook secret")

    ticker  = payload.ticker.upper().replace("$", "")
    signal  = normalize_signal(payload.signal)
    is_bull = signal == "bullish"

    alert_data = {
        "ticker":            ticker,
        "signal":            signal,
        "price":             payload.price,
        "channel":           payload.channel,
        "trending":          "UP" if is_bull else "DOWN",
        "regression":        "Bull" if is_bull else "Bear",
        "cross_921":         "Bullish Cross ▲" if is_bull else "Bearish Cross ▼",
        "bias":              "BULLISH" if is_bull else "BEARISH",
        "received_at":       now_iso(),
    }

    store["coaches"][ticker] = alert_data

    print(f"[COACHES] {ticker} | {signal} | ${payload.price} | channel={payload.channel}")
    return {"status": "ok", "processed": alert_data}


@app.post("/api/ewo-alert")
async def ewo_alert(request: Request, payload: EWOAlert):
    """
    Receives EWO Scanner alerts from TradingView.
    Tracks EWO value and direction per ticker + timeframe.
    The 'bar' field flags when it's the first bar of a new EWO signal.
    """
    secret = request.headers.get("X-Webhook-Secret")
    if not verify_secret(secret):
        raise HTTPException(status_code=401, detail="Invalid webhook secret")

    ticker    = payload.ticker.upper().replace("$", "")
    signal    = normalize_signal(payload.signal)
    is_bull   = payload.ewo >= 0
    is_first  = (payload.bar or "").lower() == "first"
    tf        = tf_label(payload.tf)

    alert_data = {
        "ticker":     ticker,
        "timeframe":  tf,
        "ewo_value":  payload.ewo,
        "signal":     "bullish" if is_bull else "bearish",
        "first_bar":  is_first,
        "momentum":   "Strong Bull" if payload.ewo > 3 else
                      "Weak Bull"   if payload.ewo > 0 else
                      "Weak Bear"   if payload.ewo > -3 else
                      "Strong Bear",
        "bar_pct":    min(abs(payload.ewo) / 5 * 100, 100),  # % for bar chart
        "received_at": now_iso(),
        "alert_msg":  f"EWO changed {'bullish' if is_bull else 'bearish'} on {tf} — {'1st bar confirmed' if is_first else 'update'}" if is_first else None,
    }

    # Store per ticker+timeframe so each TF card updates independently
    key = f"{ticker}_{tf}"
    store["ewo"][key] = alert_data

    print(f"[EWO] {ticker} | {tf} | ewo={payload.ewo:.2f} | {signal} | first={is_first}")
    return {"status": "ok", "processed": alert_data}


# ── STATE READ ENDPOINTS (called by your Netlify frontend) ────────────────────

@app.get("/api/state/coaches/{ticker}")
def get_coaches_state(ticker: str):
    """
    Your Netlify app polls this endpoint to get the latest Coach's alert
    for a given ticker and update the dashboard UI.
    """
    ticker = ticker.upper().replace("$", "")
    data   = store["coaches"].get(ticker)
    if not data:
        return {"status": "no_data", "ticker": ticker}
    return {"status": "ok", "data": data}


@app.get("/api/state/ewo/{ticker}")
def get_ewo_state(ticker: str):
    """
    Returns all EWO timeframe alerts for a given ticker.
    Your Netlify app polls this to update the EWO tab cards.
    """
    ticker    = ticker.upper().replace("$", "")
    timeframes = ["1m","5m","15m","30m","1H","4H","Daily","Weekly"]
    result    = {}
    for tf in timeframes:
        key  = f"{ticker}_{tf}"
        data = store["ewo"].get(key)
        if data:
            result[tf] = data
    if not result:
        return {"status": "no_data", "ticker": ticker}
    return {"status": "ok", "ticker": ticker, "timeframes": result}


@app.get("/api/state/all")
def get_all_state():
    """Returns the entire in-memory store — useful for debugging."""
    return {
        "status":  "ok",
        "coaches": store["coaches"],
        "ewo":     store["ewo"],
    }


# ── RUN ───────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8000))
    uvicorn.run("main:app", host="0.0.0.0", port=port, reload=False)
