/* AUREUS Multi-Coin TP / SL Voice & Sound Notification Engine */

const ALERT_STORAGE_KEY = "aureus_tp_alerts_v1";
const ALERT_PREFS_KEY = "aureus_alert_prefs_v1";

const alertState = {
  alerts: loadStoredAlerts(),
  prefs: loadAlertPrefs(),
  history: [],
  latestPrices: {},
  audioCtx: null,
};

function loadStoredAlerts() {
  try {
    const raw = JSON.parse(localStorage.getItem(ALERT_STORAGE_KEY) || "[]");
    if (Array.isArray(raw)) return raw;
  } catch (_) {}
  return [];
}

function saveStoredAlerts() {
  localStorage.setItem(ALERT_STORAGE_KEY, JSON.stringify(alertState.alerts));
}

function loadAlertPrefs() {
  try {
    const raw = JSON.parse(localStorage.getItem(ALERT_PREFS_KEY) || "null");
    if (raw && typeof raw === "object") return raw;
  } catch (_) {}
  return {
    soundMode: "both", // "both" | "voice" | "chime" | "mute"
    almostPct: 0.35,
  };
}

function saveAlertPrefs() {
  localStorage.setItem(ALERT_PREFS_KEY, JSON.stringify(alertState.prefs));
}

function ensureAudioContext() {
  const Ctx = window.AudioContext || window.webkitAudioContext;
  if (!Ctx) return null;
  if (!alertState.audioCtx) {
    alertState.audioCtx = new Ctx();
  }
  if (alertState.audioCtx.state === "suspended") {
    alertState.audioCtx.resume().catch(() => {});
  }
  return alertState.audioCtx;
}

function playToneSequence(notes) {
  const ctx = ensureAudioContext();
  if (!ctx) return;
  const now = ctx.currentTime;
  notes.forEach(({ freq, start, dur, type = "sine", gain = 0.22 }) => {
    const osc = ctx.createOscillator();
    const g = ctx.createGain();
    osc.type = type;
    osc.frequency.setValueAtTime(freq, now + start);
    g.gain.setValueAtTime(0.001, now + start);
    g.gain.exponentialRampToValueAtTime(gain, now + start + 0.02);
    g.gain.exponentialRampToValueAtTime(0.0001, now + start + dur);
    osc.connect(g);
    g.connect(ctx.destination);
    osc.start(now + start);
    osc.stop(now + start + dur + 0.02);
  });
}

function playAlertChime(kind) {
  if (alertState.prefs.soundMode === "mute" || alertState.prefs.soundMode === "voice") return;
  if (kind === "ALMOST_HIT") {
    playToneSequence([
      { freq: 659.25, start: 0.0, dur: 0.18, type: "triangle", gain: 0.2 },
      { freq: 880.0, start: 0.2, dur: 0.25, type: "triangle", gain: 0.22 },
    ]);
  } else if (kind === "TP_HIT") {
    playToneSequence([
      { freq: 523.25, start: 0.0, dur: 0.16, type: "sine", gain: 0.22 },
      { freq: 659.25, start: 0.16, dur: 0.16, type: "sine", gain: 0.22 },
      { freq: 783.99, start: 0.32, dur: 0.32, type: "sine", gain: 0.25 },
    ]);
  } else if (kind === "TP_SUCCESS") {
    playToneSequence([
      { freq: 523.25, start: 0.0, dur: 0.14, type: "triangle", gain: 0.24 },
      { freq: 659.25, start: 0.14, dur: 0.14, type: "triangle", gain: 0.24 },
      { freq: 783.99, start: 0.28, dur: 0.14, type: "triangle", gain: 0.24 },
      { freq: 1046.5, start: 0.42, dur: 0.45, type: "triangle", gain: 0.28 },
    ]);
  } else if (kind === "SL_HIT") {
    playToneSequence([
      { freq: 349.23, start: 0.0, dur: 0.22, type: "sawtooth", gain: 0.15 },
      { freq: 246.94, start: 0.26, dur: 0.34, type: "sawtooth", gain: 0.16 },
    ]);
  }
}

function speakAlert(message) {
  if (alertState.prefs.soundMode === "mute" || alertState.prefs.soundMode === "chime") return;
  if (!("speechSynthesis" in window)) return;
  try {
    window.speechSynthesis.cancel();
    const utter = new SpeechSynthesisUtterance(message);
    utter.rate = 1.02;
    utter.pitch = 1.0;
    utter.volume = 1.0;
    window.speechSynthesis.speak(utter);
  } catch (_) {}
}

function sendBrowserNotification(title, body) {
  if (!("Notification" in window)) return;
  if (Notification.permission === "granted") {
    try {
      new Notification(title, { body, silent: false });
    } catch (_) {}
  }
}

function showToastNotification({ kind, badge, title, body, symbol }) {
  const stack = document.getElementById("toastStack");
  if (!stack) return;

  const toast = document.createElement("div");
  const toneClass =
    kind === "TP_SUCCESS" ? "toast-success" :
    kind === "TP_HIT" ? "toast-hit" :
    kind === "ALMOST_HIT" ? "toast-almost" :
    "toast-sl";

  toast.className = `toast-card ${toneClass}`;
  toast.innerHTML = `
    <div class="toast-top">
      <span class="toast-badge">${badge}</span>
      <span class="mono toast-sym">${symbol}</span>
      <button type="button" class="toast-close" aria-label="Dismiss">&times;</button>
    </div>
    <div class="toast-title">${title}</div>
    <div class="toast-body">${body}</div>
  `;
  toast.querySelector(".toast-close").addEventListener("click", () => toast.remove());
  stack.prepend(toast);

  // Auto-dismiss after 14s (keep TP_SUCCESS slightly longer)
  setTimeout(() => {
    if (toast.isConnected) toast.remove();
  }, kind === "TP_SUCCESS" ? 18000 : 12000);
}

function fireNotification({ kind, badge, title, body, voiceText, symbol }) {
  playAlertChime(kind);
  speakAlert(voiceText);
  showToastNotification({ kind, badge, title, body, symbol });
  sendBrowserNotification(`${badge} — ${symbol}`, `${title}. ${body}`);

  const nowStr = new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
  alertState.history.unshift({ time: nowStr, kind, badge, symbol, title, body });
  alertState.history = alertState.history.slice(0, 20);
  renderAlertHistory();
}

function fmtAlertNum(v) {
  if (v === null || v === undefined || Number.isNaN(Number(v))) return "--";
  const n = Number(v);
  const d = n >= 100 ? 2 : (n >= 1 ? 4 : 6);
  return n.toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d });
}

function spokenCoinName(sym) {
  const s = sym.toUpperCase().replace("USDT", "").replace("USD", "");
  if (s === "BTC") return "Bitcoin";
  if (s === "ETH") return "Ethereum";
  if (s === "SOL") return "Solana";
  if (s === "GOLD" || s === "XAU" || s === "PAXG") return "Gold";
  return s;
}

function addTpAlert({ symbol, side, tp1, tp2 = null, tp3 = null, sl = null, almostPct = null }) {
  ensureAudioContext();
  const sym = symbol.trim().toUpperCase().replace(/[^A-Z0-9]/g, "");
  if (!sym || !tp1 || Number.isNaN(Number(tp1))) return null;
  const normSym = (sym === "GOLD" || sym === "XAUUSD" || sym.endsWith("USDT") || sym.endsWith("USD"))
    ? (sym === "XAUUSD" ? "GOLD" : sym)
    : `${sym}USDT`;

  const targets = [];
  if (tp1 && Number(tp1) > 0) targets.push({ label: "TP1", price: Number(tp1), almostFired: false, hitFired: false });
  if (tp2 && Number(tp2) > 0) targets.push({ label: "TP2", price: Number(tp2), almostFired: false, hitFired: false });
  if (tp3 && Number(tp3) > 0) targets.push({ label: "TP3", price: Number(tp3), almostFired: false, hitFired: false });

  const alertObj = {
    id: `al_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`,
    symbol: normSym,
    side: side.toUpperCase() === "BUY" ? "BUY" : "SELL",
    targets,
    sl: sl && Number(sl) > 0 ? Number(sl) : null,
    slHitFired: false,
    almostPct: Number(almostPct) > 0 ? Number(almostPct) : (alertState.prefs.almostPct || 0.35),
    status: "WATCHING", // WATCHING | ALMOST_HIT | TP_HIT | HIT_SUCCESSFULLY | SL_HIT
    active: true,
    createdAt: new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }),
  };

  alertState.alerts.unshift(alertObj);
  saveStoredAlerts();
  renderAlertsUI();
  pollAlertPrices();

  showToastNotification({
    kind: "TP_HIT",
    badge: "ALERT ARMED",
    symbol: normSym,
    title: `Tracking ${alertObj.side} TPs for ${normSym}`,
    body: `Targets: ${targets.map((t) => `${t.label} $${fmtAlertNum(t.price)}`).join(" → ")} (Almost-hit within ${alertObj.almostPct}%)`,
  });
  return alertObj;
}

function evaluateAlertsWithPrice(symbol, livePrice) {
  if (!livePrice || Number.isNaN(Number(livePrice))) return;
  const price = Number(livePrice);
  alertState.latestPrices[symbol] = price;
  let dirty = false;

  alertState.alerts.forEach((al) => {
    if (!al.active || al.symbol !== symbol) return;
    if (al.status === "HIT_SUCCESSFULLY" || al.status === "SL_HIT") return;

    const isBuy = al.side === "BUY";
    const coinSpoken = spokenCoinName(al.symbol);

    // 1. Check Stop-Loss first
    if (al.sl && !al.slHitFired) {
      const slBreached = isBuy ? (price <= al.sl) : (price >= al.sl);
      if (slBreached) {
        al.slHitFired = true;
        al.status = "SL_HIT";
        dirty = true;
        fireNotification({
          kind: "SL_HIT",
          badge: "STOP-LOSS HIT",
          symbol: al.symbol,
          title: `Stop-Loss Hit at $${fmtAlertNum(al.sl)}`,
          body: `Live price reached $${fmtAlertNum(price)} (${al.side} trade stopped out).`,
          voiceText: `Warning! Stop loss hit on ${coinSpoken} at ${fmtAlertNum(al.sl)}.`,
        });
        return;
      }
    }

    // 2. Check each TP target (TP1, TP2, TP3)
    const totalTargets = al.targets.length;
    al.targets.forEach((t, idx) => {
      if (t.hitFired) return;
      const isFinal = idx === totalTargets - 1;
      const hit = isBuy ? (price >= t.price) : (price <= t.price);

      if (hit) {
        t.hitFired = true;
        t.almostFired = true;
        dirty = true;

        if (isFinal) {
          al.status = "HIT_SUCCESSFULLY";
          fireNotification({
            kind: "TP_SUCCESS",
            badge: "TP HIT SUCCESSFULLY",
            symbol: al.symbol,
            title: `${t.label} Hit Successfully ($${fmtAlertNum(t.price)})!`,
            body: `All Take Profits reached on ${al.symbol} at live price $${fmtAlertNum(price)}. Trade cycle complete!`,
            voiceText: `Congratulations! ${coinSpoken} ${t.label} Take Profit hit successfully at ${fmtAlertNum(t.price)}. All targets reached!`,
          });
        } else {
          al.status = "TP_HIT";
          fireNotification({
            kind: "TP_HIT",
            badge: `${t.label} HIT`,
            symbol: al.symbol,
            title: `${t.label} Reached at $${fmtAlertNum(t.price)}`,
            body: `Live price $${fmtAlertNum(price)}. Consider booking partial profit & moving SL to breakeven.`,
            voiceText: `Take Profit ${idx + 1} hit on ${coinSpoken} at ${fmtAlertNum(t.price)}. Consider moving stop loss to breakeven.`,
          });
        }
        return;
      }

      // Check ALMOST HIT (within almostPct% before reaching TP)
      if (!t.almostFired) {
        const distPct = Math.abs(t.price - price) / price * 100.0;
        const approachingCorrectSide = isBuy ? (price < t.price) : (price > t.price);
        if (approachingCorrectSide && distPct <= al.almostPct) {
          t.almostFired = true;
          if (al.status === "WATCHING") al.status = "ALMOST_HIT";
          dirty = true;
          fireNotification({
            kind: "ALMOST_HIT",
            badge: `${t.label} ALMOST HIT`,
            symbol: al.symbol,
            title: `${t.label} Almost Hit (${distPct.toFixed(2)}% away)`,
            body: `${al.symbol} live at $${fmtAlertNum(price)} — approaching ${t.label} target $${fmtAlertNum(t.price)}.`,
            voiceText: `Attention! ${coinSpoken} ${t.label} is almost hit. Target is ${fmtAlertNum(t.price)}, current price is ${fmtAlertNum(price)}.`,
          });
        }
      }
    });
  });

  if (dirty) saveStoredAlerts();
  renderAlertsUI();
}

async function pollAlertPrices() {
  const activeSymbols = [...new Set(
    alertState.alerts
      .filter((a) => a.active && a.status !== "HIT_SUCCESSFULLY" && a.status !== "SL_HIT")
      .map((a) => a.symbol)
  )];
  if (!activeSymbols.length) return;

  try {
    const res = await fetch(`/api/watchlist-prices?symbols=${encodeURIComponent(activeSymbols.join(","))}`);
    if (!res.ok) return;
    const data = await res.json();
    const map = data.prices || {};
    Object.entries(map).forEach(([sym, info]) => {
      if (info && info.price) {
        evaluateAlertsWithPrice(sym, info.price);
      }
    });
  } catch (_) {}
}

function renderAlertHistory() {
  const wrap = document.getElementById("alertHistoryList");
  if (!wrap) return;
  if (!alertState.history.length) {
    wrap.innerHTML = `<div class="alert-empty">No alerts triggered yet. Arm a TP or click a Test button above.</div>`;
    return;
  }
  wrap.innerHTML = alertState.history.map((h) => {
    const cls = h.kind === "TP_SUCCESS" ? "tag-green" : (h.kind === "TP_HIT" ? "tag-green" : (h.kind === "ALMOST_HIT" ? "tag-gold" : "tag-red"));
    return `
      <div class="alert-hist-row">
        <span class="mono alert-hist-time">${h.time}</span>
        <span class="tag ${cls}">${h.badge}</span>
        <span class="alert-hist-msg"><strong>${h.symbol}</strong> — ${h.title}</span>
      </div>
    `;
  }).join("");
}

function renderAlertsUI() {
  const activeCount = alertState.alerts.filter((a) => a.active && a.status !== "HIT_SUCCESSFULLY" && a.status !== "SL_HIT").length;
  const countBadge = document.getElementById("headerAlertCount");
  if (countBadge) countBadge.textContent = `${activeCount} Active`;

  const list = document.getElementById("armedAlertsList");
  if (!list) return;

  if (!alertState.alerts.length) {
    list.innerHTML = `<div class="alert-empty">No TP alerts armed yet. Click <strong>"Track Plan TPs"</strong> or add BTC / GOLD / any coin above.</div>`;
    return;
  }

  list.innerHTML = alertState.alerts.map((al) => {
    const liveP = alertState.latestPrices[al.symbol];
    const nextT = al.targets.find((t) => !t.hitFired) || al.targets[al.targets.length - 1];
    let distText = "Live price syncing...";
    if (liveP && nextT) {
      const distPct = ((nextT.price - liveP) / liveP * 100);
      distText = `Live: $${fmtAlertNum(liveP)} · Next ${nextT.label}: ${distPct >= 0 ? "+" : ""}${distPct.toFixed(2)}%`;
    }

    const statusMap = {
      WATCHING: ["WATCHING", "tag-cyan"],
      ALMOST_HIT: ["ALMOST HIT", "tag-gold"],
      TP_HIT: ["TP HIT", "tag-green"],
      HIT_SUCCESSFULLY: ["HIT SUCCESSFULLY", "tag-green"],
      SL_HIT: ["SL HIT", "tag-red"],
    };
    const [stLabel, stCls] = statusMap[al.status] || ["WATCHING", "tag-cyan"];

    const targetsHtml = al.targets.map((t) => {
      const st = t.hitFired ? "hit" : (t.almostFired ? "almost" : "");
      return `<span class="tp-chip ${st}">${t.label}: $${fmtAlertNum(t.price)}${t.hitFired ? " ✓" : (t.almostFired ? " ⏳" : "")}</span>`;
    }).join("");

    return `
      <div class="armed-card ${al.status}">
        <div class="armed-top">
          <div class="armed-left">
            <span class="plan-side-badge ${al.side}">${al.side}</span>
            <strong class="mono">${al.symbol}</strong>
            <span class="tag ${stCls}">${stLabel}</span>
          </div>
          <div class="armed-actions">
            <button type="button" class="mini-btn" data-reset-id="${al.id}" title="Reset alert">Reset</button>
            <button type="button" class="mini-btn danger" data-del-id="${al.id}" title="Remove">&times;</button>
          </div>
        </div>
        <div class="armed-dist mono">${distText}</div>
        <div class="armed-chips">
          ${targetsHtml}
          ${al.sl ? `<span class="tp-chip sl">SL: $${fmtAlertNum(al.sl)}</span>` : ""}
        </div>
      </div>
    `;
  }).join("");

  list.querySelectorAll("[data-del-id]").forEach((btn) => {
    btn.addEventListener("click", () => {
      alertState.alerts = alertState.alerts.filter((a) => a.id !== btn.dataset.delId);
      saveStoredAlerts();
      renderAlertsUI();
    });
  });

  list.querySelectorAll("[data-reset-id]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = alertState.alerts.find((a) => a.id === btn.dataset.resetId);
      if (!target) return;
      target.status = "WATCHING";
      target.slHitFired = false;
      target.targets.forEach((t) => { t.almostFired = false; t.hitFired = false; });
      saveStoredAlerts();
      renderAlertsUI();
    });
  });
}

function initAlertCenter() {
  const modeSel = document.getElementById("alertSoundMode");
  if (modeSel) {
    modeSel.value = alertState.prefs.soundMode || "both";
    modeSel.addEventListener("change", (e) => {
      alertState.prefs.soundMode = e.target.value;
      saveAlertPrefs();
      ensureAudioContext();
    });
  }

  const desktopBtn = document.getElementById("enableDesktopNotifBtn");
  if (desktopBtn) {
    const syncDesktopBtn = () => {
      if (!("Notification" in window)) {
        desktopBtn.textContent = "Popups N/A";
        desktopBtn.disabled = true;
      } else if (Notification.permission === "granted") {
        desktopBtn.textContent = "Desktop Popups: ON";
        desktopBtn.classList.add("enabled");
      } else {
        desktopBtn.textContent = "Enable Desktop Popups";
      }
    };
    syncDesktopBtn();
    desktopBtn.addEventListener("click", async () => {
      ensureAudioContext();
      if ("Notification" in window) {
        await Notification.requestPermission();
        syncDesktopBtn();
      }
    });
  }

  const headerBtn = document.getElementById("headerAlertBtn");
  if (headerBtn) {
    headerBtn.addEventListener("click", () => {
      ensureAudioContext();
      if (window.openAccordionPanel) window.openAccordionPanel("alertCenterPanel");
      document.getElementById("alertCenterPanel")?.scrollIntoView({ behavior: "smooth", block: "center" });
    });
  }

  // Test buttons for all 3 TP states (Almost Hit, TP Hit, Hit Successfully)
  document.getElementById("testAlmostHitBtn")?.addEventListener("click", () => {
    ensureAudioContext();
    const sym = (window.state?.asset) || "BTCUSDT";
    const cur = window.state?.data?.analysis?.current_price || 46450;
    const tp = window.state?.data?.analysis?.plans?.primary?.tp1 || (cur * 0.992);
    fireNotification({
      kind: "ALMOST_HIT",
      badge: "TP1 ALMOST HIT",
      symbol: sym,
      title: `TP1 Almost Hit (0.20% away)`,
      body: `${sym} approaching TP1 target $${fmtAlertNum(tp)} — get ready to manage your trade!`,
      voiceText: `Attention! ${spokenCoinName(sym)} TP 1 is almost hit at ${fmtAlertNum(tp)}.`,
    });
  });

  document.getElementById("testTpHitBtn")?.addEventListener("click", () => {
    ensureAudioContext();
    const sym = (window.state?.asset) || "BTCUSDT";
    const tp = window.state?.data?.analysis?.plans?.primary?.tp1 || 45900;
    fireNotification({
      kind: "TP_HIT",
      badge: "TP1 HIT",
      symbol: sym,
      title: `TP1 Reached at $${fmtAlertNum(tp)}`,
      body: `Take Profit 1 hit on ${sym}. Secure partial profit & move SL to breakeven.`,
      voiceText: `Take Profit 1 hit on ${spokenCoinName(sym)} at ${fmtAlertNum(tp)}.`,
    });
  });

  document.getElementById("testTpSuccessBtn")?.addEventListener("click", () => {
    ensureAudioContext();
    const sym = (window.state?.asset) || "BTCUSDT";
    const tp = window.state?.data?.analysis?.plans?.primary?.tp3 || 41020;
    fireNotification({
      kind: "TP_SUCCESS",
      badge: "TP HIT SUCCESSFULLY",
      symbol: sym,
      title: `All TPs Hit Successfully ($${fmtAlertNum(tp)})!`,
      body: `Congratulations! Final Take Profit reached on ${sym}. Trade cycle complete!`,
      voiceText: `Congratulations! ${spokenCoinName(sym)} Take Profit hit successfully at ${fmtAlertNum(tp)}. All targets reached!`,
    });
  });

  // Manual quick-add alert form
  document.getElementById("addAlertForm")?.addEventListener("submit", (e) => {
    e.preventDefault();
    const sym = document.getElementById("alertCoinInput").value;
    const side = document.getElementById("alertSideSelect").value;
    const tp1 = document.getElementById("alertTp1Input").value;
    const tp2 = document.getElementById("alertTp2Input").value;
    const tp3 = document.getElementById("alertTp3Input").value;
    const sl = document.getElementById("alertSlInput").value;
    const almostPct = document.getElementById("alertAlmostPctInput").value;

    const added = addTpAlert({ symbol: sym, side, tp1, tp2, tp3, sl, almostPct });
    if (added) {
      document.getElementById("alertTp1Input").value = "";
      document.getElementById("alertTp2Input").value = "";
      document.getElementById("alertTp3Input").value = "";
      document.getElementById("alertSlInput").value = "";
    }
  });

  // One-click "Track Suggested Plan TPs" button (always uses active >=94% global signal!)
  document.getElementById("trackPlanAlertsBtn")?.addEventListener("click", () => {
    const a = window.state?.data?.analysis;
    const plan = window.getActiveLockedPlan ? window.getActiveLockedPlan() : null;
    if (!a || !plan) {
      showToastNotification({
        kind: "ALMOST_HIT",
        badge: "TRENDLINE + RSI GATE",
        symbol: window.state?.asset || "GOLD",
        title: "No Active Signal Selected Yet",
        body: "Select a Primary (≥85%) or Alternate (75–84%) signal from the Signal Tabs, or enter your own levels in the Custom Entry Calculator.",
      });
      return;
    }
    addTpAlert({
      symbol: window.state.asset,
      side: plan.side,
      tp1: plan.tp1,
      tp2: plan.tp2,
      tp3: plan.tp3,
      sl: plan.stop_loss,
      almostPct: document.getElementById("alertAlmostPctInput")?.value || 0.35,
    });
  });

  renderAlertsUI();
  renderAlertHistory();
  pollAlertPrices();
  setInterval(pollAlertPrices, 3000);
}

// Expose API for app.js WebSocket & custom entry integration
window.AureusAlerts = {
  init: initAlertCenter,
  addTpAlert,
  evaluatePrice: evaluateAlertsWithPrice,
  ensureAudioContext,
};
