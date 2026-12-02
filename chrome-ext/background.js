<<<<<<< HEAD
importScripts("scan.js");
chrome.runtime.onMessage.addListener((msg,sender,reply)=>{
  if(sender.id!==chrome.runtime.id || !sender.tab || msg?.type!=="guard-assess" || typeof msg.text!=="string")return false;
  assess(LOCAL_BACKEND,minimize(msg.text.slice(0,240)),null).then(reply,()=>reply("Chưa thể xác minh. Hãy kiểm tra qua kênh chính thức."));
  return true;
=======
/* AntiScam MV3 background service worker */

const DEFAULT_BACKEND_URL = "http://127.0.0.1:8081";
const MIN_CAPTURE_GAP_MS = 900;
const FETCH_TIMEOUT_MS = 10000;
const AUTH_KEYS = ["authToken", "user", "gatewayUrl", "gatewayToken", "gatewayExp", "gatewayStatus"];
const tabState = new Map();

function fnv1a(str) {
  let h = 2166136261;
  for (let i = 0; i < str.length; i++) h = Math.imul(h ^ str.charCodeAt(i), 16777619) >>> 0;
  return h.toString(16);
}

function setBadge(tabId, text, color) {
  chrome.action.setBadgeText({ tabId, text }).catch(() => {});
  if (color) chrome.action.setBadgeBackgroundColor({ tabId, color }).catch(() => {});
}

async function fetchWithTimeout(url, opts = {}, ms = FETCH_TIMEOUT_MS) {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), ms);
  try {
    return await fetch(url, { ...opts, signal: ctrl.signal });
  } finally {
    clearTimeout(timer);
  }
}

async function getConfig() {
  const d = await chrome.storage.local.get(["backendUrl", "authToken", "gatewayUrl", "gatewayToken", "gatewayExp", "enabled", "locale", "sessionId"]);
  let sessionId = d.sessionId;
  if (!sessionId) {
    sessionId = "ext_" + crypto.randomUUID().replace(/-/g, "").slice(0, 20);
    await chrome.storage.local.set({ sessionId });
  }
  return {
    backendUrl: (d.backendUrl || DEFAULT_BACKEND_URL).replace(/\/+$/, ""),
    authToken: d.authToken || "",
    gatewayUrl: (d.gatewayUrl || "").replace(/\/+$/, ""),
    gatewayToken: d.gatewayToken || "",
    gatewayExp: d.gatewayExp || 0,
    enabled: d.enabled !== false,
    locale: d.locale === "vi" ? "vi" : "en",
    sessionId,
  };
}

async function ensureGateway(cfg, force = false) {
  const nearExp = cfg.gatewayExp > 0 && cfg.gatewayExp - Math.floor(Date.now() / 1000) < 60;
  if (!force && cfg.gatewayUrl && !nearExp) return { gatewayUrl: cfg.gatewayUrl, gatewayToken: cfg.gatewayToken };
  if (!cfg.authToken) throw new Error("not logged in");
  const resp = await fetchWithTimeout(`${cfg.backendUrl}/v1/gateway`, { headers: { Authorization: `Bearer ${cfg.authToken}` } });
  if (resp.status === 401) {
    await chrome.storage.local.remove(AUTH_KEYS);
    throw new Error("session expired");
  }
  if (!resp.ok) throw new Error(`backend HTTP ${resp.status}`);
  const gw = await resp.json();
  const out = {
    gatewayUrl: (gw.gateway_url || "").replace(/\/+$/, ""),
    gatewayToken: gw.gateway_token || "",
    gatewayExp: gw.expires_at || 0,
    gatewayStatus: gw.status || "unknown",
  };
  await chrome.storage.local.set(out);
  return out;
}

function inferSurfaceType(rawUrl) {
  try {
    const u = new URL(rawUrl), host = u.hostname.toLowerCase(), path = u.pathname.toLowerCase();
    if (/(web\.telegram|messenger|discord|slack|zalo|whatsapp|teams\.microsoft)/.test(host)) return "chat";
    if (/(mail\.google|outlook\.live|outlook\.office|mail\.yahoo|proton\.me)/.test(host)) return "email";
    if (host.includes("tiktok.com") || (host.includes("instagram.com") && /\/reels?\b/.test(path)) || (host.includes("youtube.com") && path.includes("/shorts"))) return "short_video";
    return "webpage";
  } catch (err) {
    console.debug("surface fallback:", err);
    return "unknown";
  }
}

function extractHost(rawUrl) {
  try {
    return new URL(rawUrl).hostname.toLowerCase();
  } catch (err) {
    console.debug("host fallback:", err);
    return "";
  }
}

function pageKey(rawUrl) {
  try {
    const u = new URL(rawUrl);
    return fnv1a(`${u.origin}${u.pathname}`);
  } catch (err) {
    console.debug("pageKey fallback:", err);
    return "0";
  }
}

async function prepareFrame(rawBlob) {
  const bmp = await createImageBitmap(rawBlob);
  try {
    const sc = new OffscreenCanvas(16, 16);
    const ctx = sc.getContext("2d", { willReadFrequently: true });
    ctx.drawImage(bmp, 0, 0, 16, 16);
    const px = ctx.getImageData(0, 0, 16, 16).data;
    let h = 2166136261;
    for (let i = 0; i < px.length; i += 4) {
      h = Math.imul(h ^ ((px[i] * 77 + px[i + 1] * 150 + px[i + 2] * 29) >> 13), 16777619) >>> 0;
    }
    let uploadBlob = rawBlob;
    if (bmp.width > 1280 || bmp.height > 1280) {
      const s = 1280 / Math.max(bmp.width, bmp.height);
      const w = Math.max(64, Math.round(bmp.width * s)), h2 = Math.max(64, Math.round(bmp.height * s));
      const out = new OffscreenCanvas(w, h2);
      out.getContext("2d").drawImage(bmp, 0, 0, w, h2);
      uploadBlob = await out.convertToBlob({ type: "image/jpeg", quality: 0.75 });
    }
    return { visualSig: String(h), uploadBlob };
  } finally {
    bmp.close();
  }
}

async function analyzeTab(msg, sender, priority = false) {
  const tab = sender.tab;
  if (!tab?.id || !tab.active || !tab.url || !/^https?:\/\//.test(tab.url)) return { skipped: "inactive" };
  const cfg = await getConfig();
  if (!cfg.enabled || !cfg.authToken) return { skipped: "disabled" };
  const win = await chrome.windows.get(tab.windowId).catch(() => null);
  if (!win?.focused) return { skipped: "unfocused" };

  const now = Date.now();
  const state = tabState.get(tab.id) || { seq: 0, lastRenderedSeq: 0, lastCaptureMs: 0, lastSig: "", inFlightCount: 0 };
  if (!priority && (state.inFlightCount > 0 || now - state.lastCaptureMs < MIN_CAPTURE_GAP_MS)) return { skipped: "throttled" };
  state.inFlightCount += 1;
  state.lastCaptureMs = now;
  tabState.set(tab.id, state);

  try {
    const dataUrl = await chrome.tabs.captureVisibleTab(tab.windowId, { format: "jpeg", quality: 75 });
    const { visualSig, uploadBlob: blob } = await prepareFrame(await (await fetch(dataUrl)).blob());
    const domBlocks = Array.isArray(msg.domBlocks) ? msg.domBlocks.slice(0, 24) : [];
    const visualRegions = Array.isArray(msg.visualRegions) ? msg.visualRegions.slice(0, 16) : [];
    const domHash = domBlocks.length ? fnv1a(domBlocks.map((b) => b.text).join("|")) : "";
    const visHash = visualRegions.length
      ? fnv1a(visualRegions.map((r) => `${r.id || ""}:${r.bbox.map((v) => v.toFixed(2)).join(",")}:${r.kind}`).join("|"))
      : "";
    const combinedSig = `${tab.url}|${visualSig}|${domHash}|${visHash}`;
    if (!priority && combinedSig === state.lastSig) return { skipped: "no_new_data" };

    setBadge(tab.id, "...", "#ec4899");
    let gw = await ensureGateway(cfg, false);
    const reqSeq = ++state.seq;
    const metadata = {
      session_id: cfg.sessionId,
      tab_id: `t${tab.id}_${pageKey(tab.url)}`,
      frame_seq: reqSeq,
      timestamp_ms: now,
      surface_type: inferSurfaceType(tab.url),
      locale: cfg.locale,
      page_host: extractHost(tab.url),
      ...(domBlocks.length ? { dom_blocks: domBlocks } : {}),
      ...(visualRegions.length ? { visual_regions: visualRegions } : {}),
    };

    const postAnalyze = (g) => {
      const form = new FormData();
      form.append("image", blob, "frame.jpg");
      form.append("metadata", JSON.stringify(metadata));
      const headers = g.gatewayToken ? { Authorization: `Bearer ${g.gatewayToken}` } : {};
      return fetchWithTimeout(`${g.gatewayUrl}/v1/analyze`, { method: "POST", headers, body: form }, priority ? 3000 : FETCH_TIMEOUT_MS);
    };

    let resp;
    try {
      resp = await postAnalyze(gw);
      if (resp.status === 401) resp = await postAnalyze((gw = await ensureGateway(cfg, true)));
    } catch (netErr) {
      console.warn("gateway failed, refreshing from backend:", netErr);
      resp = await postAnalyze((gw = await ensureGateway(cfg, true)));
    }

    if (!resp.ok) {
      const errBody = await resp.json().catch(() => ({}));
      const error = errBody.error?.code || `HTTP ${resp.status}`;
      setBadge(tab.id, "ERR", "#dc2626");
      await chrome.storage.local.set({ lastScan: { ok: false, error, at: now, url: tab.url } });
      return { ok: false, error };
    }

    const result = await resp.json();
    if (reqSeq < state.lastRenderedSeq) return { ok: true, stale: true, payload: result };
    state.lastRenderedSeq = reqSeq;
    state.lastSig = combinedSig;

    const badge = result.verdict === "malicious" ? ["!!", "#dc2626"] : result.verdict === "suspicious" ? ["!", "#d97706"] : ["OK", "#10b981"];
    setBadge(tab.id, badge[0], badge[1]);
    await chrome.storage.local.set({
      lastScan: {
        ok: true, verdict: result.verdict, category: result.dominant_category, risk: result.risk_score,
        latencyMs: Math.round(result.latency_ms || 0), dedup: Boolean(result.dedup_hit),
        directives: (result.directives || []).length, at: now,
      },
    });

    const meta = { captureUrl: msg.captureUrl || tab.url, captureScrollY: typeof msg.captureScrollY === "number" ? msg.captureScrollY : 0 };
    if (!priority) chrome.tabs.sendMessage(tab.id, { type: "RENDER_DIRECTIVES", payload: result, meta }).catch(() => {});
    return { ok: true, payload: result, meta };
  } catch (err) {
    const error = String(err.message || err);
    setBadge(tab.id, "ERR", "#dc2626");
    await chrome.storage.local.set({ lastScan: { ok: false, error, at: now } });
    console.warn("antiscam snapshot error:", err);
    return { ok: false, error };
  } finally {
    state.inFlightCount = Math.max(0, state.inFlightCount - 1);
  }
}

chrome.tabs.onRemoved.addListener((id) => tabState.delete(id));
chrome.storage.onChanged.addListener((c, area) => { if (area === "local" && c.authToken && !c.authToken.newValue) tabState.clear(); });

chrome.action.onClicked.addListener(async () => {
  const url = chrome.runtime.getURL("popup.html");
  const [tab] = await chrome.tabs.query({ url });
  if (tab?.id) {
    await chrome.tabs.update(tab.id, { active: true });
    if (tab.windowId) await chrome.windows.update(tab.windowId, { focused: true });
    return;
  }
  await chrome.tabs.create({ url });
});

chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  if (msg?.type === "INPUT_SNAPSHOT" || msg?.type === "VERIFY_ACTION") {
    analyzeTab(msg, sender, msg.type === "VERIFY_ACTION").then(sendResponse);
    return true;
  }
  return false;
>>>>>>> ea2f7d0 (tune models)
});
