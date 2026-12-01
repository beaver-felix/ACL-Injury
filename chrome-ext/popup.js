const BACKEND_URL = "http://127.0.0.1:8081";
const AUTH_KEYS = ["authToken", "user", "gatewayUrl", "gatewayToken", "gatewayExp", "gatewayStatus"];
const $ = (id) => document.getElementById(id);

const setMsg = (text, ok = false) => {
  const el = $("msg");
  el.textContent = text || "";
  el.className = ok ? "msg ok" : "msg";
};

async function fetchJSON(url, opts = {}) {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), 5000);
  try {
    const resp = await fetch(url, { ...opts, signal: ctrl.signal });
    return { ok: resp.ok, status: resp.status, body: await resp.json().catch(() => ({})) };
  } catch (err) {
    throw new Error(err?.name === "AbortError" ? "Server timed out (is backend running?)" : "Cannot reach auth server (is backend running?)");
  } finally {
    clearTimeout(timer);
  }
}

async function getBackendUrl() {
  const { backendUrl } = await chrome.storage.local.get(["backendUrl"]);
  return (backendUrl || BACKEND_URL).replace(/\/+$/, "");
}

async function assignGateway(backendUrl, authToken) {
  const res = await fetchJSON(`${backendUrl}/v1/gateway`, { headers: { Authorization: `Bearer ${authToken}` } });
  if (!res.ok) throw new Error(res.body.error || `Gateway lookup failed (HTTP ${res.status})`);
  const gw = {
    gatewayUrl: (res.body.gateway_url || "").replace(/\/+$/, ""),
    gatewayToken: res.body.gateway_token || "",
    gatewayExp: res.body.expires_at || 0,
    gatewayStatus: res.body.status || "unknown",
  };
  await chrome.storage.local.set(gw);
  return gw;
}

async function renderState() {
  const s = await chrome.storage.local.get(["authToken", "user", "gatewayUrl", "gatewayStatus", "enabled", "locale", "lastScan"]);
  $("enabledToggle").checked = s.enabled !== false;
  $("localeSelect").value = s.locale === "vi" ? "vi" : "en";
  const loggedIn = Boolean(s.authToken && s.user);
  $("authSection").classList.toggle("hidden", loggedIn);
  $("dashSection").classList.toggle("hidden", !loggedIn);
  $("statusDot").className = loggedIn && s.enabled !== false ? "dot on" : "dot off";
  if (!loggedIn) return;
  $("userLabel").textContent = `${s.user.username} (${s.user.role})`;
  $("gwLabel").textContent = s.gatewayUrl ? `${s.gatewayUrl}${s.gatewayStatus ? ` [${s.gatewayStatus}]` : ""}` : "(waiting for gateway)";
  const ls = s.lastScan;
  $("scanLabel").textContent = !ls
    ? "Waiting for input on a webpage..."
    : !ls.ok
      ? `Error: ${ls.error}`
      : `${ls.verdict} (${ls.category}, ${Math.round((ls.risk || 0) * 100)}% risk, ${ls.latencyMs}ms)`;
}

chrome.storage.onChanged.addListener((changes, area) => {
  if (area === "local" && changes.lastScan) renderState();
});

async function submitAuth(endpoint) {
  const username = $("username").value.trim(), password = $("password").value;
  if (!username || !password) return setMsg("Enter username and password.");
  $("loginBtn").disabled = $("registerBtn").disabled = true;
  setMsg("Signing in...", true);
  try {
    const backendUrl = await getBackendUrl();
    const res = await fetchJSON(`${backendUrl}${endpoint}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username, password }),
    });
    if (!res.ok) return setMsg(res.body.error || `HTTP ${res.status}`);
    await chrome.storage.local.set({ authToken: res.body.token, user: res.body.user });
    try {
      const gw = await assignGateway(backendUrl, res.body.token);
      setMsg(`Connected (${gw.gatewayStatus}).`, true);
    } catch (gwErr) {
      setMsg(`Logged in, gateway pending: ${gwErr.message}`);
    }
    $("password").value = "";
    await renderState();
  } catch (err) {
    setMsg(err.message || "Authentication failed");
  } finally {
    $("loginBtn").disabled = $("registerBtn").disabled = false;
  }
}

$("authSection").addEventListener("submit", (e) => { e.preventDefault(); submitAuth("/v1/auth/login"); });
$("registerBtn").addEventListener("click", () => submitAuth("/v1/auth/register"));

$("logoutBtn").addEventListener("click", async () => {
  const { authToken } = await chrome.storage.local.get(["authToken"]);
  if (authToken) {
    fetchJSON(`${await getBackendUrl()}/v1/auth/logout`, {
      method: "POST",
      headers: { Authorization: `Bearer ${authToken}` },
    }).catch(() => {});
  }
  await chrome.storage.local.remove(AUTH_KEYS);
  setMsg("Logged out.", true);
  await renderState();
});

$("refreshGwBtn").addEventListener("click", async () => {
  setMsg("Refreshing gateway...", true);
  try {
    const { authToken } = await chrome.storage.local.get(["authToken"]);
    const gw = await assignGateway(await getBackendUrl(), authToken);
    setMsg(`Gateway: ${gw.gatewayStatus}`, true);
    await renderState();
  } catch (err) {
    setMsg(err.message || "Refresh failed");
  }
});

$("enabledToggle").addEventListener("change", async (e) => { await chrome.storage.local.set({ enabled: e.target.checked }); await renderState(); });
$("localeSelect").addEventListener("change", (e) => chrome.storage.local.set({ locale: e.target.value }));
renderState();
