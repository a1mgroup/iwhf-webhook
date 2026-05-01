# IWHF Webhook Backend — Setup Guide

This Python server receives TradingView alerts from your **American Dream Trading** 
indicators and makes them available to your Netlify dashboard in real time.

---

## Architecture

```
TradingView Alert
      │
      ▼  POST (webhook)
┌─────────────────────┐
│  Railway.app        │  ← Python/FastAPI server (this repo)
│  main.py            │
│  /api/coaches-alert │
│  /api/ewo-alert     │
└────────┬────────────┘
         │  GET (polling every 10s)
         ▼
┌─────────────────────┐
│  Netlify            │  ← Your HTML dashboard
│  IWHF Dashboard     │
└─────────────────────┘
```

---

## Step 1 — Deploy to Railway (Free)

1. Go to **https://railway.app** and sign up (free tier is sufficient)
2. Click **New Project → Deploy from GitHub repo**
3. Push this folder to a GitHub repo first:
   ```bash
   git init
   git add .
   git commit -m "IWHF webhook server"
   git remote add origin https://github.com/YOUR_USERNAME/iwhf-webhook.git
   git push -u origin main
   ```
4. In Railway, connect your GitHub repo
5. Railway auto-detects the `Procfile` and deploys
6. Go to **Settings → Networking → Generate Domain**
7. Copy your Railway URL — it looks like:
   `https://iwhf-webhook-production.up.railway.app`

### Optional: Add a Webhook Secret (Recommended)
In Railway → Variables, add:
```
WEBHOOK_SECRET = any_random_string_you_choose
```

---

## Step 2 — Configure TradingView Alerts

### Coach's Indicator Alert
1. Open your chart in TradingView with **American Dream Trading - Coach's Indicator**
2. Right-click the indicator → **Add Alert**
3. Set **Webhook URL** to:
   ```
   https://your-railway-url.up.railway.app/api/coaches-alert
   ```
4. Set **Message** to exactly:
   ```json
   {"ticker":"{{ticker}}","signal":"{{strategy.order.action}}","price":"{{close}}","channel":"{{plot_0}}"}
   ```
5. If you set a WEBHOOK_SECRET, add a header:
   - Header Name: `X-Webhook-Secret`
   - Header Value: `your_secret_string_here`

### EWO Scanner Alert
1. Open your chart with **American Dream Trading - EWO Scanner**
2. Right-click the indicator → **Add Alert**
3. Set **Webhook URL** to:
   ```
   https://your-railway-url.up.railway.app/api/ewo-alert
   ```
4. Set **Message** to exactly:
   ```json
   {"ticker":"{{ticker}}","tf":"{{interval}}","ewo":"{{plot_0}}","signal":"{{strategy.order.action}}","bar":"first"}
   ```
5. ✅ Check **"Once Per Bar Close"** so you only get the 1st bar alert

---

## Step 3 — Connect Your Netlify Dashboard

1. Open `netlify_polling.js`
2. Replace the `BACKEND_URL` at the top:
   ```js
   const BACKEND_URL = 'https://your-railway-url.up.railway.app';
   ```
3. Open your `IWHF_Trading_Dashboard.html`
4. Paste the entire contents of `netlify_polling.js` inside a `<script>` tag 
   just before the closing `</body>` tag
5. Also update the CORS allowed origins in `main.py`:
   ```python
   ALLOWED_ORIGINS = [
       "https://your-actual-app.netlify.app",
       ...
   ]
   ```
   Then push to GitHub so Railway redeploys.

---

## Step 4 — Test Everything

### Test the webhook endpoint manually (no TradingView needed):
```bash
# Test Coach's alert
curl -X POST https://your-railway-url.up.railway.app/api/coaches-alert \
  -H "Content-Type: application/json" \
  -d '{"ticker":"TSLA","signal":"sell","price":373.33,"channel":"-2.5"}'

# Test EWO alert  
curl -X POST https://your-railway-url.up.railway.app/api/ewo-alert \
  -H "Content-Type: application/json" \
  -d '{"ticker":"TSLA","tf":"60","ewo":-2.84,"signal":"sell","bar":"first"}'
```

### Check stored state:
```
GET https://your-railway-url.up.railway.app/api/state/coaches/TSLA
GET https://your-railway-url.up.railway.app/api/state/ewo/TSLA
GET https://your-railway-url.up.railway.app/api/state/all
```

### Interactive API docs (FastAPI auto-generates these):
```
https://your-railway-url.up.railway.app/docs
```

---

## File Summary

| File | Purpose |
|------|---------|
| `main.py` | Python FastAPI server — receives webhooks, stores state, serves data |
| `requirements.txt` | Python dependencies |
| `Procfile` | Tells Railway how to start the server |
| `.env.example` | Environment variable template |
| `netlify_polling.js` | Add to your Netlify HTML — polls backend every 10s |
| `.gitignore` | Keeps secrets out of git |

---

## What Updates in Real Time

When a **Coach's alert** fires → dashboard updates:
- ✅ **Trending box** (UP / DOWN + Regression: Bull/Bear)
- ✅ **9/21 EMA Cross** row in Overview tab
- ✅ **Overall Bias** signal

When an **EWO alert** fires → dashboard updates:
- ✅ **EWO tab** timeframe bars and values
- ✅ **Alert banner** (orange, auto-dismisses in 8s) on first-bar signals
- ✅ **EWO Signal** row in Overview tab

---

*IWHF — Not Financial Advice 💀*
