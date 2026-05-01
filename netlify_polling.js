/**
 * IWHF Dashboard — Webhook Polling Module
 * =========================================
 * Add this script block to your IWHF_Trading_Dashboard.html
 * (paste before the closing </body> tag, after your existing <script>).
 *
 * Replace BACKEND_URL with your Railway deployment URL.
 */

// ── CONFIG ────────────────────────────────────────────────────────
const BACKEND_URL = 'https://your-railway-app.up.railway.app';  // ← replace this
const POLL_INTERVAL_MS = 10000;  // poll every 10 seconds

let pollingTimer = null;

// ── POLL COACHES ALERT ─────────────────────────────────────────────
async function pollCoachesAlert(ticker) {
    try {
        const res  = await fetch(`${BACKEND_URL}/api/state/coaches/${ticker}`);
        const json = await res.json();
        if (json.status === 'ok' && json.data) {
            applyCoachesData(json.data);
        }
    } catch (e) {
        console.warn('[IWHF] Could not reach webhook backend:', e.message);
    }
}

// ── POLL EWO ALERT ─────────────────────────────────────────────────
async function pollEWOAlert(ticker) {
    try {
        const res  = await fetch(`${BACKEND_URL}/api/state/ewo/${ticker}`);
        const json = await res.json();
        if (json.status === 'ok' && json.timeframes) {
            applyEWOData(json.timeframes);
        }
    } catch (e) {
        console.warn('[IWHF] EWO poll error:', e.message);
    }
}

// ── APPLY COACHES DATA TO DASHBOARD UI ────────────────────────────
function applyCoachesData(data) {
    // Update Trending box
    const trendDir = document.getElementById('trendingDir');
    const trendSub = document.getElementById('trendingSub');
    if (trendDir) {
        trendDir.innerText   = data.trending;
        trendDir.style.color = data.trending === 'UP' ? '#00C853' : '#ff4444';
    }
    if (trendSub) {
        trendSub.innerText = 'Regression: ' + data.regression;
    }

    // Update signal summary rows if the Overview tab is active
    const sigRegression = document.getElementById('sigRegression');
    if (sigRegression) {
        sigRegression.innerText   = data.regression + 'trend';
        sigRegression.className   = data.trending === 'UP' ? 'sig-green' : 'sig-red';
    }

    // Flash a subtle highlight on the trending box to show it just updated
    const trendBox = document.querySelector('.trending-box');
    if (trendBox) {
        trendBox.style.boxShadow = '0 0 12px rgba(0,200,83,0.5)';
        setTimeout(() => trendBox.style.boxShadow = 'none', 1500);
    }

    console.log(`[IWHF Coaches] ${data.ticker} | ${data.signal} | $${data.price} | ${data.trending}`);
}

// ── APPLY EWO DATA TO DASHBOARD UI ────────────────────────────────
function applyEWOData(timeframes) {
    // Only visually updates if the EWO tab is currently active.
    // The data is always stored so it renders correctly when tab is opened.
    window._ewoData = timeframes;  // cache for renderTabContent to use

    // Show alert banner if there's a first-bar signal
    for (const [tf, data] of Object.entries(timeframes)) {
        if (data.first_bar && data.alert_msg) {
            showEWOAlertBanner(data.alert_msg);
            break;
        }
    }

    // If EWO tab is currently showing, re-render it with fresh data
    if (typeof activeTab !== 'undefined' && activeTab === 'ewo') {
        renderTabContent();
    }
}

// ── EWO ALERT BANNER ──────────────────────────────────────────────
function showEWOAlertBanner(message) {
    const existing = document.getElementById('ewoAlertBanner');
    if (existing) existing.remove();

    const banner = document.createElement('div');
    banner.id = 'ewoAlertBanner';
    banner.style.cssText = `
        position: fixed; top: 16px; left: 50%; transform: translateX(-50%);
        background: #1a0800; border: 1px solid #f97316; border-radius: 10px;
        padding: 10px 16px; font-size: 12px; color: #fb923c;
        display: flex; align-items: center; gap: 8px; z-index: 9999;
        box-shadow: 0 4px 24px rgba(249,115,22,0.3); max-width: 360px;
    `;
    banner.innerHTML = `<span style="width:8px;height:8px;border-radius:50%;background:#f97316;display:inline-block;animation:alertpulse 1.2s infinite;flex-shrink:0"></span><span>${message}</span>`;
    document.body.appendChild(banner);

    // Auto-dismiss after 8 seconds
    setTimeout(() => banner.remove(), 8000);
}

// ── START / STOP POLLING ───────────────────────────────────────────
function startPolling(ticker) {
    stopPolling();
    // Poll immediately, then on interval
    pollCoachesAlert(ticker);
    pollEWOAlert(ticker);
    pollingTimer = setInterval(() => {
        pollCoachesAlert(currentTicker);
        pollEWOAlert(currentTicker);
    }, POLL_INTERVAL_MS);
    console.log(`[IWHF] Polling backend for ${ticker} every ${POLL_INTERVAL_MS/1000}s`);
}

function stopPolling() {
    if (pollingTimer) {
        clearInterval(pollingTimer);
        pollingTimer = null;
    }
}

// ── HOOK INTO EXISTING updateAppData ──────────────────────────────
// Wraps the existing function so polling restarts on every ticker change.
const _originalUpdateAppData = updateAppData;
window.updateAppData = async function(val) {
    await _originalUpdateAppData(val);
    const ticker = val.toUpperCase().replace('$','').trim();
    startPolling(ticker);
};

// Start polling immediately for the default ticker
startPolling('TSLA');
