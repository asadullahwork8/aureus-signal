/* AUREUS Signal Intelligence Dashboard - Frontend Logic */

const DEFAULT_WATCHLIST = ["GOLD", "BTCUSDT", "ETHUSDT", "SOLUSDT"];

const state = {
  asset: "GOLD",
  exchange: "spot_xau",
  market: "futures",
  mode: "intraday",
  timeframe: "15m",
  activeSignalTab: "primary", // "primary" | "alternate" | "all" | "hittps" | "bydate" | "trends"
  selectedSignalId: null,     // user-picked signal ID
  selectedDateIso: null,      // active date tab in "By Date" view
  calcSide: "SELL",
  newsFilter: "ALL",
  watchlist: loadWatchlist(),
  data: null,
  customEval: null,
};
window.state = state;

const CHART_OVERLAYS_KEY = "aureus_chart_overlays_v6";
const DEFAULT_CHART_OVERLAYS = {
  chkTpSl: true,
  chkVwap: false,
  chkEmas: false,
  chkSupertrend: false,
  chkVp: false,
  chkPatterns: false,
  chkStructure: false,
};

function loadChartOverlays() {
  try {
    const raw = JSON.parse(localStorage.getItem(CHART_OVERLAYS_KEY) || "null");
    if (raw && typeof raw === "object") {
      return { ...DEFAULT_CHART_OVERLAYS, ...raw };
    }
  } catch (_) {}
  return { ...DEFAULT_CHART_OVERLAYS };
}

function saveChartOverlays() {
  const prefs = {};
  Object.keys(DEFAULT_CHART_OVERLAYS).forEach((id) => {
    const el = document.getElementById(id);
    prefs[id] = el ? !!el.checked : DEFAULT_CHART_OVERLAYS[id];
  });
  localStorage.setItem(CHART_OVERLAYS_KEY, JSON.stringify(prefs));
}

function applySavedOverlayCheckboxes() {
  const prefs = loadChartOverlays();
  Object.entries(prefs).forEach(([id, checked]) => {
    const el = document.getElementById(id);
    if (el) el.checked = !!checked;
  });
}

const PINNED_PRIMARY_KEY = "aureus_pinned_primary_v1";

function getPinnedSignalKey() {
  return `${state.asset}:${state.exchange}`;
}

function loadPinnedSignalsMap() {
  try {
    const raw = JSON.parse(localStorage.getItem(PINNED_PRIMARY_KEY) || "{}");
    if (raw && typeof raw === "object") return raw;
  } catch (_) {}
  return {};
}

function savePinnedSignalsMap(map) {
  try {
    localStorage.setItem(PINNED_PRIMARY_KEY, JSON.stringify(map));
  } catch (_) {}
}

function setPinnedPrimarySignal(sigObj) {
  if (!sigObj || !sigObj.plan) return;
  const map = loadPinnedSignalsMap();
  map[getPinnedSignalKey()] = JSON.parse(JSON.stringify(sigObj));
  savePinnedSignalsMap(map);
}

function getOrPinPrimarySignal(a) {
  if (!a) return null;
  const key = getPinnedSignalKey();
  const map = loadPinnedSignalsMap();
  const pinned = map[key];

  // If a signal is ALREADY pinned in the main Primary tab, NEVER change it until user selects another!
  if (pinned && pinned.has_active_signal && pinned.plan) {
    // Sync only live hit progress & daily count if the same signal_id is in fresh server response
    const freshMatch = (Array.isArray(a.all_signals) ? a.all_signals : []).find(
      (s) => s.signal_id === pinned.signal_id
    );
    if (freshMatch && freshMatch.progress) {
      const p = pinned.progress || { tp1Hit: false, tp2Hit: false, tp3Hit: false, tp4Hit: false, slHit: false, status: "ACTIVE" };
      const fp = freshMatch.progress;
      p.tp1Hit = !!(p.tp1Hit || fp.tp1Hit);
      p.tp2Hit = !!(p.tp2Hit || fp.tp2Hit);
      p.tp3Hit = !!(p.tp3Hit || fp.tp3Hit);
      p.tp4Hit = !!(p.tp4Hit || fp.tp4Hit);
      p.slHit = !!(p.slHit || (!p.tp1Hit && fp.slHit));
      if (p.tp4Hit || fp.status === "COMPLETED") p.status = "COMPLETED";
      else if (p.slHit) p.status = "STOPPED";
      else if (fp.status === "BE_CLOSED") p.status = "BE_CLOSED";
      pinned.progress = p;
      map[key] = pinned;
      savePinnedSignalsMap(map);
    }
    pinned.daily_count = a.shared_signal?.daily_count ?? pinned.daily_count ?? 0;
    pinned.is_pinned = true;
    return pinned;
  }

  // Otherwise, pin the #1 highest-accuracy Primary (>=85%) signal automatically!
  const freshPrimary = a.shared_signal;
  if (freshPrimary && freshPrimary.has_active_signal && freshPrimary.plan) {
    const copy = JSON.parse(JSON.stringify(freshPrimary));
    copy.is_pinned = true;
    map[key] = copy;
    savePinnedSignalsMap(map);
    return copy;
  }
  return freshPrimary || null;
}

function getSharedOfficialSignal(a) {
  if (!a) return null;
  // If viewing Alternate (75-84%) tab, show the Alternate plan without overwriting the pinned Primary!
  if (state.activeSignalTab === "alternate") {
    return a.alternate_signal || null;
  }
  // Main Primary tab ALWAYS holds the pinned highest-accuracy signal until user explicitly selects another!
  return getOrPinPrimarySignal(a);
}

window.getActiveLockedPlan = () => {
  const sig = getSharedOfficialSignal(state.data?.analysis);
  return (sig && sig.has_active_signal && sig.plan) ? sig.plan : null;
};

function updateLiveSharedProgress(livePrice) {
  const a = state.data?.analysis;
  const sig = getSharedOfficialSignal(a);
  if (!livePrice || !sig || !sig.plan) return;
  const plan = sig.plan;
  const prog = sig.progress || (sig.progress = { tp1Hit: false, tp2Hit: false, tp3Hit: false, tp4Hit: false, slHit: false, status: "ACTIVE" });
  if (prog.status === "COMPLETED" || prog.status === "STOPPED" || prog.status === "BE_CLOSED") return;

  const p = Number(livePrice);
  const isBuy = plan.side === "BUY";
  let changed = false;

  if (!prog.tp1Hit && (isBuy ? p <= plan.stop_loss : p >= plan.stop_loss)) {
    prog.slHit = true;
    prog.status = "STOPPED";
    changed = true;
  } else {
    if (!prog.tp1Hit && (isBuy ? p >= plan.tp1 : p <= plan.tp1)) { prog.tp1Hit = true; changed = true; }
    if (!prog.tp2Hit && (isBuy ? p >= plan.tp2 : p <= plan.tp2)) { prog.tp2Hit = true; changed = true; }
    if (!prog.tp3Hit && (isBuy ? p >= plan.tp3 : p <= plan.tp3)) { prog.tp3Hit = true; changed = true; }
    if (plan.tp4 && !prog.tp4Hit && (isBuy ? p >= plan.tp4 : p <= plan.tp4)) {
      prog.tp4Hit = true;
      prog.status = "COMPLETED";
      changed = true;
    }
  }

  if (changed) {
    if (sig.is_pinned) {
      setPinnedPrimarySignal(sig);
    }
    renderSignalAndPlan(a);
  }
}

let chart = null;
let candleSeries = null;
let ema20Series = null;
let ema50Series = null;
let ema200Series = null;
let vwapSeries = null;
let supertrendSeries = null;
let patternShapeSeries = [];
let activePriceLines = [];
let livePriceLine = null;

// Synchronized RSI (14) Sub-Pane only (MACD & Stoch RSI removed)
let rsiChart = null, rsiSeries = null;
let isSyncingRange = false;
let hasFittedCurrentView = false;
let lastCandleTimes = [];

let binanceWs = null;
let lastCandle = null;
let prevSpotGold = null;
let prevBinanceLive = null;
let prevBybitLive = null;
let liveSpotGoldPrice = null;

function loadWatchlist() {
  try {
    const saved = JSON.parse(localStorage.getItem("aureus_watchlist") || "null");
    if (Array.isArray(saved) && saved.length > 0) return saved;
  } catch (_) {}
  return [...DEFAULT_WATCHLIST];
}

function saveWatchlist() {
  localStorage.setItem("aureus_watchlist", JSON.stringify(state.watchlist));
}

function fmtPrice(val, decimals = 2) {
  if (val === null || val === undefined || Number.isNaN(Number(val))) return "--";
  return Number(val).toLocaleString("en-US", {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  });
}

function fmtCompactUsd(val) {
  if (val === null || val === undefined) return "--";
  const n = Number(val);
  if (n >= 1e9) return `$${(n / 1e9).toFixed(2)}B`;
  if (n >= 1e6) return `$${(n / 1e6).toFixed(1)}M`;
  if (n >= 1e3) return `$${(n / 1e3).toFixed(1)}K`;
  return `$${n.toFixed(0)}`;
}

function fmtFunding(val) {
  if (val === null || val === undefined) return "N/A";
  const pct = Number(val) * 100;
  return `${pct >= 0 ? "+" : ""}${pct.toFixed(4)}%`;
}

function flashEl(el, newVal, prevVal) {
  if (!el || prevVal === null || prevVal === undefined || newVal === prevVal) return;
  el.classList.remove("flash-up", "flash-down");
  void el.offsetWidth;
  el.classList.add(newVal > prevVal ? "flash-up" : "flash-down");
  setTimeout(() => el.classList.remove("flash-up", "flash-down"), 650);
}

function updateLiveGauge(livePrice) {
  const a = state.data?.analysis;
  if (!a || a.error || !livePrice) return;
  const dec = a.price_decimals ?? 2;
  const s1 = a.support_resistance?.supports?.[0]?.price;
  const r1 = a.support_resistance?.resistances?.[0]?.price;
  const plan = getSharedOfficialSignal(a)?.plan;
  if (!s1 || !r1 || r1 <= s1) return;

  const pct = Math.max(0, Math.min(100, ((livePrice - s1) / (r1 - s1)) * 100));
  document.getElementById("gaugeFill").style.width = `${pct.toFixed(1)}%`;
  document.getElementById("gaugeMarker").style.left = `${pct.toFixed(1)}%`;
  document.getElementById("gaugeS1").textContent = `S1: $${fmtPrice(s1, dec)}`;
  document.getElementById("gaugeNow").textContent = `NOW: $${fmtPrice(livePrice, dec)}`;
  document.getElementById("gaugeR1").textContent = `R1: $${fmtPrice(r1, dec)}`;

  const distEl = document.getElementById("gaugeDistance");
  if (plan && plan.entry_zone) {
    const [zLow, zHigh] = plan.entry_zone;
    if (livePrice >= zLow && livePrice <= zHigh) {
      distEl.textContent = `IN ${plan.side} ENTRY ZONE!`;
      distEl.style.color = plan.side === "SELL" ? "#ef4444" : "#10b981";
    } else {
      const target = plan.entry_mid;
      const diff = target - livePrice;
      const diffPct = (diff / livePrice) * 100;
      const sign = diff >= 0 ? "+" : "";
      distEl.textContent = `${sign}$${fmtPrice(diff, dec)} (${sign}${diffPct.toFixed(2)}%) to ${plan.side} Zone`;
      distEl.style.color = "#f5b942";
    }
  } else {
    const sig = getSharedOfficialSignal(a);
    const scPct = sig?.setup_score ?? a.sniper?.gate?.confluence_score ?? 0;
    distEl.textContent = `STANDBY (${scPct}% · Primary ≥85% / Alt 75–84%)`;
    distEl.style.color = "#f5b942";
  }
}

function applyLivePriceToChartAndGauge(price, dec = 2) {
  if (!price || Number.isNaN(Number(price))) return;
  const p = Number(price);

  const chartPill = document.getElementById("chartLivePrice");
  if (chartPill) chartPill.textContent = `$${fmtPrice(p, dec)}`;
  const srCur = document.getElementById("srCurrentPrice");
  if (srCur) srCur.textContent = `$${fmtPrice(p, dec)}`;

  updateLiveGauge(p);
  updateLiveSharedProgress(p);

  // Preserve exact user viewport while updating live price & candle!
  const savedRange = (chart && hasFittedCurrentView) ? chart.timeScale().getVisibleLogicalRange() : null;

  // Update the live current price line on the graph
  if (candleSeries && document.getElementById("chkTpSl")?.checked) {
    if (livePriceLine) {
      try { candleSeries.removePriceLine(livePriceLine); } catch (_) {}
      livePriceLine = null;
    }
    livePriceLine = candleSeries.createPriceLine({
      price: p,
      color: "#38bdf8",
      lineWidth: 2,
      lineStyle: LightweightCharts.LineStyle.Solid,
      axisLabelVisible: true,
      title: `LIVE`,
    });
  }

  // Live-update the latest candlestick on the graph WITHOUT sliding the user's viewport!
  if (lastCandle && candleSeries) {
    lastCandle = {
      ...lastCandle,
      high: Math.max(lastCandle.high, p),
      low: Math.min(lastCandle.low, p),
      close: p,
    };
    candleSeries.update(lastCandle);
    if (savedRange && chart) {
      isSyncingRange = true;
      try { chart.timeScale().setVisibleLogicalRange(savedRange); } catch (_) {}
      if (rsiChart) {
        try { rsiChart.timeScale().setVisibleLogicalRange(savedRange); } catch (_) {}
      }
      isSyncingRange = false;
    }
  }
}

function updateLiveBanner(spotGold, tickers, serverTimeUtc) {
  const isGold = state.asset === "GOLD";
  const dec = state.data?.analysis?.price_decimals ?? 2;

  if (serverTimeUtc) {
    document.getElementById("liveTickClock").textContent = serverTimeUtc;
  }

  // 1. Live Spot Gold (XAU/USD) & Left Hero Sync
  const bTick = (state.market === "futures" && tickers?.binance_futures)
    ? tickers.binance_futures
    : (tickers?.binance_spot || tickers?.binance_futures);
  const byTick = isGold
    ? (tickers?.bybit_xaut_futures || tickers?.bybit_futures || tickers?.bybit_spot)
    : (tickers?.bybit_futures || tickers?.bybit_spot);

  if (spotGold && spotGold.available && spotGold.price) {
    liveSpotGoldPrice = Number(spotGold.price);
  }

  // Left Hero always shows the LIVE price matching the active chart feed (Spot XAU/USD for Gold default, or active coin!)
  const heroLabel = document.getElementById("liveHeroLabel");
  let heroPrice = null;
  if (isGold && (state.exchange === "spot_xau" || state.exchange === "gold_fiat")) {
    if (heroLabel) heroLabel.textContent = "LIVE GOLD SPOT (XAU/USD)";
    heroPrice = liveSpotGoldPrice;
  } else if (!isGold) {
    if (heroLabel) heroLabel.textContent = `LIVE ${state.asset} (${state.exchange.toUpperCase()})`;
    heroPrice = (state.exchange === "bybit" ? byTick?.last : bTick?.last) || bTick?.last || byTick?.last;
  } else {
    if (heroLabel) heroLabel.textContent = `LIVE GOLD (${state.exchange.toUpperCase()} · SPOT XAU $${fmtPrice(liveSpotGoldPrice, 2)})`;
    heroPrice = (state.exchange.startsWith("bybit") ? byTick?.last : bTick?.last) || liveSpotGoldPrice;
  }

  if (heroPrice) {
    const p = Number(heroPrice);
    const spotEl = document.getElementById("liveSpotGoldPrice");
    spotEl.textContent = `$${fmtPrice(p, dec)}`;
    flashEl(spotEl, p, prevSpotGold);
    if (prevSpotGold !== null && p !== prevSpotGold) {
      const diff = p - prevSpotGold;
      const dEl = document.getElementById("liveSpotDelta");
      dEl.textContent = `${diff >= 0 ? "▲ +" : "▼ "}${diff.toFixed(dec)}`;
      dEl.className = `live-tick-delta mono ${diff >= 0 ? "text-green" : "text-red"}`;
    }
    prevSpotGold = p;

    // Keep KPI Card 1 synced too
    const kpi1 = document.getElementById("kpiFiatPrice");
    if (kpi1 && isGold && liveSpotGoldPrice) {
      kpi1.textContent = `$${fmtPrice(liveSpotGoldPrice, 2)}`;
    }

    // Sync LEFT LIVE PRICE -> LIVE POSITION GAUGE -> LIVE CHART CANDLE!
    if (state.exchange === "spot_xau" || state.exchange === "gold_fiat" || state.exchange.startsWith("bybit")) {
      applyLivePriceToChartAndGauge(p, dec);
    }
    if (window.AureusAlerts && isGold && state.exchange === "spot_xau") {
      window.AureusAlerts.evaluatePrice("GOLD", p);
    }
  }

  if (spotGold && spotGold.available) {
    const mktEl = document.getElementById("forexMarketStatus");
    const isOpen = spotGold.forex_market_status === "OPEN";
    mktEl.textContent = spotGold.forex_market_status || "LIVE";
    mktEl.className = `market-status-pill ${isOpen ? "open" : "closed"}`;

    if (isGold && spotGold.bid && spotGold.ask) {
      document.getElementById("liveBidAsk").textContent =
        `XAU/USD Bid: $${fmtPrice(spotGold.bid, 2)} · Ask: $${fmtPrice(spotGold.ask, 2)} · Spread: $${fmtPrice(spotGold.spread, 2)} (${spotGold.source})`;
    } else if (!isGold && bTick) {
      document.getElementById("liveBidAsk").textContent =
        `24h High: $${fmtPrice(bTick.high24h, dec)} · Low: $${fmtPrice(bTick.low24h, dec)} · Vol: ${fmtCompactUsd(bTick.turnover24h)}`;
    }
  }

  // 2. Binance Live Chip
  if (bTick && bTick.last) {
    document.getElementById("liveBinanceSym").textContent = bTick.symbol || "PAXG/USDT";
    const bEl = document.getElementById("liveBinancePrice");
    bEl.textContent = `$${fmtPrice(bTick.last, dec)}`;
    flashEl(bEl, bTick.last, prevBinanceLive);
    prevBinanceLive = bTick.last;
    if (isGold && liveSpotGoldPrice) {
      const diff = bTick.last - liveSpotGoldPrice;
      document.getElementById("liveBinanceDiff").textContent = `vs XAU/USD: ${diff >= 0 ? "+" : ""}$${diff.toFixed(2)}`;
    } else {
      document.getElementById("liveBinanceDiff").textContent = `24h: ${bTick.change24h_pct >= 0 ? "+" : ""}${bTick.change24h_pct}%`;
    }
  }

  // 3. Bybit Live Chip
  if (byTick && byTick.last) {
    document.getElementById("liveBybitSym").textContent = byTick.symbol || "XAUT/USDT";
    const byEl = document.getElementById("liveBybitPrice");
    byEl.textContent = `$${fmtPrice(byTick.last, dec)}`;
    flashEl(byEl, byTick.last, prevBybitLive);
    prevBybitLive = byTick.last;
    if (isGold && liveSpotGoldPrice) {
      const diff = byTick.last - liveSpotGoldPrice;
      document.getElementById("liveBybitDiff").textContent = `vs XAU/USD: ${diff >= 0 ? "+" : ""}$${diff.toFixed(2)}`;
    } else {
      document.getElementById("liveBybitDiff").textContent = `24h: ${byTick.change24h_pct >= 0 ? "+" : ""}${byTick.change24h_pct}%`;
    }
  }

  // 4. COMEX Futures Benchmark Chip
  const gf = state.data?.macro?.gold_fiat;
  if (gf && gf.available) {
    document.getElementById("liveComexPrice").textContent = `$${fmtPrice(gf.price, 2)}`;
    if (liveSpotGoldPrice) {
      const basis = gf.price - liveSpotGoldPrice;
      document.getElementById("liveComexDiff").textContent = `Basis vs Spot: ${basis >= 0 ? "+" : ""}$${basis.toFixed(2)}`;
    } else {
      document.getElementById("liveComexDiff").textContent = `As of ${gf.as_of}`;
    }
  }
}

function connectBinanceWebSocket() {
  if (binanceWs) {
    try { binanceWs.close(); } catch (_) {}
    binanceWs = null;
  }
  const sym = (state.asset === "GOLD" ? "PAXGUSDT" : state.asset).toLowerCase();
  const wsUrl = state.market === "futures"
    ? `wss://fstream.binance.com/ws/${sym}@aggTrade`
    : `wss://stream.binance.com:9443/ws/${sym}@aggTrade`;

  const wsTag = document.getElementById("binanceWsTag");
  wsTag.textContent = "CONNECTING";

  try {
    binanceWs = new WebSocket(wsUrl);
    binanceWs.onopen = () => {
      wsTag.textContent = "LIVE WS";
      wsTag.className = "ws-tag";
    };
    binanceWs.onmessage = (evt) => {
      try {
        const msg = JSON.parse(evt.data);
        const price = parseFloat(msg.p);
        if (!price || Number.isNaN(price)) return;
        const dec = state.data?.analysis?.price_decimals ?? 2;

        // Update Binance Live Chip
        const bEl = document.getElementById("liveBinancePrice");
        bEl.textContent = `$${fmtPrice(price, dec)}`;
        flashEl(bEl, price, prevBinanceLive);

        // Update Binance KPI Card too
        const kpiB = document.getElementById("kpiBinancePrice");
        if (kpiB) kpiB.textContent = `$${fmtPrice(price, dec)}`;

        if (state.asset === "GOLD" && liveSpotGoldPrice) {
          const diff = price - liveSpotGoldPrice;
          document.getElementById("liveBinanceDiff").textContent = `vs XAU/USD: ${diff >= 0 ? "+" : ""}$${diff.toFixed(2)}`;
        }

        // If user is viewing Binance chart, update Left Hero + Chart + Live Candle + Gauge in lockstep!
        if (state.exchange === "binance") {
          const spotEl = document.getElementById("liveSpotGoldPrice");
          if (spotEl) {
            spotEl.textContent = `$${fmtPrice(price, dec)}`;
            flashEl(spotEl, price, prevBinanceLive);
          }
          applyLivePriceToChartAndGauge(price, dec);
        }
        // Feed tick-by-tick WebSocket price directly into TP Alert Engine too!
        if (window.AureusAlerts && state.exchange === "binance") {
          window.AureusAlerts.evaluatePrice(state.asset, price);
        }
        prevBinanceLive = price;
      } catch (_) {}
    };
    binanceWs.onerror = () => {
      wsTag.textContent = "POLL";
      wsTag.className = "ws-tag live-poll";
    };
    binanceWs.onclose = () => {
      if (wsTag.textContent === "LIVE WS") {
        wsTag.textContent = "POLL";
        wsTag.className = "ws-tag live-poll";
      }
    };
  } catch (_) {
    wsTag.textContent = "POLL";
    wsTag.className = "ws-tag live-poll";
  }
}

async function pollLivePrice() {
  try {
    const res = await fetch(`/api/live-price?asset=${encodeURIComponent(state.asset)}`);
    if (!res.ok) return;
    const data = await res.json();
    updateLiveBanner(data.spot_gold, data.tickers, data.server_time_utc);
  } catch (_) {}
}

function drawVolumeProfileCanvas() {
  const canvas = document.getElementById("vpCanvas");
  const container = document.getElementById("chartContainer");
  if (!canvas || !container || !candleSeries) return;

  const dpr = window.devicePixelRatio || 1;
  const w = container.clientWidth;
  const h = container.clientHeight;
  canvas.width = Math.floor(w * dpr);
  canvas.height = Math.floor(h * dpr);
  const ctx = canvas.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, w, h);

  if (!document.getElementById("chkVp")?.checked) return;
  const vp = state.data?.analysis?.chart_indicators?.volume_profile;
  if (!vp || !Array.isArray(vp.bins) || !vp.bins.length) return;

  const rightScalePad = 68; // leave space for LightweightCharts right price axis
  const maxBarW = Math.min(115, w * 0.16);
  const rightEdge = w - rightScalePad;

  vp.bins.forEach((b) => {
    const yTop = candleSeries.priceToCoordinate(b.price_high);
    const yBot = candleSeries.priceToCoordinate(b.price_low);
    if (yTop === null || yBot === null) return;
    const top = Math.min(yTop, yBot);
    const barH = Math.max(2, Math.abs(yBot - yTop) - 1);
    const totalW = (b.pct_of_max / 100.0) * maxBarW;
    if (totalW < 1) return;

    const buyRatio = b.total_vol > 0 ? (b.buy_vol / b.total_vol) : 0.5;
    const buyW = totalW * buyRatio;
    const sellW = totalW - buyW;

    if (b.is_poc) {
      ctx.fillStyle = "rgba(245, 185, 66, 0.55)";
      ctx.fillRect(rightEdge - totalW, top, totalW, barH);
      // POC horizontal subtle hairline
      ctx.strokeStyle = "rgba(245, 185, 66, 0.45)";
      ctx.setLineDash([4, 4]);
      ctx.beginPath();
      ctx.moveTo(0, top + barH / 2);
      ctx.lineTo(rightEdge, top + barH / 2);
      ctx.stroke();
      ctx.setLineDash([]);
    } else {
      const alpha = b.in_va ? 0.34 : 0.16;
      ctx.fillStyle = `rgba(16, 185, 129, ${alpha})`;
      ctx.fillRect(rightEdge - totalW, top, buyW, barH);
      ctx.fillStyle = `rgba(239, 68, 68, ${alpha})`;
      ctx.fillRect(rightEdge - sellW, top, sellW, barH);
    }
  });
}

function makeSubChart(elId) {
  const el = document.getElementById(elId);
  const c = LightweightCharts.createChart(el, {
    layout: {
      background: { type: "solid", color: "#0b111d" },
      textColor: "#8a9bb5",
      fontFamily: "JetBrains Mono, monospace",
      fontSize: 10,
    },
    grid: {
      vertLines: { color: "rgba(30, 42, 64, 0.4)" },
      horzLines: { color: "rgba(30, 42, 64, 0.4)" },
    },
    rightPriceScale: { borderColor: "#1e2a40", minimumWidth: 66 },
    timeScale: {
      borderColor: "#1e2a40",
      timeVisible: true,
      secondsVisible: false,
      visible: true,
      shiftVisibleRangeOnNewBar: false,
    },
    crosshair: { mode: LightweightCharts.CrosshairMode.Normal },
  });
  const ro = new ResizeObserver(() => {
    c.applyOptions({ width: el.clientWidth, height: el.clientHeight });
  });
  ro.observe(el);
  return c;
}

function syncTimeScales(source, targets) {
  source.timeScale().subscribeVisibleLogicalRangeChange((range) => {
    if (isSyncingRange || !range) return;
    isSyncingRange = true;
    targets.forEach((t) => {
      try { t.timeScale().setVisibleLogicalRange(range); } catch (_) {}
    });
    drawVolumeProfileCanvas();
    isSyncingRange = false;
  });
}

function initChart() {
  const container = document.getElementById("chartContainer");
  chart = LightweightCharts.createChart(container, {
    layout: {
      background: { type: "solid", color: "#0b111d" },
      textColor: "#8a9bb5",
      fontFamily: "JetBrains Mono, monospace",
      fontSize: 11,
    },
    grid: {
      vertLines: { color: "rgba(30, 42, 64, 0.55)" },
      horzLines: { color: "rgba(30, 42, 64, 0.55)" },
    },
    crosshair: {
      mode: LightweightCharts.CrosshairMode.Normal,
    },
    rightPriceScale: {
      borderColor: "#1e2a40",
      minimumWidth: 66,
    },
    timeScale: {
      borderColor: "#1e2a40",
      timeVisible: true,
      secondsVisible: false,
      shiftVisibleRangeOnNewBar: false,
    },
  });

  candleSeries = chart.addCandlestickSeries({
    upColor: "#10b981",
    downColor: "#ef4444",
    borderUpColor: "#10b981",
    borderDownColor: "#ef4444",
    wickUpColor: "#10b981",
    wickDownColor: "#ef4444",
  });

  ema20Series = chart.addLineSeries({ color: "#f5b942", lineWidth: 1.5, priceLineVisible: false, lastValueVisible: false, visible: false });
  ema50Series = chart.addLineSeries({ color: "#38bdf8", lineWidth: 1.5, priceLineVisible: false, lastValueVisible: false, visible: false });
  ema200Series = chart.addLineSeries({ color: "#a78bfa", lineWidth: 1.5, priceLineVisible: false, lastValueVisible: false, visible: false });
  vwapSeries = chart.addLineSeries({ color: "#22d3ee", lineWidth: 2, lineStyle: LightweightCharts.LineStyle.Dashed, priceLineVisible: false, lastValueVisible: true, title: "VWAP", visible: false });
  supertrendSeries = chart.addLineSeries({ color: "#10b981", lineWidth: 2, priceLineVisible: false, lastValueVisible: false, title: "Supertrend", visible: false });

  // Sub-Pane: RSI (14) only (MACD & Stoch RSI removed)
  rsiChart = makeSubChart("rsiChartContainer");
  rsiSeries = rsiChart.addLineSeries({ color: "#a78bfa", lineWidth: 2, priceLineVisible: false });
  rsiSeries.createPriceLine({ price: 70, color: "rgba(239, 68, 68, 0.55)", lineWidth: 1, lineStyle: LightweightCharts.LineStyle.Dashed, axisLabelVisible: true, title: "OB" });
  rsiSeries.createPriceLine({ price: 30, color: "rgba(16, 185, 129, 0.55)", lineWidth: 1, lineStyle: LightweightCharts.LineStyle.Dashed, axisLabelVisible: true, title: "OS" });

  // Sync zoom & scroll cleanly between Main Chart and RSI
  syncTimeScales(chart, [rsiChart]);
  syncTimeScales(rsiChart, [chart]);

  chart.subscribeCrosshairMove((param) => {
    const ohlcEl = document.getElementById("chartOhlc");
    if (!param || !param.time || !param.seriesData) return;
    const bar = param.seriesData.get(candleSeries);
    if (!bar) return;
    const dec = state.data?.analysis?.price_decimals ?? 2;
    ohlcEl.innerHTML = `O <span class="text-gold">${fmtPrice(bar.open, dec)}</span> &nbsp; H <span class="text-green">${fmtPrice(bar.high, dec)}</span> &nbsp; L <span class="text-red">${fmtPrice(bar.low, dec)}</span> &nbsp; C <span>${fmtPrice(bar.close, dec)}</span>`;
  });

  const ro = new ResizeObserver(() => {
    chart.applyOptions({ width: container.clientWidth, height: container.clientHeight });
    drawVolumeProfileCanvas();
  });
  ro.observe(container);
}

function clearPatternShapes() {
  for (const s of patternShapeSeries) {
    try { chart.removeSeries(s); } catch (_) {}
  }
  patternShapeSeries = [];
}

function clearPriceLines() {
  for (const line of activePriceLines) {
    try { candleSeries.removePriceLine(line); } catch (_) {}
  }
  activePriceLines = [];
  if (livePriceLine) {
    try { candleSeries.removePriceLine(livePriceLine); } catch (_) {}
    livePriceLine = null;
  }
}

function addLine(price, color, title, style = LightweightCharts.LineStyle.Dashed, lineWidth = 1) {
  if (!price || Number.isNaN(Number(price))) return;
  const line = candleSeries.createPriceLine({
    price: Number(price),
    color,
    lineWidth,
    lineStyle: style,
    axisLabelVisible: true,
    title,
  });
  activePriceLines.push(line);
}

function renderChartOverlays() {
  if (!state.data || !state.data.analysis || state.data.analysis.error) return;
  const a = state.data.analysis;

  const showTpSl = document.getElementById("chkTpSl")?.checked ?? true;
  const showSt = document.getElementById("chkSupertrend")?.checked ?? false;
  const showEmas = document.getElementById("chkEmas")?.checked ?? false;
  const showVwap = document.getElementById("chkVwap")?.checked ?? false;
  const showPatterns = document.getElementById("chkPatterns")?.checked ?? false;
  const showStructure = document.getElementById("chkStructure")?.checked ?? false;

  ema20Series.applyOptions({ visible: showEmas });
  ema50Series.applyOptions({ visible: showEmas });
  ema200Series.applyOptions({ visible: showEmas });
  if (vwapSeries) vwapSeries.applyOptions({ visible: showVwap });
  if (supertrendSeries) supertrendSeries.applyOptions({ visible: showSt });

  clearPriceLines();
  clearPatternShapes();

  // 1. Official Global Shared Signal TP1 / TP2 / TP3 / TP4 / SL / Entry & Live Price
  if (showTpSl) {
    const sig = getSharedOfficialSignal(a);
    const src = state.customEval || ((sig && sig.has_active_signal) ? sig.plan : null);
    const liveP = lastCandle?.close || a.current_price;
    if (liveP) {
      livePriceLine = candleSeries.createPriceLine({
        price: Number(liveP),
        color: "#38bdf8",
        lineWidth: 2,
        lineStyle: LightweightCharts.LineStyle.Solid,
        axisLabelVisible: true,
        title: "LIVE",
      });
    }
    if (src) {
      const entryP = src.entry_price || src.entry_mid;
      const prefix = state.customEval ? "MY " : "";
      addLine(entryP, "#f5b942", `${prefix}${src.side}`, LightweightCharts.LineStyle.Dashed, 2);
      addLine(src.stop_loss, "#ef4444", `${prefix}SL`, LightweightCharts.LineStyle.Solid, 2);
      addLine(src.tp1, "#22c55e", `${prefix}TP1`, LightweightCharts.LineStyle.Dashed, 2);
      addLine(src.tp2, "#10b981", `${prefix}TP2`, LightweightCharts.LineStyle.Dashed, 1);
      addLine(src.tp3, "#059669", `${prefix}TP3 >3R`, LightweightCharts.LineStyle.Solid, 2);
      if (src.tp4) addLine(src.tp4, "#34d399", `${prefix}TP4`, LightweightCharts.LineStyle.Dotted, 1);
    }
  }

  const patData = a.patterns || {};

  // 2. Draw Visual Chart Pattern Shapes ONLY when user explicitly enables Patterns
  if (showPatterns && Array.isArray(patData.shapes)) {
    patData.shapes.forEach((shape) => {
      if (!shape.points || shape.points.length < 2) return;
      const lineStyle = shape.style === "dashed"
        ? LightweightCharts.LineStyle.Dashed
        : LightweightCharts.LineStyle.Solid;
      const s = chart.addLineSeries({
        color: shape.color || "#f59e0b",
        lineWidth: shape.width || 2,
        lineStyle,
        priceLineVisible: false,
        lastValueVisible: false,
        crosshairMarkerVisible: false,
      });
      const uniq = [];
      let lastT = -1;
      shape.points.forEach((pt) => {
        if (pt.time > lastT) {
          uniq.push(pt);
          lastT = pt.time;
        }
      });
      if (uniq.length >= 2) {
        s.setData(uniq);
        patternShapeSeries.push(s);
      } else {
        chart.removeSeries(s);
      }
    });
  }

  // 3. Smart-Money Structure Markers ONLY when user explicitly enables BOS/CHoCH
  if (showStructure && Array.isArray(patData.markers)) {
    candleSeries.setMarkers(patData.markers);
  } else {
    candleSeries.setMarkers([]);
  }

  // 4. Render Volume Profile (VPVR) Canvas Overlay ONLY when user explicitly enables Vol Profile
  setTimeout(drawVolumeProfileCanvas, 40);
}

function updateExchangeOptionsForAsset() {
  const sel = document.getElementById("exchangeSelect");
  const isGold = state.asset === "GOLD";
  if (isGold) {
    sel.innerHTML = `
      <option value="spot_xau">Spot Gold (XAU/USD Live)</option>
      <option value="binance">Binance (PAXG/USDT)</option>
      <option value="bybit">Bybit (PAXG/USDT)</option>
      <option value="bybit_xaut">Bybit (XAUT/USDT)</option>
      <option value="gold_fiat">COMEX Futures (GC=F)</option>
    `;
  } else {
    sel.innerHTML = `
      <option value="binance">Binance (${state.asset})</option>
      <option value="bybit">Bybit (${state.asset})</option>
    `;
    if (state.exchange === "spot_xau" || state.exchange === "bybit_xaut" || state.exchange === "gold_fiat") {
      state.exchange = "binance";
    }
  }
  sel.value = state.exchange;
}

function renderWatchlist() {
  const wrap = document.getElementById("watchlistPills");
  wrap.innerHTML = "";
  state.watchlist.forEach((sym) => {
    const btn = document.createElement("div");
    btn.className = `coin-pill ${state.asset === sym ? "active" : ""}`;
    btn.innerHTML = `<span>${sym === "GOLD" ? "GOLD (XAU / PAXG)" : sym}</span>` +
      (sym !== "GOLD" ? `<span class="remove-x" title="Remove">&times;</span>` : "");
    btn.addEventListener("click", (e) => {
      if (e.target.classList.contains("remove-x")) {
        state.watchlist = state.watchlist.filter((c) => c !== sym);
        saveWatchlist();
        if (state.asset === sym) {
          state.asset = "GOLD";
          hasFittedCurrentView = false;
        }
        updateExchangeOptionsForAsset();
        renderWatchlist();
        fetchDashboard();
        return;
      }
      state.asset = sym;
      hasFittedCurrentView = false;
      state.customEval = null;
      document.getElementById("customResult").classList.add("hidden");
      updateExchangeOptionsForAsset();
      renderWatchlist();
      fetchDashboard();
    });
    wrap.appendChild(btn);
  });
}

function renderKpis(payload) {
  const { tickers, macro, news, analysis } = payload;
  const dec = analysis?.price_decimals ?? 2;

  // 1. Live Spot Gold (XAU/USD) in KPI Card 1 (clearer than static GC=F)
  const sg = macro?.spot_gold || {};
  const gf = macro?.gold_fiat || {};
  if (sg.available && sg.price) {
    document.getElementById("kpiFiatPrice").textContent = `$${fmtPrice(sg.price, 2)}`;
    const gfTag = document.getElementById("kpiFiatTrend");
    gfTag.textContent = sg.forex_market_status === "OPEN" ? "LIVE SPOT" : "PRE-OPEN";
    gfTag.className = `tag ${sg.forex_market_status === "OPEN" ? "tag-green" : "tag-gold"}`;
    document.getElementById("kpiFiatSub").textContent = gf.available
      ? `COMEX GC=F: $${fmtPrice(gf.price, 2)} (${gf.change_pct >= 0 ? "+" : ""}${gf.change_pct}%)`
      : `Spot XAU/USD (${sg.source})`;
  } else {
    document.getElementById("kpiFiatPrice").textContent = gf.available ? `$${fmtPrice(gf.price, 2)}` : "--";
    const gfTag = document.getElementById("kpiFiatTrend");
    gfTag.textContent = gf.available ? `${gf.change_pct >= 0 ? "+" : ""}${gf.change_pct}%` : "N/A";
    gfTag.className = `tag ${gf.change_pct >= 0 ? "tag-green" : "tag-red"}`;
    document.getElementById("kpiFiatSub").textContent = gf.available ? `30D: $${fmtPrice(gf.low_30d, 0)}–$${fmtPrice(gf.high_30d, 0)} (${gf.as_of})` : "COMEX Benchmark";
  }

  // 2. Binance
  const bSpot = tickers?.binance_spot;
  const bFut = tickers?.binance_futures;
  const bMain = state.market === "futures" && bFut ? bFut : (bSpot || bFut);
  document.getElementById("kpiBinanceTitle").textContent = `Binance ${bMain?.symbol || ""}`;
  document.getElementById("kpiBinancePrice").textContent = bMain ? `$${fmtPrice(bMain.last, dec)}` : "N/A";
  const bTag = document.getElementById("kpiBinanceChg");
  if (bMain && bMain.change24h_pct !== null) {
    bTag.textContent = `${bMain.change24h_pct >= 0 ? "+" : ""}${bMain.change24h_pct}%`;
    bTag.className = `tag ${bMain.change24h_pct >= 0 ? "tag-green" : "tag-red"}`;
  } else {
    bTag.textContent = "--";
  }
  document.getElementById("kpiBinanceSub").textContent = bFut
    ? `Fund: ${fmtFunding(bFut.funding_rate)} · OI: ${fmtCompactUsd(bFut.open_interest_usd)}`
    : `24h Vol: ${fmtCompactUsd(bSpot?.turnover24h)}`;

  // 3. Bybit
  const byFut = state.exchange === "bybit_xaut" && tickers?.bybit_xaut_futures
    ? tickers.bybit_xaut_futures
    : (tickers?.bybit_futures || tickers?.bybit_xaut_futures || tickers?.bybit_spot);
  document.getElementById("kpiBybitTitle").textContent = `Bybit ${byFut?.symbol || ""}`;
  document.getElementById("kpiBybitPrice").textContent = byFut ? `$${fmtPrice(byFut.last, dec)}` : "N/A";
  const byTag = document.getElementById("kpiBybitChg");
  if (byFut && byFut.change24h_pct !== null) {
    byTag.textContent = `${byFut.change24h_pct >= 0 ? "+" : ""}${byFut.change24h_pct}%`;
    byTag.className = `tag ${byFut.change24h_pct >= 0 ? "tag-green" : "tag-red"}`;
  } else {
    byTag.textContent = "--";
  }
  document.getElementById("kpiBybitSub").textContent = byFut?.funding_rate !== null && byFut?.funding_rate !== undefined
    ? `Fund: ${fmtFunding(byFut.funding_rate)} · OI: ${fmtCompactUsd(byFut.open_interest_usd)}`
    : `24h Vol: ${fmtCompactUsd(byFut?.turnover24h)}`;

  // 4. DXY
  const dxy = macro?.dxy || {};
  document.getElementById("kpiDxyPrice").textContent = dxy.available ? fmtPrice(dxy.price, 2) : "--";
  const dxyTag = document.getElementById("kpiDxyTrend");
  dxyTag.textContent = dxy.trend || "--";
  dxyTag.className = `tag ${dxy.trend === "BULLISH" ? "tag-red" : (dxy.trend === "BEARISH" ? "tag-green" : "tag-gold")}`;
  document.getElementById("kpiDxySub").textContent = dxy.available
    ? (dxy.trend === "BULLISH" ? "Strong USD → Bearish Gold" : "Weak USD → Bullish Gold")
    : "Inverse Gold Driver";

  // 5. US 10Y
  const tnx = macro?.us10y || {};
  document.getElementById("kpiTnxPrice").textContent = tnx.available ? `${fmtPrice(tnx.price, 2)}%` : "--";
  const tnxTag = document.getElementById("kpiTnxTrend");
  tnxTag.textContent = tnx.available ? (tnx.price >= 4.75 ? "HIGH" : tnx.trend) : "--";
  tnxTag.className = `tag ${tnx.price >= 4.75 ? "tag-red" : "tag-gold"}`;
  document.getElementById("kpiTnxSub").textContent = tnx.available ? `30D Range: ${fmtPrice(tnx.low_30d, 2)}%–${fmtPrice(tnx.high_30d, 2)}%` : "Rate Pressure";

  // 6. News Sentiment
  const ns = news?.sentiment_score ?? 0;
  document.getElementById("kpiNewsScore").textContent = `${ns >= 0 ? "+" : ""}${ns}`;
  const nTag = document.getElementById("kpiNewsTag");
  nTag.textContent = news?.sentiment_label || "NEUTRAL";
  nTag.className = `tag ${news?.sentiment_label === "BULLISH" ? "tag-green" : (news?.sentiment_label === "BEARISH" ? "tag-red" : "tag-gold")}`;
  const c = news?.counts || {};
  document.getElementById("kpiNewsSub").textContent = `${c.bearish || 0} Bear · ${c.bullish || 0} Bull · ${c.high_impact || 0} High-Impact`;
}

function renderSupportResistance(a) {
  const dec = a.price_decimals ?? 2;
  document.getElementById("srCurrentPrice").textContent = `$${fmtPrice(a.current_price, dec)}`;

  const resWrap = document.getElementById("resistanceList");
  resWrap.innerHTML = (a.support_resistance?.resistances || [])
    .slice()
    .reverse()
    .map((r) => `
      <div class="sr-row res">
        <div class="sr-left">
          <span class="sr-code text-red">${r.code} &middot; ${r.strength}</span>
          <span class="sr-desc">${r.label}</span>
        </div>
        <div class="sr-right">
          <div class="sr-price mono">$${fmtPrice(r.price, dec)}</div>
          <div class="sr-zone mono">+${r.distance_pct}% (${fmtPrice(r.zone_low, dec)}–${fmtPrice(r.zone_high, dec)})</div>
        </div>
      </div>
    `).join("");

  const supWrap = document.getElementById("supportList");
  supWrap.innerHTML = (a.support_resistance?.supports || [])
    .map((s) => `
      <div class="sr-row sup">
        <div class="sr-left">
          <span class="sr-code text-green">${s.code} &middot; ${s.strength}</span>
          <span class="sr-desc">${s.label}</span>
        </div>
        <div class="sr-right">
          <div class="sr-price mono">$${fmtPrice(s.price, dec)}</div>
          <div class="sr-zone mono">-${s.distance_pct}% (${fmtPrice(s.zone_low, dec)}–${fmtPrice(s.zone_high, dec)})</div>
        </div>
      </div>
    `).join("");
}

function renderProjectedHighs(a) {
  const dec = a.price_decimals ?? 2;
  const ph = a.projected_highs || {};
  const list = [ph.immediate_high, ph.stretch_high, ph.breakout_high].filter(Boolean);
  document.getElementById("projectedHighCards").innerHTML = list.map((item) => `
    <div class="high-card">
      <div class="high-card-top">
        <span class="high-label">${item.label}</span>
        <span class="high-price mono">$${fmtPrice(item.price, dec)}</span>
      </div>
      <div class="high-note">${item.note}</div>
    </div>
  `).join("");

  document.getElementById("reasonList").innerHTML = (a.reasons || [])
    .map((r) => `<li>${r}</li>`)
    .join("");
}

function renderIntradayStrip(a) {
  const intra = a.intraday || {};
  const sess = intra.session || {};
  const dec = a.price_decimals ?? 2;
  const isIntra = a.mode === "intraday";

  const strip = document.getElementById("intradayStrip");
  strip.classList.toggle("active-intraday", isIntra);

  const statusPill = document.getElementById("intraModeStatusPill");
  statusPill.textContent = isIntra ? "INTRADAY ACTIVE (SAME-DAY)" : "SWING ACTIVE (MULTI-DAY)";
  statusPill.className = `tag ${isIntra ? "tag-cyan" : "tag-gold"}`;

  const quickBtn = document.getElementById("quickIntradayToggleBtn");
  quickBtn.textContent = isIntra ? "Switch to Swing →" : "Switch to Intraday →";

  document.getElementById("sessionName").textContent = sess.session_name || "--";
  const qEl = document.getElementById("sessionQuality");
  qEl.textContent = sess.quality || "--";
  qEl.className = `tag tag-${sess.quality_tone || "gold"}`;
  document.getElementById("sessionClocks").textContent = `${sess.utc_time || "--"} · ${sess.pkt_time || "--"}`;
  document.getElementById("sessionAdvice").textContent = sess.advice || "";

  document.getElementById("intraVwap").textContent = intra.vwap ? `$${fmtPrice(intra.vwap, dec)}` : "--";
  document.getElementById("intraVwapBias").textContent = intra.vwap_bias || "--";
  document.getElementById("intraPdh").textContent = intra.pdh ? `$${fmtPrice(intra.pdh, dec)}` : "--";
  document.getElementById("intraPdl").textContent = intra.pdl ? `$${fmtPrice(intra.pdl, dec)}` : "--";

  if (intra.day_high && intra.day_low) {
    document.getElementById("intraDayRange").textContent = `$${fmtPrice(intra.day_high, dec)} / $${fmtPrice(intra.day_low, dec)}`;
  } else {
    document.getElementById("intraDayRange").textContent = "--";
  }
  document.getElementById("intraDayOpen").textContent = intra.day_open ? `Open: $${fmtPrice(intra.day_open, dec)}` : "Open: --";

  if (intra.asia_high && intra.asia_low) {
    document.getElementById("intraAsiaRange").textContent = `$${fmtPrice(intra.asia_high, dec)} / $${fmtPrice(intra.asia_low, dec)}`;
  } else {
    document.getElementById("intraAsiaRange").textContent = "Pending";
  }
}

function renderSignalAndPlan(a) {
  const dec = a.price_decimals ?? 2;
  const sc = a.scores;
  const isIntra = a.mode === "intraday";
  document.getElementById("confidenceBadge").textContent = `CONF ${sc.confidence}%`;

  const modeBadge = document.getElementById("signalModeBadge");
  modeBadge.textContent = isIntra ? "INTRADAY" : "SWING";
  modeBadge.className = `tag ${isIntra ? "tag-cyan" : "tag-gold"}`;
  document.getElementById("calcModeBadge").textContent = isIntra ? "Intraday (Tight SL/TP)" : "Swing (Multi-Day SL/TP)";

  const banner = document.getElementById("biasBanner");
  banner.className = `bias-banner ${sc.bias}`;
  document.getElementById("biasTitle").textContent = `${sc.bias} BIAS (${sc.composite >= 0 ? "+" : ""}${sc.composite})`;
  document.getElementById("biasSub").textContent = sc.action_summary;

  const bd = sc.breakdown;
  const w = sc.weights || { technical: 0.4, momentum: 0.2, macro_derivatives: 0.2, news_sentiment: 0.2 };
  const factors = [
    { name: `Trendline + EMA (${Math.round(w.technical * 100)}%)`, val: bd.technical },
    { name: `RSI Momentum (${Math.round(w.momentum * 100)}%)`, val: bd.momentum },
    { name: `${a.is_gold ? "Macro DXY/10Y" : "Derivatives/BTC"} (${Math.round(w.macro_derivatives * 100)}%)`, val: bd.macro_derivatives },
    { name: `Public News (${Math.round(w.news_sentiment * 100)}%)`, val: bd.news_sentiment },
  ];
  document.getElementById("factorGrid").innerHTML = factors.map((f) => {
    const pct = Math.min(100, Math.max(6, Math.abs(f.val)));
    const color = f.val > 10 ? "#10b981" : (f.val < -10 ? "#ef4444" : "#f5b942");
    return `
      <div class="factor-item">
        <div class="factor-top">
          <span>${f.name}</span>
          <span class="mono" style="color:${color}">${f.val >= 0 ? "+" : ""}${f.val}</span>
        </div>
        <div class="factor-bar-bg">
          <div class="factor-bar-fill" style="width:${pct}%; background:${color};"></div>
        </div>
      </div>
    `;
  }).join("");

  // Render GG-Pro Validator (Live Backtest Card)
  const val = a.validator;
  if (val) {
    const vScore = document.getElementById("validatorScore");
    if (vScore) {
      vScore.textContent = `SCORE ${val.score}/100`;
      vScore.className = `tag mono ${val.score >= 75 ? "tag-green" : (val.score >= 60 ? "tag-cyan" : "tag-gold")}`;
    }
    const vVerdict = document.getElementById("validatorVerdict");
    if (vVerdict) vVerdict.textContent = val.verdict;
    const vStats = document.getElementById("validatorStats");
    if (vStats) {
      vStats.textContent = `Backtested ${val.trades_tested} trades · TP1 Hit Rate: ${val.tp1_hit_rate_pct}% · Full >3R: ${val.full_rr_win_rate_pct}% · PF: ${val.profit_factor} · Net: ${val.net_r >= 0 ? "+" : ""}${val.net_r}R`;
    }
  }

  // Update All Signals, Hit TPs (3+) & By Date tab counts & render tabs cleanly
  const allSigs = Array.isArray(a.all_signals) ? a.all_signals : [];
  const topHitSigs = Array.isArray(a.top_hit_tp_signals) ? a.top_hit_tp_signals : [];
  const byDateGroups = Array.isArray(a.signals_by_date) ? a.signals_by_date : [];
  const cntEl = document.getElementById("allSignalsCount");
  if (cntEl) cntEl.textContent = String(allSigs.length);
  const hitCntEl = document.getElementById("hitTpsCount");
  if (hitCntEl) hitCntEl.textContent = String(topHitSigs.length);
  const dateCntEl = document.getElementById("byDateCount");
  if (dateCntEl) dateCntEl.textContent = String(byDateGroups.length);

  renderAllSignalsTab(a);
  renderHitTpsTab(a);
  renderByDateTab(a);
  renderMtfTrendsTab(a);
  syncSignalTabVisibility();

  // Primary (Pinned — never changes until user selects another!) or Alternate (75-84%)
  const isAltTab = (state.activeSignalTab === "alternate");
  const shared = getSharedOfficialSignal(a);
  const hasSig = !!(shared && shared.has_active_signal && shared.plan);
  const plan = hasSig ? shared.plan : null;
  const prog = shared?.progress || {};

  // Update Global Shared Signal status bar
  const lockBar = document.getElementById("signalLockBar");
  const lockPill = document.getElementById("signalLockPill");
  const lockTime = document.getElementById("signalLockTime");
  if (lockBar && lockPill && lockTime) {
    lockBar.classList.remove("completed", "stopped");
    if (!hasSig) {
      const curSc = shared?.setup_score ?? a.sniper?.gate?.confluence_score ?? 0;
      if (isAltTab) {
        lockPill.innerHTML = `&#9203; NO ALTERNATE PLAN (75–84%) RIGHT NOW`;
        lockTime.textContent = `Current Setup ${curSc}% · Check Primary (≥85%) or All Signals tab`;
      } else {
        lockPill.innerHTML = `&#9203; STANDBY · PRIMARY GATE &ge;85%`;
        lockTime.textContent = `Current Setup ${curSc}% (< 85% Primary · 75–84% goes to Alternate)`;
      }
    } else {
      const tierBadge = shared.tier === "ALTERNATE" ? "ALTERNATE 75–84%" : "PRIMARY ≥85%";
      const pinNote = !isAltTab ? "📌 LOCKED · " : "";
      const sigTag = `${pinNote}${shared.signal_id || "GLOBAL"} · ${shared.locked_at_utc || "SYNCED"} (${shared.setup_score || 85}%)`;
      if (prog.status === "COMPLETED" || prog.tp4Hit || prog.tp3Hit) {
        lockBar.classList.add("completed");
        lockPill.innerHTML = `&#127942; ${tierBadge} · TP3/TP4 HIT (Locked Until You Select Other)`;
        lockTime.textContent = sigTag;
      } else if (prog.status === "STOPPED" || prog.slHit) {
        lockBar.classList.add("stopped");
        lockPill.innerHTML = `&#128721; ${tierBadge} · SL HIT (Select Another in All Signals)`;
        lockTime.textContent = sigTag;
      } else if (prog.status === "BE_CLOSED") {
        lockBar.classList.add("completed");
        lockPill.innerHTML = `&#128274; ${tierBadge} · TP1 BOOKED (BE CLOSED)`;
        lockTime.textContent = sigTag;
      } else if (prog.tp2Hit) {
        lockBar.classList.add("completed");
        lockPill.innerHTML = `&#128274; ${tierBadge} · TP2 HIT (Trail SL)`;
        lockTime.textContent = sigTag;
      } else if (prog.tp1Hit) {
        lockBar.classList.add("completed");
        lockPill.innerHTML = `&#128274; ${tierBadge} · TP1 HIT (Move SL to BE)`;
        lockTime.textContent = sigTag;
      } else {
        lockPill.innerHTML = !isAltTab
          ? `&#128274; ${tierBadge} PINNED (Fixed Until You Select Other)`
          : `&#127760; ${tierBadge} ALTERNATE SIGNAL`;
        lockTime.textContent = sigTag;
      }
    }
  }

  const badge = document.getElementById("planSideBadge");
  const rrBadge = document.getElementById("planRrBadge");
  if (!hasSig || !plan) {
    const curSc = shared?.setup_score ?? a.sniper?.gate?.confluence_score ?? 0;
    const watchPat = shared?.watching_pattern || a.patterns?.pattern?.name || "Market Structure";
    const watchNeck = shared?.watching_neckline;
    const missing = (shared?.missing_checks && shared.missing_checks.length)
      ? shared.missing_checks.join(", ")
      : "Trendline + RSI confirmation";

    badge.textContent = "WAIT";
    badge.className = "plan-side-badge";
    document.getElementById("planName").textContent = isAltTab
      ? `No Alternate Plan (75–84%) Active Right Now`
      : `Standby — No Primary ≥85% Setup Yet (Now ${curSc}%)`;
    if (rrBadge) rrBadge.textContent = isAltTab ? "75–84%" : "MIN 85%";
    document.getElementById("planFit").textContent = allSigs.length
      ? `${allSigs.length} qualifying signal(s) available in the "All Signals" tab — open it to pick any active timeframe setup!`
      : `Trendline + RSI Gate Active: Primary ≥85% · Alternate 75–84% · Below 75% stays in Standby.`;

    document.getElementById("planEntry").textContent = isAltTab ? "-- (NO 75–84% SETUP)" : "-- (WAITING ≥85%)";
    document.getElementById("planSl").textContent = "--";
    document.getElementById("planTp1").textContent = "--";
    document.getElementById("planTp2").textContent = "--";
    document.getElementById("planTp3").textContent = "--";
    const tp4El = document.getElementById("planTp4");
    if (tp4El) tp4El.textContent = "--";

    document.getElementById("planRr1").textContent = "1.5:1";
    document.getElementById("planRr2").textContent = "2.5:1";
    document.getElementById("planRr3").textContent = "3.5:1";
    const rr4El = document.getElementById("planRr4");
    if (rr4El) rr4El.textContent = "4.6:1";

    ["boxPlanTp1", "boxPlanTp2", "boxPlanTp3", "boxPlanTp4"].forEach((id) => document.getElementById(id)?.classList.remove("hit-done"));
    document.getElementById("boxPlanSl")?.classList.remove("sl-hit-done");

    document.getElementById("planTrigger").textContent =
      `Monitoring ${watchPat}${watchNeck ? ` (Key Level: $${fmtPrice(watchNeck, dec)})` : ""}. Waiting for: ${missing}.`;
    document.getElementById("planInvalidation").textContent =
      "No forced setup below 75% — capital protected until Trendline + RSI confluence reaches 75–84% (Alternate) or ≥85% (Primary).";
    return;
  }

  badge.textContent = plan.side;
  badge.className = `plan-side-badge ${plan.side}`;
  document.getElementById("planName").textContent = plan.title;
  if (rrBadge) rrBadge.textContent = `${shared.setup_score}% · R:R ${plan.rr_tp3}:1`;
  document.getElementById("planFit").textContent = plan.market_fit;

  document.getElementById("planEntry").textContent = `$${fmtPrice(plan.entry_zone[0], dec)} – $${fmtPrice(plan.entry_zone[1], dec)}`;
  document.getElementById("planSl").textContent = `$${fmtPrice(plan.stop_loss, dec)}`;
  document.getElementById("planTp1").textContent = `$${fmtPrice(plan.tp1, dec)}${prog.tp1Hit ? " ✓" : ""}`;
  document.getElementById("planTp2").textContent = `$${fmtPrice(plan.tp2, dec)}${prog.tp2Hit ? " ✓" : ""}`;
  document.getElementById("planTp3").textContent = `$${fmtPrice(plan.tp3, dec)}${prog.tp3Hit ? " ✓" : ""}`;
  const tp4El = document.getElementById("planTp4");
  if (tp4El) tp4El.textContent = plan.tp4 ? `$${fmtPrice(plan.tp4, dec)}${prog.tp4Hit ? " ✓" : ""}` : "--";

  document.getElementById("planRr1").textContent = `${plan.rr_tp1}:1`;
  document.getElementById("planRr2").textContent = `${plan.rr_tp2}:1`;
  document.getElementById("planRr3").textContent = `${plan.rr_tp3}:1 ✓`;
  const rr4El = document.getElementById("planRr4");
  if (rr4El) rr4El.textContent = plan.rr_tp4 ? `${plan.rr_tp4}:1` : "";

  document.getElementById("boxPlanTp1")?.classList.toggle("hit-done", !!prog.tp1Hit);
  document.getElementById("boxPlanTp2")?.classList.toggle("hit-done", !!prog.tp2Hit);
  document.getElementById("boxPlanTp3")?.classList.toggle("hit-done", !!prog.tp3Hit);
  document.getElementById("boxPlanTp4")?.classList.toggle("hit-done", !!prog.tp4Hit);
  document.getElementById("boxPlanSl")?.classList.toggle("sl-hit-done", !!prog.slHit);

  document.getElementById("planTrigger").textContent = plan.trigger;
  document.getElementById("planInvalidation").textContent = plan.invalidation;
}

function syncSignalTabVisibility() {
  const planPane = document.getElementById("signalPlanTabPane");
  const allPane = document.getElementById("allSignalsTabPane");
  const hitPane = document.getElementById("hitTpsTabPane");
  const datePane = document.getElementById("byDateTabPane");
  const trendsPane = document.getElementById("mtfTrendsTabPane");
  const tab = state.activeSignalTab;
  if (planPane) planPane.classList.toggle("hidden", tab === "all" || tab === "hittps" || tab === "bydate" || tab === "trends");
  if (allPane) allPane.classList.toggle("hidden", tab !== "all");
  if (hitPane) hitPane.classList.toggle("hidden", tab !== "hittps");
  if (datePane) datePane.classList.toggle("hidden", tab !== "bydate");
  if (trendsPane) trendsPane.classList.toggle("hidden", tab !== "trends");
  document.querySelectorAll("#signalTabs .signal-tab-btn").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.tab === tab);
  });
}

function getTpHitCount(s) {
  if (!s) return 0;
  if (typeof s.tp_hits_count === "number") return s.tp_hits_count;
  const pr = s.progress || {};
  return (pr.tp1Hit ? 1 : 0) + (pr.tp2Hit ? 1 : 0) + (pr.tp3Hit ? 1 : 0) + (pr.tp4Hit ? 1 : 0);
}

function buildSignalChoiceCardHtml(s, dec, activeSig) {
  const p = s.plan;
  const pr = s.progress || {};
  const hits = getTpHitCount(s);
  const isSelected = activeSig && activeSig.signal_id === s.signal_id;
  const tierCls = s.tier === "PRIMARY" ? "tag-green" : "tag-gold";
  const tierTxt = s.tier === "PRIMARY" ? `PRIMARY ${s.setup_score}%` : `ALT ${s.setup_score}%`;

  let ticksHtml = `<span class="tp-ticks-badge zero mono">0/4 TPs</span>`;
  if (hits > 0) {
    const ticks = "✓".repeat(hits);
    const almostLbl = (hits === 2 && s.almost_3_tps) ? " · ALMOST 3" : "";
    ticksHtml = `<span class="tp-ticks-badge ${almostLbl ? "almost" : ""} mono" title="${hits} of 4 TPs hit">${ticks} ${hits}/4${almostLbl}</span>`;
  }

  return `
    <div class="sig-choice-card ${isSelected ? "selected" : ""}">
      <div class="sig-choice-top">
        ${ticksHtml}
        <span class="plan-side-badge ${p.side}" style="font-size:10px; padding:2px 7px;">${p.side}</span>
        <span class="tag tag-cyan mono">${s.timeframe.toUpperCase()}</span>
        <span class="tag ${tierCls} mono" style="margin-left:auto;">${tierTxt}</span>
      </div>
      <div class="tp-dot-strip">
        <span class="tp-dot ${pr.tp1Hit ? "hit" : ""}">TP1 ${pr.tp1Hit ? "✓" : ""} $${fmtPrice(p.tp1, dec)}</span>
        <span class="tp-dot ${pr.tp2Hit ? "hit" : ""}">TP2 ${pr.tp2Hit ? "✓" : ""} $${fmtPrice(p.tp2, dec)}</span>
        <span class="tp-dot ${pr.tp3Hit ? "hit" : ""}">TP3 ${pr.tp3Hit ? "✓" : ""} $${fmtPrice(p.tp3, dec)}</span>
        ${p.tp4 ? `<span class="tp-dot ${pr.tp4Hit ? "hit" : ""}">TP4 ${pr.tp4Hit ? "✓" : ""} $${fmtPrice(p.tp4, dec)}</span>` : ""}
      </div>
      <div class="sig-choice-levels mono">
        <div><span style="color:var(--text-muted)">ENTRY:</span> $${fmtPrice(p.entry_mid, dec)}</div>
        <div class="text-red"><span>SL:</span> $${fmtPrice(p.stop_loss, dec)}</div>
        <div class="text-gold"><span>SCORE:</span> ${s.setup_score}%</div>
      </div>
      <div class="sig-choice-foot">
        <span>${s.reason_summary || "Trendline + RSI"} · ${s.locked_at_utc}</span>
        <button type="button" class="${isSelected ? "btn-gold" : "mini-btn"} select-sig-btn" data-sig-id="${s.signal_id}">
          ${isSelected ? "📌 Pinned in Primary" : "Select & Pin"}
        </button>
      </div>
    </div>
  `;
}

function wireSelectPinButtons(containerEl, pool) {
  containerEl.querySelectorAll(".select-sig-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const picked = pool.find((s) => s.signal_id === btn.dataset.sigId);
      if (!picked) return;
      setPinnedPrimarySignal(picked);
      state.selectedSignalId = picked.signal_id;
      state.activeSignalTab = "primary";
      if (state.data?.analysis) {
        renderSignalAndPlan(state.data.analysis);
        renderChartOverlays();
        updateLiveGauge(lastCandle?.close || state.data.analysis.current_price);
      }
    });
  });
}

function renderAllSignalsTab(a) {
  const listEl = document.getElementById("allSignalsList");
  if (!listEl) return;
  const dec = a.price_decimals ?? 2;
  const sigs = Array.isArray(a.all_signals) ? a.all_signals : [];
  const activeSig = getOrPinPrimarySignal(a);

  if (!sigs.length) {
    listEl.innerHTML = `<div class="alert-empty">No qualifying ≥75% Trendline + RSI signals across 5m–1D right now. Bot is waiting patiently for clean setups.</div>`;
    return;
  }

  // Separate Open (0 TP hits) from Hit-TP signals (1–4 TP hits, ordered by most ticks first)
  const openSigs = sigs.filter((s) => getTpHitCount(s) === 0);
  const hitSigs = sigs.filter((s) => getTpHitCount(s) > 0).sort((x, y) => getTpHitCount(y) - getTpHitCount(x));

  let html = "";
  if (openSigs.length) {
    html += `<div class="sig-group-label text-cyan"><span>ACTIVE OPEN SIGNALS (0 TPs HIT)</span><span class="mono">${openSigs.length}</span></div>`;
    html += openSigs.map((s) => buildSignalChoiceCardHtml(s, dec, activeSig)).join("");
  }
  if (hitSigs.length) {
    html += `<div class="sig-group-label text-green" style="margin-top:6px;"><span>TP-HIT SIGNALS (✓ PER TP HIT)</span><span class="mono">${hitSigs.length}</span></div>`;
    html += hitSigs.map((s) => buildSignalChoiceCardHtml(s, dec, activeSig)).join("");
  }

  listEl.innerHTML = html;
  wireSelectPinButtons(listEl, sigs);
}

function renderHitTpsTab(a) {
  const listEl = document.getElementById("hitTpsList");
  if (!listEl) return;
  const dec = a.price_decimals ?? 2;
  const allHit = Array.isArray(a.hit_tp_signals) ? a.hit_tp_signals : [];
  const top3 = Array.isArray(a.top_hit_tp_signals) ? a.top_hit_tp_signals : [];
  const topIds = new Set(top3.map((s) => s.signal_id));
  const otherHits = allHit.filter((s) => !topIds.has(s.signal_id));
  const activeSig = getOrPinPrimarySignal(a);

  if (!allHit.length) {
    listEl.innerHTML = `<div class="alert-empty">No signals have hit TPs yet in the current scan window. Signals hitting TP1–TP4 will automatically appear here with ✓✓✓✓ ticks!</div>`;
    return;
  }

  let html = "";
  html += `<div class="sig-group-label text-green"><span>&#127942; 3+ &amp; ALMOST 3 HIT TPs (✓✓✓ / ✓✓✓✓)</span><span class="mono">${top3.length}</span></div>`;
  if (top3.length) {
    html += top3.map((s) => buildSignalChoiceCardHtml(s, dec, activeSig)).join("");
  } else {
    html += `<div class="alert-empty">No signal has reached 3+ (or Almost 3) TPs yet — tracking 1–2 TP hits below.</div>`;
  }

  if (otherHits.length) {
    html += `<div class="sig-group-label text-gold" style="margin-top:8px;"><span>1–2 HIT TPs IN PROGRESS (✓ / ✓✓)</span><span class="mono">${otherHits.length}</span></div>`;
    html += otherHits.map((s) => buildSignalChoiceCardHtml(s, dec, activeSig)).join("");
  }

  listEl.innerHTML = html;
  wireSelectPinButtons(listEl, allHit);
}

function renderByDateTab(a) {
  const tabsEl = document.getElementById("dateSubTabs");
  const barEl = document.getElementById("dateSummaryBar");
  const listEl = document.getElementById("byDateSignalsList");
  if (!tabsEl || !listEl) return;

  const groups = Array.isArray(a.signals_by_date) ? a.signals_by_date : [];
  if (!groups.length) {
    tabsEl.innerHTML = "";
    if (barEl) barEl.textContent = "No dated signals available yet.";
    listEl.innerHTML = `<div class="alert-empty">No qualifying ≥75% signals recorded yet.</div>`;
    return;
  }

  // Keep currently chosen date tab if still present; otherwise default to newest date
  if (!state.selectedDateIso || !groups.some((g) => g.date_iso === state.selectedDateIso)) {
    state.selectedDateIso = groups[0].date_iso;
  }

  tabsEl.innerHTML = groups.map((g) => `
    <button type="button" class="date-subtab-btn ${g.date_iso === state.selectedDateIso ? "active" : ""}" data-date="${g.date_iso}">
      <span>${g.date_label}</span>
      <span class="tab-count mono">${g.count}</span>
    </button>
  `).join("");

  tabsEl.querySelectorAll(".date-subtab-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.selectedDateIso = btn.dataset.date;
      renderByDateTab(a);
    });
  });

  const activeGroup = groups.find((g) => g.date_iso === state.selectedDateIso) || groups[0];
  const dec = a.price_decimals ?? 2;
  const activeSig = getOrPinPrimarySignal(a);

  if (barEl) {
    barEl.innerHTML = `
      <span>&#128197; <strong>${activeGroup.date_label}</strong> (${activeGroup.date_iso})</span>
      <span>Total: <strong>${activeGroup.count}</strong> · Hit TPs: <strong class="text-green">${activeGroup.hit_count}</strong> · 3+ TPs: <strong class="text-gold">${activeGroup.top3_count}</strong></span>
    `;
  }

  listEl.innerHTML = (activeGroup.signals || [])
    .map((s) => buildSignalChoiceCardHtml(s, dec, activeSig))
    .join("");
  wireSelectPinButtons(listEl, activeGroup.signals || []);
}

function renderMtfTrendsTab(a) {
  const listEl = document.getElementById("mtfTrendsList");
  const badgeEl = document.getElementById("mtfOverallBadge");
  const sumEl = document.getElementById("mtfOverallSummary");
  if (!listEl) return;
  const mt = a.mtf_trends;
  if (!mt || !Array.isArray(mt.items)) {
    listEl.innerHTML = `<div class="alert-empty">Loading multi-timeframe Trendline + RSI trends...</div>`;
    return;
  }

  if (badgeEl) {
    badgeEl.textContent = `OVERALL: ${mt.overall}`;
    badgeEl.className = `tag ${mt.overall === "BULLISH" ? "tag-green" : (mt.overall === "BEARISH" ? "tag-red" : "tag-gold")}`;
  }
  if (sumEl) sumEl.textContent = mt.summary || "";

  listEl.innerHTML = mt.items.map((item) => {
    const isCur = item.tf === state.timeframe;
    const arrow = item.trend === "BULLISH" ? "▲" : (item.trend === "BEARISH" ? "▼" : "●");
    return `
      <div class="mtf-trend-row ${isCur ? "active-tf" : ""}" data-tf="${item.tf}" title="Click to switch chart to ${item.label}">
        <div class="mtf-trend-left">
          <div class="mtf-trend-tf">${item.label} ${isCur ? '<span class="tag tag-cyan" style="font-size:9px; margin-left:4px;">VIEWING</span>' : ""}</div>
          <div class="mtf-trend-meta">Trendline: <strong>${item.trendline_dir}</strong> · ${item.ema_note}</div>
        </div>
        <div class="mtf-trend-right">
          <span class="trend-pill ${item.trend}">${item.trend} ${arrow}</span>
          <span class="mono" style="font-size:10.5px; color:var(--text-muted);">RSI(14): ${item.rsi14 ?? "--"} (${item.rsi_state})</span>
        </div>
      </div>
    `;
  }).join("");

  listEl.querySelectorAll(".mtf-trend-row").forEach((row) => {
    row.addEventListener("click", () => {
      const targetTf = row.dataset.tf;
      if (!targetTf || targetTf === state.timeframe) return;
      state.timeframe = targetTf;
      document.querySelectorAll("#tfToggle button").forEach((b) => {
        b.classList.toggle("active", b.dataset.value === targetTf);
      });
      hasFittedCurrentView = false;
      fetchDashboard();
    });
  });
}

function renderIndicatorSubPanes(a, shouldFit = false) {
  const ci = a.chart_indicators || {};
  const ind = a.indicators || {};
  const dec = a.price_decimals ?? 2;

  // Volume Profile POC badge
  const vp = ci.volume_profile || {};
  const pocEl = document.getElementById("vpPocBadge");
  if (pocEl) {
    pocEl.textContent = vp.poc ? `VPVR POC: $${fmtPrice(vp.poc, dec)} (VA: $${fmtPrice(vp.val, dec)}–$${fmtPrice(vp.vah, dec)})` : "POC: --";
  }

  // RSI (14) only — preserve viewport unless first load / context change
  if (rsiSeries && Array.isArray(ci.rsi)) {
    rsiSeries.setData(ci.rsi);
    if (shouldFit && rsiChart) rsiChart.timeScale().fitContent();
  }
  const rsiEl = document.getElementById("rsiLiveVal");
  if (rsiEl) {
    const r = ind.rsi14;
    rsiEl.textContent = r !== null && r !== undefined ? `${r} (${r >= 70 ? "OVERBOUGHT" : r <= 30 ? "OVERSOLD" : "NEUTRAL"})` : "--";
    rsiEl.style.color = r >= 70 ? "#ef4444" : (r <= 30 ? "#10b981" : "#a78bfa");
  }
}

function renderIndicators(a) {
  const dec = a.price_decimals ?? 2;
  const ind = a.indicators || {};
  const isIntra = a.mode === "intraday";
  document.getElementById("indTfBadge").textContent = isIntra
    ? `${a.timeframe.toUpperCase()} SCALPING + 1H`
    : `${a.timeframe.toUpperCase()} + 1D (SWING)`;
  const rows = isIntra
    ? [
        ["Session VWAP", `$${fmtPrice(ind.vwap, dec)}`],
        ["VPVR POC", `$${fmtPrice(ind.vp_poc, dec)}`],
        ["EMA 9 / EMA 21", `$${fmtPrice(ind.ema9, dec)} / $${fmtPrice(ind.ema21, dec)}`],
        ["Supertrend", `${ind.supertrend_dir || "--"} ($${fmtPrice(ind.supertrend_level, dec)})`],
        ["RSI (14)", `${ind.rsi14 ?? "--"} (1H: ${ind.h1_rsi14 ?? "--"})`],
        ["ATR (14)", `$${fmtPrice(ind.atr14, dec)} (1H: $${fmtPrice(ind.h1_atr14, dec)})`],
        ["1H EMA 20 / 50", `$${fmtPrice(ind.h1_ema20, dec)} / $${fmtPrice(ind.h1_ema50, dec)}`],
        ["BB Upper / Lower", `$${fmtPrice(ind.bollinger?.upper, dec)} / $${fmtPrice(ind.bollinger?.lower, dec)}`],
        ["Vol vs SMA20", `${ind.volume_ratio ?? "--"}x`],
      ]
    : [
        ["EMA 20 (" + a.timeframe.toUpperCase() + ")", `$${fmtPrice(ind.ema20, dec)}`],
        ["EMA 50 (" + a.timeframe.toUpperCase() + ")", `$${fmtPrice(ind.ema50, dec)}`],
        ["VPVR POC", `$${fmtPrice(ind.vp_poc, dec)}`],
        ["Supertrend", `${ind.supertrend_dir || "--"} ($${fmtPrice(ind.supertrend_level, dec)})`],
        ["Daily EMA 20 / 50", `$${fmtPrice(ind.daily_ema20, dec)} / $${fmtPrice(ind.daily_ema50, dec)}`],
        ["RSI (14)", `${ind.rsi14 ?? "--"} (1D: ${ind.daily_rsi14 ?? "--"})`],
        ["ATR (14)", `$${fmtPrice(ind.atr14, dec)} (1D: $${fmtPrice(ind.daily_atr14, dec)})`],
        ["BB Upper / Lower", `$${fmtPrice(ind.bollinger?.upper, dec)} / $${fmtPrice(ind.bollinger?.lower, dec)}`],
        ["Vol vs SMA20", `${ind.volume_ratio ?? "--"}x`],
      ];
  document.getElementById("indicatorGrid").innerHTML = rows.map(([k, v]) => `
    <div class="ind-box">
      <span class="ind-lbl">${k}</span>
      <span class="mono">${v}</span>
    </div>
  `).join("");
}

function renderSniperPanel(a) {
  const sn = a.sniper;
  if (!sn) return;
  const dec = a.price_decimals ?? 2;
  const gate = sn.gate || {};
  const shared = getSharedOfficialSignal(a);
  const dailyCount = shared?.daily_count ?? 0;
  const maxDaily = shared?.max_daily ?? 7;

  const qBadge = document.getElementById("dailyQuotaBadge");
  if (qBadge) {
    qBadge.textContent = `TODAY: ${dailyCount} / ${maxDaily} SIGNALS`;
    qBadge.className = `tag mono ${dailyCount >= maxDaily ? "tag-red" : "tag-gold"}`;
  }
  const qMini = document.getElementById("signalQuotaMini");
  if (qMini) qMini.textContent = `${dailyCount}/${maxDaily}`;

  const gBadge = document.getElementById("sniperGateBadge");
  if (gBadge) {
    if (dailyCount >= maxDaily) {
      gBadge.textContent = `DAILY CAP ${dailyCount}/${maxDaily} REACHED`;
      gBadge.className = "tag tag-red mono";
    } else {
      gBadge.textContent = `${gate.grade || "SCANNING"} (${gate.confluence_score ?? 0}%)`;
      gBadge.className = `tag mono ${gate.status === "SIGNAL_READY" ? "tag-green" : "tag-gold"}`;
    }
  }
  const adv = document.getElementById("sniperAdvice");
  if (adv) {
    adv.textContent = dailyCount >= maxDaily
      ? "Max 7 global signals/day reached — standing down to protect capital until 00:00 UTC."
      : (gate.advice || "");
  }

  // 6-Point Checklist
  const checksEl = document.getElementById("sniperChecksGrid");
  if (checksEl) {
    checksEl.innerHTML = (gate.checks || []).map((c) => `
      <div class="sniper-check ${c.passed ? "pass" : "wait"}">
        <div class="sniper-check-top">
          <span>${c.label}</span>
          <span class="${c.passed ? "text-green" : "text-gold"}">${c.passed ? "✓ PASS" : "⏳ WAIT"}</span>
        </div>
        <div class="sniper-check-detail">${c.detail}</div>
      </div>
    `).join("");
  }

  // Detected Candlestick Patterns
  const cpEl = document.getElementById("candlePatternsList");
  const cList = sn.candlestick_patterns?.detected || [];
  if (cpEl) {
    cpEl.innerHTML = cList.length
      ? cList.map((p) => `<span class="candle-chip ${p.direction}">${p.name} (${p.bars_ago === 0 ? "Now" : p.bars_ago + "b ago"})</span>`).join("")
      : `<span class="candle-chip NEUTRAL">No reversal candle yet — waiting for Engulfing / Hammer / Pin Bar / Star</span>`;
  }

  // Breakout & Retest Status
  const rtEl = document.getElementById("retestStatusBox");
  const rt = sn.breakout_retest || {};
  if (rtEl) {
    rtEl.innerHTML = `
      <div style="display:flex; align-items:center; gap:7px;">
        <span class="tag ${rt.confirmed ? (rt.direction === "BULLISH" ? "tag-green" : "tag-red") : "tag-gold"}">${rt.status || "WAITING"}</span>
        <strong>${rt.type || "Awaiting Breakout & Retest"}</strong>
      </div>
      <div class="mono" style="font-size:11px; color:var(--text-muted);">
        ${rt.level ? `Retest Pivot Level: $${fmtPrice(rt.level, dec)}` : "Rule: Never chase breakouts — wait for trendline or S/R retest."}
      </div>
    `;
  }

  // Multi-Timeframe Demand & Supply Zones Matrix
  const mtfEl = document.getElementById("mtfZonesGrid");
  const mtf = sn.mtf_zones || {};
  const list = [mtf.active, mtf.h1, mtf.d1].filter(Boolean);
  if (mtfEl) {
    mtfEl.innerHTML = list.map((z) => {
      const zTag = z.price_in_zone === "IN_DEMAND" ? "tag-green" : (z.price_in_zone === "IN_SUPPLY" ? "tag-red" : "tag-gold");
      const zLabel = z.price_in_zone === "IN_DEMAND" ? "AT DEMAND" : (z.price_in_zone === "IN_SUPPLY" ? "AT SUPPLY" : "MID RANGE");
      const fvgCount = (z.fvgs || []).length;
      return `
        <div class="mtf-zone-card">
          <div class="mtf-zone-head">
            <span class="mono">${z.tf} ZONES</span>
            <span class="tag ${zTag}">${zLabel}</span>
          </div>
          <div class="mtf-row">
            <span class="text-red">Supply OB:</span>
            <span class="mono">${z.supply ? `$${fmtPrice(z.supply.low, dec)}–$${fmtPrice(z.supply.high, dec)}` : "--"}</span>
          </div>
          <div class="mtf-row">
            <span class="text-green">Demand OB:</span>
            <span class="mono">${z.demand ? `$${fmtPrice(z.demand.low, dec)}–$${fmtPrice(z.demand.high, dec)}` : "--"}</span>
          </div>
          <div class="mtf-row" style="color:var(--text-muted);">
            <span>FVG Imbalances:</span>
            <span class="mono">${fvgCount} active</span>
          </div>
        </div>
      `;
    }).join("");
  }
}

function renderPatternAndOutlook(a) {
  // 1. Visual Pattern Proof Bar above Chart
  const pat = a.patterns?.pattern || {};
  const dirTag = document.getElementById("patternDirTag");
  dirTag.textContent = `${pat.direction || a.scores?.bias || "NEUTRAL"} PATTERN`;
  dirTag.className = `tag ${pat.direction === "BULLISH" ? "tag-green" : (pat.direction === "BEARISH" ? "tag-red" : "tag-gold")}`;
  document.getElementById("patternName").textContent = pat.name || "Market Structure";
  document.getElementById("patternSummary").textContent = pat.summary || "";

  // 2. Template-Style Market Outlook Report
  const rep = a.outlook_report;
  if (!rep) return;
  document.getElementById("outlookTitle").textContent = rep.title;
  document.getElementById("outlookDate").textContent = rep.date_label;
  document.getElementById("outlookRefNote").textContent = rep.reference_note;
  document.getElementById("outlookNarrative").textContent = rep.narrative;
  document.getElementById("outlookBearish").textContent = rep.bearish_scenario;
  document.getElementById("outlookBullish").textContent = rep.bullish_scenario;
  document.getElementById("outlookPreferred").textContent = rep.preferred_approach;

  document.getElementById("outlookZonesGrid").innerHTML = (rep.key_zones || []).map((z) => `
    <div class="ozone-item ${z.tone}">
      <span class="ozone-range mono ${z.tone === "red" ? "text-red" : "text-green"}">${z.range}</span>
      <span class="ozone-role">${z.role}</span>
    </div>
  `).join("");

  const ptp = rep.post_tp_plan || {};
  document.getElementById("postTpSteps").innerHTML = `
    <div class="ptp-step"><strong>STEP 1 · TP1 HIT</strong>${ptp.tp1_action || ""}</div>
    <div class="ptp-step"><strong>STEP 2 · TP2 HIT</strong>${ptp.tp2_action || ""}</div>
    <div class="ptp-step full-span"><strong>STEP 3 · ALL TPs (TP3) HIT — CYCLE COMPLETE</strong>${ptp.tp3_complete || ""}</div>
    <div class="ptp-step"><strong>NEXT WAVE · CONTINUATION</strong>${ptp.next_wave_continuation || ""}</div>
    <div class="ptp-step"><strong>NEXT WAVE · REVERSAL</strong>${ptp.next_wave_reversal || ""}</div>
  `;
}

function renderNews(news) {
  const cats = news?.top_catalysts || [];
  document.getElementById("catalystTags").innerHTML = cats.length
    ? cats.map((c) => `<span class="cat-chip">${c}</span>`).join("")
    : `<span class="cat-chip">LIVE MACRO FEED</span>`;

  // Render Forex Factory Economic Calendar
  const ffWrap = document.getElementById("ffCalendarList");
  const ffEvents = news?.forexfactory_calendar || [];
  if (!ffEvents.length) {
    ffWrap.innerHTML = `<div class="ff-ev Low"><div class="ff-ev-title">Forex Factory calendar refreshing...</div><div class="ff-ev-meta">Cached every 10 minutes to respect Forex Factory limits.</div></div>`;
  } else {
    ffWrap.innerHTML = ffEvents.map((ev) => {
      const impTag = ev.impact === "High" ? "tag-red" : (ev.impact === "Medium" ? "tag-gold" : "");
      return `
        <div class="ff-ev ${ev.impact}">
          <div class="ff-ev-top">
            <span class="mono">${ev.country} &middot; ${ev.date_pkt}</span>
            <span class="tag ${impTag}">${ev.impact.toUpperCase()}</span>
          </div>
          <div class="ff-ev-title">${ev.title}</div>
          <div class="ff-ev-meta mono">Forecast: ${ev.forecast} &middot; Prev: ${ev.previous}</div>
        </div>
      `;
    }).join("");
  }

  let articles = news?.articles || [];
  if (state.newsFilter === "FF") articles = articles.filter((a) => (a.source || "").toLowerCase().includes("forex factory"));
  else if (state.newsFilter === "BEARISH") articles = articles.filter((a) => a.sentiment === "BEARISH");
  else if (state.newsFilter === "BULLISH") articles = articles.filter((a) => a.sentiment === "BULLISH");
  else if (state.newsFilter === "IMPACT") articles = articles.filter((a) => a.high_impact);

  const wrap = document.getElementById("newsList");
  if (!articles.length) {
    wrap.innerHTML = `<div class="news-item"><div class="news-top">No matching headlines for this filter right now.</div></div>`;
    return;
  }
  wrap.innerHTML = articles.map((art) => {
    const tagCls = art.sentiment === "BULLISH" ? "tag-green" : (art.sentiment === "BEARISH" ? "tag-red" : "tag-gold");
    const isFF = (art.source || "").toLowerCase().includes("forex factory");
    return `
      <div class="news-item">
        <div class="news-top">
          <span>${isFF ? `<strong class="text-gold">Forex Factory</strong>` : art.source} &middot; ${art.published || "Recent"}</span>
          <div class="news-badges">
            ${art.high_impact ? `<span class="tag tag-gold">HIGH IMPACT</span>` : ""}
            <span class="tag ${tagCls}">${art.sentiment}</span>
          </div>
        </div>
        <a class="news-title" href="${art.link}" target="_blank" rel="noopener noreferrer">${art.title}</a>
      </div>
    `;
  }).join("");
}

function renderCustomResult(ev) {
  const dec = state.data?.analysis?.price_decimals ?? 2;
  const wrap = document.getElementById("customResult");
  wrap.classList.remove("hidden");
  const ps = ev.position_sizing;

  const warnHtml = ev.warnings && ev.warnings.length
    ? `<div class="warn-box">${ev.warnings.map((w) => `<div>&#9888; ${w}</div>`).join("")}</div>`
    : "";

  wrap.innerHTML = `
    <div class="grade-row">
      <span class="plan-side-badge ${ev.side}">${ev.side} @ $${fmtPrice(ev.entry_price, dec)}</span>
      <span class="grade-pill">${ev.grade}</span>
    </div>
    <div class="levels-grid">
      <div class="level-box sl">
        <div class="lvl-lbl">STOP-LOSS (SL) <span>-${ev.sl_distance_pct}%</span></div>
        <div class="lvl-val mono">$${fmtPrice(ev.stop_loss, dec)}</div>
      </div>
      <div class="level-box tp">
        <div class="lvl-lbl">TP 1 <span class="rr">${ev.rr_tp1}:1 (+$${ps.profit_at_tp1_usd})</span></div>
        <div class="lvl-val mono">$${fmtPrice(ev.tp1, dec)}</div>
      </div>
      <div class="level-box tp">
        <div class="lvl-lbl">TP 2 <span class="rr">${ev.rr_tp2}:1 (+$${ps.profit_at_tp2_usd})</span></div>
        <div class="lvl-val mono">$${fmtPrice(ev.tp2, dec)}</div>
      </div>
      <div class="level-box tp">
        <div class="lvl-lbl">TP 3 <span class="rr">${ev.rr_tp3}:1 (+$${ps.profit_at_tp3_usd})</span></div>
        <div class="lvl-val mono">$${fmtPrice(ev.tp3, dec)}</div>
      </div>
    </div>
    <div class="sizing-grid">
      <div class="sizing-item"><span>Risk ($)</span><strong class="mono text-red">-$${ps.risk_usd}</strong></div>
      <div class="sizing-item"><span>Position Size</span><strong class="mono">${ps.units} units</strong></div>
      <div class="sizing-item"><span>Notional</span><strong class="mono">$${fmtPrice(ps.notional_usd, 2)}</strong></div>
      <div class="sizing-item"><span>Margin (${ps.leverage}x)</span><strong class="mono">$${fmtPrice(ps.margin_required_usd, 2)}</strong></div>
      ${ev.market === "futures" ? `
        <div class="sizing-item"><span>Safe Max Lev</span><strong class="mono text-gold">${ps.safe_max_leverage}x</strong></div>
        <div class="sizing-item"><span>Est. Liq</span><strong class="mono text-red">$${fmtPrice(ps.est_liquidation_price, dec)}</strong></div>
      ` : ""}
    </div>
    ${warnHtml}
    <button type="button" class="btn-gold full" id="trackCustomEntryAlertsBtn">&#128276; Track My Entry TPs &amp; SL with Voice Alert</button>
  `;

  document.getElementById("trackCustomEntryAlertsBtn")?.addEventListener("click", () => {
    if (!window.AureusAlerts) return;
    window.AureusAlerts.addTpAlert({
      symbol: state.asset,
      side: ev.side,
      tp1: ev.tp1,
      tp2: ev.tp2,
      tp3: ev.tp3,
      sl: ev.stop_loss,
      almostPct: document.getElementById("alertAlmostPctInput")?.value || 0.35,
    });
  });
}

async function fetchDashboard(force = false) {
  const icon = document.getElementById("refreshIcon");
  icon.classList.add("spinning");
  try {
    const params = new URLSearchParams({
      asset: state.asset,
      exchange: state.exchange,
      market: state.market,
      mode: state.mode,
      timeframe: state.timeframe,
      force: force ? "1" : "0",
    });
    const res = await fetch(`/api/dashboard?${params.toString()}`);
    const payload = await res.json();
    state.data = payload;

    document.getElementById("updatedAt").textContent = payload.updated_at || "Live";

    const a = payload.analysis;
    if (!a || a.error) {
      document.getElementById("biasTitle").textContent = "DATA UNAVAILABLE";
      document.getElementById("biasSub").textContent = a?.error || "Check symbol or switch exchange.";
      return;
    }

    const dec = a.price_decimals ?? 2;
    document.getElementById("chartTitle").textContent =
      `${payload.query.asset} (${payload.query.exchange_symbol} · ${payload.query.exchange.toUpperCase()} ${payload.query.market.toUpperCase()} · ${payload.query.mode.toUpperCase()})`;
    document.getElementById("chartLivePrice").textContent = `$${fmtPrice(a.current_price, dec)}`;

    // Populate chart while HOLDING the user's exact viewport position & zoom!
    const cList = a.candles || [];
    const shouldFit = !hasFittedCurrentView;
    const prevRange = hasFittedCurrentView ? chart.timeScale().getVisibleLogicalRange() : null;
    let barShift = 0;
    if (prevRange && lastCandleTimes.length && cList.length) {
      const oldFirstT = lastCandleTimes[0];
      const newFirstT = cList[0].time;
      if (newFirstT > oldFirstT) {
        const idxInOld = lastCandleTimes.indexOf(newFirstT);
        if (idxInOld > 0) barShift = idxInOld;
      }
    }

    candleSeries.setData(cList);
    lastCandle = cList.length ? { ...cList[cList.length - 1] } : null;
    lastCandleTimes = cList.map((c) => c.time);
    ema20Series.setData(a.chart_emas?.ema20 || []);
    ema50Series.setData(a.chart_emas?.ema50 || []);
    ema200Series.setData(a.chart_emas?.ema200 || []);
    if (vwapSeries) vwapSeries.setData(a.chart_emas?.vwap || []);
    if (supertrendSeries) {
      const stArr = a.chart_indicators?.supertrend || [];
      supertrendSeries.setData(stArr.map((pt) => ({ time: pt.time, value: pt.value, color: pt.color })));
    }

    renderIntradayStrip(a);
    renderKpis(payload);
    renderSniperPanel(a);
    renderPatternAndOutlook(a);
    renderSupportResistance(a);
    renderProjectedHighs(a);
    renderSignalAndPlan(a);
    renderIndicatorSubPanes(a, shouldFit);
    renderIndicators(a);
    renderNews(payload.news);
    renderChartOverlays();

    if (shouldFit) {
      chart.timeScale().fitContent();
      if (rsiChart) rsiChart.timeScale().fitContent();
      hasFittedCurrentView = true;
    } else if (prevRange) {
      const restored = { from: prevRange.from - barShift, to: prevRange.to - barShift };
      isSyncingRange = true;
      try { chart.timeScale().setVisibleLogicalRange(restored); } catch (_) {}
      if (rsiChart) {
        try { rsiChart.timeScale().setVisibleLogicalRange(restored); } catch (_) {}
      }
      isSyncingRange = false;
    }

    updateLiveBanner(payload.macro?.spot_gold, payload.tickers, payload.updated_at?.split(" ")[1] ? `${payload.updated_at.split(" ")[1]} UTC` : null);
    updateLiveGauge(a.current_price);
    connectBinanceWebSocket();

    // Update calculator placeholder/value when switching mode cleanly
    const entryInp = document.getElementById("entryPriceInput");
    if (!entryInp.value || force) {
      const p = getSharedOfficialSignal(a)?.plan;
      if (p) entryInp.value = p.entry_mid;
    }
  } catch (err) {
    console.error("Dashboard load error:", err);
    document.getElementById("updatedAt").textContent = "Fetch Error";
  } finally {
    icon.classList.remove("spinning");
  }
}

async function runCustomCalculator(e) {
  if (e) e.preventDefault();
  const entryVal = parseFloat(document.getElementById("entryPriceInput").value);
  if (!entryVal || entryVal <= 0) return;

  const body = {
    asset: state.asset,
    exchange: state.exchange,
    market: state.market,
    mode: state.mode,
    timeframe: state.timeframe,
    side: state.calcSide,
    entry_price: entryVal,
    account_size: parseFloat(document.getElementById("accountSizeInput").value) || 1000,
    risk_pct: parseFloat(document.getElementById("riskPctInput").value) || 1.5,
    leverage: parseFloat(document.getElementById("leverageInput").value) || 5,
  };

  try {
    const res = await fetch("/api/evaluate-entry", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const data = await res.json();
    if (data.evaluation && !data.evaluation.error) {
      state.customEval = data.evaluation;
      renderCustomResult(data.evaluation);
      renderChartOverlays();
    }
  } catch (err) {
    console.error("Custom evaluation failed:", err);
  }
}

function setTradingMode(newMode) {
  state.mode = newMode === "intraday" ? "intraday" : "swing";
  document.querySelectorAll("#modeToggle button").forEach((b) => {
    b.classList.toggle("active", b.dataset.value === state.mode);
  });
  // Auto-select ideal default timeframe for the chosen mode
  const targetTf = state.mode === "intraday" ? "15m" : "4h";
  state.timeframe = targetTf;
  document.querySelectorAll("#tfToggle button").forEach((b) => {
    b.classList.toggle("active", b.dataset.value === targetTf);
  });
  hasFittedCurrentView = false;
  state.customEval = null;
  document.getElementById("customResult").classList.add("hidden");
  document.getElementById("entryPriceInput").value = "";
  fetchDashboard();
}

function bindEvents() {
  document.querySelectorAll("#modeToggle button").forEach((btn) => {
    btn.addEventListener("click", () => setTradingMode(btn.dataset.value));
  });

  document.getElementById("quickIntradayToggleBtn").addEventListener("click", () => {
    setTradingMode(state.mode === "intraday" ? "swing" : "intraday");
  });

  document.getElementById("exchangeSelect").addEventListener("change", (e) => {
    state.exchange = e.target.value;
    hasFittedCurrentView = false;
    state.customEval = null;
    document.getElementById("customResult").classList.add("hidden");
    fetchDashboard();
  });

  document.querySelectorAll("#marketToggle button").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll("#marketToggle button").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      state.market = btn.dataset.value;
      hasFittedCurrentView = false;
      fetchDashboard();
    });
  });

  document.querySelectorAll("#tfToggle button").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll("#tfToggle button").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      state.timeframe = btn.dataset.value;
      hasFittedCurrentView = false;
      fetchDashboard();
    });
  });

  document.querySelectorAll("#signalTabs .signal-tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const tab = btn.dataset.tab;
      state.activeSignalTab = tab;
      syncSignalTabVisibility();
      if (state.data?.analysis) {
        renderSignalAndPlan(state.data.analysis);
        renderChartOverlays();
        updateLiveGauge(lastCandle?.close || state.data.analysis.current_price);
      }
    });
  });

  document.querySelectorAll("#calcSideToggle button").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll("#calcSideToggle button").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      state.calcSide = btn.dataset.side;
    });
  });

  document.querySelectorAll("#newsFilter button").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll("#newsFilter button").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      state.newsFilter = btn.dataset.filter;
      if (state.data?.news) renderNews(state.data.news);
    });
  });

  ["chkTpSl", "chkSupertrend", "chkVp", "chkPatterns", "chkStructure", "chkEmas", "chkVwap"].forEach((id) => {
    const el = document.getElementById(id);
    if (el) {
      el.addEventListener("change", () => {
        saveChartOverlays();
        renderChartOverlays();
      });
    }
  });

  document.getElementById("resetChartViewBtn")?.addEventListener("click", () => {
    if (chart) chart.timeScale().fitContent();
    if (rsiChart) rsiChart.timeScale().fitContent();
  });

  document.getElementById("copyOutlookBtn").addEventListener("click", async () => {
    const txt = state.data?.analysis?.outlook_report?.plain_text;
    if (!txt) return;
    try {
      await navigator.clipboard.writeText(txt);
      const btn = document.getElementById("copyOutlookBtn");
      const old = btn.textContent;
      btn.textContent = "Copied!";
      setTimeout(() => { btn.textContent = old; }, 1600);
    } catch (_) {}
  });

  document.getElementById("refreshBtn").addEventListener("click", () => fetchDashboard(true));
  document.getElementById("customCalcForm").addEventListener("submit", runCustomCalculator);

  document.getElementById("useCurrentPriceBtn").addEventListener("click", () => {
    const p = state.data?.analysis?.current_price;
    if (p) document.getElementById("entryPriceInput").value = p;
  });

  document.getElementById("useSuggestedPriceBtn").addEventListener("click", () => {
    const p = getSharedOfficialSignal(state.data?.analysis)?.plan;
    if (p) document.getElementById("entryPriceInput").value = p.entry_mid;
  });

  document.getElementById("loadPlanToCalcBtn").addEventListener("click", () => {
    const p = getSharedOfficialSignal(state.data?.analysis)?.plan;
    if (!p) return;
    openAccordionPanel("calcPanel");
    state.calcSide = p.side;
    document.querySelectorAll("#calcSideToggle button").forEach((b) => {
      b.classList.toggle("active", b.dataset.side === p.side);
    });
    document.getElementById("entryPriceInput").value = p.entry_mid;
    runCustomCalculator();
    document.getElementById("calcPanel")?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  });

  bindAccordions();

  document.getElementById("addCoinForm").addEventListener("submit", (e) => {
    e.preventDefault();
    const inp = document.getElementById("newCoinInput");
    let sym = inp.value.trim().toUpperCase().replace(/[^A-Z0-9]/g, "");
    if (!sym) return;
    if (sym !== "GOLD" && !sym.endsWith("USDT") && !sym.endsWith("USD")) {
      sym = `${sym}USDT`;
    }
    if (!state.watchlist.includes(sym)) {
      state.watchlist.push(sym);
      saveWatchlist();
    }
    inp.value = "";
    state.asset = sym;
    hasFittedCurrentView = false;
    state.customEval = null;
    document.getElementById("customResult").classList.add("hidden");
    updateExchangeOptionsForAsset();
    renderWatchlist();
    fetchDashboard();
  });
}

function openAccordionPanel(panelId) {
  const panel = document.getElementById(panelId);
  if (!panel) return;
  panel.classList.add("is-open");
  const hdr = panel.querySelector(":scope > .accordion-header");
  if (hdr) hdr.setAttribute("aria-expanded", "true");
}
window.openAccordionPanel = openAccordionPanel;

function bindAccordions() {
  document.querySelectorAll(".accordion-panel > .accordion-header").forEach((hdr) => {
    const toggle = (e) => {
      if (e && e.target && e.target.closest(".accordion-no-toggle, button, select, a, input")) return;
      const panel = hdr.closest(".accordion-panel");
      if (!panel) return;
      const isOpen = panel.classList.toggle("is-open");
      hdr.setAttribute("aria-expanded", isOpen ? "true" : "false");
    };
    hdr.addEventListener("click", toggle);
    hdr.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        toggle(e);
      }
    });
  });
}

document.addEventListener("DOMContentLoaded", () => {
  applySavedOverlayCheckboxes();
  initChart();
  updateExchangeOptionsForAsset();
  renderWatchlist();
  bindEvents();
  if (window.AureusAlerts) window.AureusAlerts.init();
  fetchDashboard();
  // Live Spot Gold, Bybit & Active Feed poll every 2 seconds for real-time TradingView sync
  setInterval(pollLivePrice, 2000);
  // Full technical, macro & news refresh every 60 seconds (preserves user chart viewport)
  setInterval(() => fetchDashboard(false), 60000);
});
