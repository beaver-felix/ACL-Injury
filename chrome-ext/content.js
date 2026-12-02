/* AntiScam MV3 content script: DOM fast-path + visual ad crops + anchored Shadow DOM shields + click/submit gate */

(() => {
  if (window.__antiscamLoaded) return;
  window.__antiscamLoaded = true;

  const HOST_ID = "__antiscam_overlay_root__";
  const THROTTLE_MS = 1000, MUTATION_DEBOUNCE_MS = 650, SCROLL_SETTLE_MS = 1200, SAFE_CACHE_TTL_MS = 45000;
  const RE_RISKY_ACTION =
    /(g[ửu]i\s*(ngay\s*)?m[aã]\s*otp|chuy[eể]n\s*kho[aả]n\s*(g[aấ]p|kh[aẩ]n\s*c[aấ]p|ngay)|t[aà]i\s*kho[aả]n\s*(c[uủ]a\s*b[aạ]n\s*)?(s[aắ]p\s*)?b[iị]\s*kh[oó]a|tr[uú]ng\s*th[uưở][oở]ng\s*(iphone|mi[eễ]n\s*ph[ií]|ti[eề]n)|n[oổ]\s*h[uũ]|t[aà]i\s*x[iỉ]u|nh[aà]\s*c[aá]i|vay\s*(nhanh|si[eê]u\s*t[oố]c)\s*.*(cccd|cmnd)|qu[eé]t\s*m[aã]\s*qr\s*(nh[aậ]n|g[aấ]p\s*[đd][oô]i|crypto|bitcoin|usdt)|verify\s*(your\s*)?(password|card|pin)\s*(now|immediately)|account\s*(has\s*been\s*|will\s*be\s*)?(permanently\s*)?(suspended|locked|disabled)|claim\s*(your\s*)?(free\s*)?(iphone|prize|reward|cash\s*prize)|bitcoin\s*giveaway|2x\s*(btc|eth|crypto|usdt)|urgent\s*(wire|transfer|deposit)|overdue\s*invoice|virus(es)?\s*detected)/i;
  const RE_SENSITIVE_INPUT = /(pass|otp|pin|cvv|card[-_ ]?num|iban|mật\s*khẩu|mã\s*otp|số\s*thẻ)/i;
  const TRUSTED_HOST_SUFFIXES = [
    "google.com", "github.com", "stackoverflow.com", "wikipedia.org", "microsoft.com",
    "apple.com", "paypal.com", "amazon.com", "netflix.com", "spotify.com", "facebook.com",
    "youtube.com", "shopee.vn", "lazada.vn", "tiki.vn", "thegioididong.com", "fptshop.com.vn",
    "vnexpress.net", "tuoitre.vn", "thanhnien.vn", "dantri.com.vn", "vietcombank.com.vn",
    "techcombank.com.vn", "bidv.com.vn", "mbbank.com.vn", "acb.com.vn", "vpbank.com.vn",
    "tpb.vn", "momo.vn", "zalopay.vn", "localhost", "127.0.0.1",
  ];
  const BRAND_HOST_RE = /(paypal|vietcombank|techcombank|bidv|mbbank|vpbank|momo|zalopay|vneid|icloud|microsoft|appleid|dhl|usps|vnpost)/i;
  const PHISH_HOST_RE = /(verify|login|secure|unlock|suspend|account|xacminh|baomat|hoantien|trungthuong|nhanthuong|capnhat)/i;
  const AD_HINT_RE = /(^|[-_ ])(ads?|adsbygoogle|banner|sponsor|promo|popup|floating[-_]?ad|sticky[-_]?ad|bet|casino|nhacai|float|catfish)($|[-_ ])/i;
  const SKIP_TAGS = new Set("SCRIPT STYLE NOSCRIPT SVG TEMPLATE HEAD META LINK IFRAME CANVAS".split(" "));
  const INLINE_TAGS = new Set("SPAN B STRONG EM I U SMALL FONT MARK CODE ABBR TIME SUB SUP".split(" "));
  const CARD_SELECTOR = "article, form, li, [role='listitem'], [role='article'], [role='dialog'], [role='alert']";
  const CHROME_SELECTOR = "nav, header, footer, [role='navigation'], [role='banner'], [role='contentinfo']";
  const PRIORITY_VISUAL_SELECTOR =
    "iframe, ins, [data-ad], [data-ad-slot], img[src*='.gif'], img[src*='gif'], img[data-src*='.gif'], img[onclick], video[autoplay][loop], [class*='banner'], [id*='banner'], [class*='ads'], [id*='ads'], [class*='ad-'], [id*='ad-'], [class*='catfish'], [class*='float-ad'], [class*='sticky-ad']";
  const LINKED_VISUAL_SELECTOR = "a[href] img, a[href] picture, a[href] video";
  const CHILD_AD_SELECTOR = "iframe, ins, a[href] img, a[href] picture, a[href] video, img[src*='.gif'], video[autoplay][loop]";
  const SHARED_HOSTS = new Set(
    "facebook.com www.facebook.com m.facebook.com fb.com youtube.com www.youtube.com youtu.be x.com twitter.com instagram.com www.instagram.com tiktok.com www.tiktok.com t.me telegram.me zalo.me reddit.com www.reddit.com github.com google.com www.google.com bit.ly tinyurl.com linktr.ee".split(" ")
  );
  const GENERIC_SEGS = new Set(
    "watch shorts reel reels share sharer sharer.php groups pages profile.php photo photo.php story.php search home login signup r p".split(" ")
  );
  const CAT_LABELS = { social_engineering: "Scam Alert", scam_email: "Phishing Email", scam_ad: "Scam Ad", scam_video: "Scam Video" };

  let active = false, lastTriggerMs = 0, lastSig = "", lastRenderedUrl = location.href;
  let lastSafeUrl = "", lastSafeAt = 0, lastPillScrollY = 0, lastVerdict = "safe";
  let scrollTimer = null, mutTimer = null, clearTimer = null, followUpTimer = null;
  let verifying = false, rafPending = false, visualSeq = 0, hasMoreUncensoredAds = false;
  let lastDomItems = [], lastVisualItems = [], activeBindings = [], shadowRoot = null, statusPillEl = null;

  const allowedEls = new WeakSet();
  const dismissedKeys = new Set();
  const visualRegionMap = new Map(), blockedAdLinks = new Map(), blockedAdSrcs = new Map();

  const norm = (s) => (s || "").toLowerCase().replace(/\s+/g, " ").trim();
  const tokenize = (s) => new Set(norm(s).split(/[^\p{L}\p{N}]+/u).filter((p) => p.length >= 3));
  const quickSig = () => `${location.href}|${Math.round(window.scrollY / 80)}|${document.title}`;
  const clamp01 = (v) => Math.max(0, Math.min(1, v));
  const fmtCat = (c) => CAT_LABELS[c] || (c || "Scam Alert").replace(/_/g, " ");

  function mk(tag, cls, text, ...kids) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    if (kids.length) e.append(...kids);
    return e;
  }

  function isElVisible(el) {
    if (!el?.isConnected) return false;
    if (typeof el.checkVisibility === "function") {
      try { return el.checkVisibility({ checkOpacity: true, checkVisibilityCSS: true }); }
      catch (err) { console.debug("checkVisibility fallback:", err); }
    }
    const cs = getComputedStyle(el);
    return cs.display !== "none" && cs.visibility !== "hidden" && parseFloat(cs.opacity || "1") > 0.05;
  }

  function syncActiveState() {
    chrome.storage.local.get(["authToken", "enabled"], (s) => {
      const was = active;
      active = Boolean(s?.authToken && s.enabled !== false);
      if (!active) { clearAllBindings(); hideVerifyPill(); }
      else if (!was) setTimeout(() => triggerSnapshot(true), 500);
    });
  }
  syncActiveState();
  chrome.storage.onChanged.addListener((c, area) => { if (area === "local" && (c.authToken || c.enabled)) syncActiveState(); });

  function boxIoU(a, b) {
    const iw = Math.min(a[2], b[2]) - Math.max(a[0], b[0]), ih = Math.min(a[3], b[3]) - Math.max(a[1], b[1]);
    if (iw <= 0 || ih <= 0) return 0;
    const inter = iw * ih;
    const union = Math.max(0, a[2] - a[0]) * Math.max(0, a[3] - a[1]) + Math.max(0, b[2] - b[0]) * Math.max(0, b[3] - b[1]) - inter;
    return union > 0 ? inter / union : 0;
  }

  function isAlreadyBound(el) {
    return activeBindings.some((b) => b.el && (b.el === el || b.el.contains(el) || el.contains(b.el)));
  }

  function hasBlockedAncestor(node) {
    for (let cur = node instanceof Element ? node : node?.parentElement; cur && cur !== document.body; cur = cur.parentElement) {
      if (cur.dataset?.antiscamBlocked && !allowedEls.has(cur)) return cur;
    }
    return null;
  }

  const isSkipped = (el, targetEl) =>
    allowedEls.has(targetEl) || allowedEls.has(el) || isAlreadyBound(targetEl) || Boolean(hasBlockedAncestor(targetEl));

  function maybeWrapLink(el, linkEl) {
    if (!linkEl) return el;
    const r = el.getBoundingClientRect(), lr = linkEl.getBoundingClientRect();
    return lr.width <= r.width * 1.35 && lr.height <= r.height * 1.35 && lr.width >= r.width * 0.9 ? linkEl : el;
  }

  function getLinkInfo(el, curHost) {
    const linkEl = el.tagName === "A" ? el : el.closest?.("a[href]") || null;
    if (!linkEl?.href) return { linkEl, isExternal: false, host: "", key: "" };
    try {
      const u = new URL(linkEl.href, location.href), host = u.hostname.toLowerCase();
      if (!host) return { linkEl, isExternal: false, host: "", key: "" };
      const isExternal = host !== curHost && !host.endsWith("." + curHost);
      let key = isExternal ? host : "";
      if (SHARED_HOSTS.has(host)) {
        const segs = u.pathname.split("/").filter(Boolean), s0 = segs[0]?.toLowerCase() || "";
        if (!s0) key = "";
        else if (GENERIC_SEGS.has(s0)) {
          const id = u.searchParams.get("v") || u.searchParams.get("id");
          key = segs.length >= 2 ? `${host}/${s0}/${segs[1].toLowerCase()}` : id ? `${host}/${s0}?${id.toLowerCase()}` : "";
        } else key = `${host}/${s0}`;
      }
      return { linkEl, isExternal, host, key };
    } catch (err) {
      console.debug("href parse skipped:", err);
      return { linkEl, isExternal: false, host: "", key: "" };
    }
  }

  function getMediaSrc(el) {
    const m = el.tagName === "IMG" || el.tagName === "VIDEO" ? el : el.querySelector?.("img, video");
    const raw = String(m?.currentSrc || m?.src || m?.getAttribute("data-src") || "").trim();
    return raw.startsWith("data:") ? "" : raw;
  }

  function extractFileHint(rawUrl) {
    if (!rawUrl || rawUrl.startsWith("data:")) return "";
    try {
      const base = (new URL(rawUrl, location.href).pathname.split("/").pop() || "").replace(/\.[a-z0-9]{2,5}$/i, "");
      return base.split(/[^a-zA-Z0-9]+/)
        .filter((w) => w.length >= 3 && !/^\d+$/.test(w) && !/^(img|image|photo|thumb|icon|logo|pic|static|media|uploads?)$/i.test(w))
        .slice(0, 6).join(" ");
    } catch (err) {
      console.debug("file hint skipped:", err);
      return "";
    }
  }

  function extractDomBlocks() {
    const body = document.body;
    if (!body) return [];
    const vw = window.innerWidth || 1, vh = window.innerHeight || 1, t0 = performance.now();
    const grouped = new Map();
    const walker = document.createTreeWalker(body, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT, {
      acceptNode(n) {
        if (n.nodeType === 1) {
          return SKIP_TAGS.has(n.tagName) || n.id === HOST_ID || n.hidden || n.getAttribute("aria-hidden") === "true"
            ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_SKIP;
        }
        return n.nodeValue && n.nodeValue.trim().length >= 3 ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_SKIP;
      },
    });

    for (let node, accepted = 0; (node = walker.nextNode()) && accepted < 500 && grouped.size < 80;) {
      if ((accepted & 31) === 31 && performance.now() - t0 > 4.0) break;
      accepted++;
      const txt = node.nodeValue.replace(/\s+/g, " ").trim(), el = node.parentElement;
      if (txt.length < 3 || !el || SKIP_TAGS.has(el.tagName) || !isElVisible(el)) continue;
      let groupEl = el, gRect = el.getBoundingClientRect();
      if (gRect.width < 20 || gRect.height < 10 || gRect.bottom <= 2 || gRect.top >= vh - 2 || gRect.right <= 2 || gRect.left >= vw - 2) continue;
      if (INLINE_TAGS.has(el.tagName) && el.parentElement && el.parentElement !== body) {
        const pr = el.parentElement.getBoundingClientRect();
        if (pr.height <= vh * 0.45 && pr.width <= vw * 0.92 && pr.width >= 20 && pr.height >= 10) { groupEl = el.parentElement; gRect = pr; }
      }
      if (gRect.height > vh * 0.82 && gRect.width > vw * 0.92) continue;
      const entry = grouped.get(groupEl);
      if (entry) { if (entry.len < 260) { entry.texts.push(txt); entry.len += txt.length + 1; } }
      else grouped.set(groupEl, { texts: [txt], rect: gRect, len: txt.length });
    }

    const cands = [];
    for (const [el, info] of grouped) {
      const text = info.texts.join(" ").slice(0, 280).trim();
      if (text.length < 16 || text.split(/\s+/).length < 3) continue;
      const r = info.rect, bbox = [clamp01(r.left / vw), clamp01(r.top / vh), clamp01(r.right / vw), clamp01(r.bottom / vh)];
      if (bbox[2] - bbox[0] < 0.02 || bbox[3] - bbox[1] < 0.014) continue;
      const priority = (el.closest?.(CHROME_SELECTOR) ? 0.25 : 1.0) * (Math.min(text.length, 200) + 20);
      cands.push({ text, normText: norm(text), tokens: tokenize(text), bbox, el, priority });
    }
    const sel = cands.length > 24
      ? cands.slice().sort((a, b) => b.priority - a.priority).slice(0, 24).sort((a, b) => a.bbox[1] - b.bbox[1] || a.bbox[0] - b.bbox[0])
      : cands;
    lastDomItems = sel;
    return sel.map(({ text, bbox }) => ({ text, bbox }));
  }

  function extractVisualRegions() {
    const body = document.body;
    if (!body) return [];
    const vw = window.innerWidth || 1, vh = window.innerHeight || 1, vpArea = vw * vh, t0 = performance.now();
    const curHost = location.hostname.toLowerCase(), pool = [], seenRaw = new Set();
    for (const sel of [PRIORITY_VISUAL_SELECTOR, LINKED_VISUAL_SELECTOR]) {
      for (const n of body.querySelectorAll(sel)) {
        if (pool.length >= 220) break;
        if (!seenRaw.has(n)) { seenRaw.add(n); pool.push(n); }
      }
    }

    const cands = [], seenEls = new Set();
    for (let i = 0; i < pool.length; i++) {
      if ((i & 15) === 15 && performance.now() - t0 > 3.5) break;
      const el = pool[i];
      if (!el || el.id === HOST_ID || el.closest?.(`#${HOST_ID}`) || !isElVisible(el)) continue;
      const r = el.getBoundingClientRect();
      const validSize = (r.width >= 130 && r.height >= 42) || (r.width >= 240 && r.height >= 34) || (r.width >= 85 && r.height >= 240);
      if (!validSize || r.width > vw * 0.96 || r.height > vh * 0.78 || r.width * r.height > vpArea * 0.48) continue;
      const visW = Math.min(vw, r.right) - Math.max(0, r.left), visH = Math.min(vh, r.bottom) - Math.max(0, r.top);
      if (visW < 75 || visH < 30 || (visW * visH) / (r.width * r.height) < 0.45) continue;

      const tag = el.tagName, clsId = `${el.id || ""} ${typeof el.className === "string" ? el.className : ""}`;
      const isAdMarked = tag === "INS" || el.hasAttribute("data-ad") || el.hasAttribute("data-ad-slot") || AD_HINT_RE.test(clsId);
      if (isAdMarked && !["IFRAME", "IMG", "VIDEO", "INS"].includes(tag)) {
        let visKids = 0;
        for (const ch of el.querySelectorAll(CHILD_AD_SELECTOR)) {
          if (isElVisible(ch)) {
            const cr = ch.getBoundingClientRect();
            if (cr.width >= 80 && cr.height >= 30 && ++visKids >= 2) break;
          }
        }
        if (visKids >= 2) continue;
      }

      const { linkEl, isExternal, host: linkHost } = getLinkInfo(el, curHost);
      const rawSrc = String(el.currentSrc || el.src || el.getAttribute("data-src") || ""), srcLow = rawSrc.toLowerCase();
      const isGif = srcLow.includes(".gif") || srcLow.startsWith("data:image/gif") || srcLow.includes("/gif/") || srcLow.includes("format=gif");
      const isLoopVid = tag === "VIDEO" && el.autoplay && el.loop && (el.muted || el.hasAttribute("muted"));
      const aspect = r.width / Math.max(1, r.height);
      let targetEl = el, kind = "ad_slot", score = 0;

      if (tag === "IFRAME") { kind = "iframe"; score = 95; }
      else if (isGif || isLoopVid) {
        kind = "gif_ad"; score = 98 + (isExternal ? 12 : 0) + (aspect >= 2.4 || aspect <= 0.45 ? 8 : 0);
        targetEl = maybeWrapLink(el, linkEl);
      } else if (isAdMarked) { kind = "ad_slot"; score = 88; }
      else if (tag === "IMG" || tag === "PICTURE" || tag === "VIDEO") {
        const isBanUrl = srcLow.includes("banner") || srcLow.includes("ads");
        const hasClick = Boolean(el.onclick || el.hasAttribute("onclick"));
        const isBanShape = aspect >= 2.6 || aspect <= 0.45;
        const newTab = linkEl?.target === "_blank";
        if (!isExternal && !isBanUrl && !hasClick && !newTab && !isBanShape) continue;
        kind = isBanUrl || hasClick ? "ad_slot" : "linked_media";
        score = 50 + (isExternal ? 25 : 0) + (isBanUrl ? 20 : 0) + (hasClick ? 15 : 0) + (newTab ? 10 : 0) + (isBanShape ? 10 : 0);
        targetEl = maybeWrapLink(el, linkEl);
      } else continue;

      if (isSkipped(el, targetEl) || seenEls.has(targetEl)) continue;
      seenEls.add(targetEl);
      const tr = targetEl.getBoundingClientRect();
      const bbox = [clamp01(tr.left / vw), clamp01(tr.top / vh), clamp01(tr.right / vw), clamp01(tr.bottom / vh)];
      if (bbox[2] - bbox[0] < 0.04 || bbox[3] - bbox[1] < 0.03) continue;

      const imgSrc = rawSrc.startsWith("data:") ? "" : rawSrc || getMediaSrc(targetEl);
      const hint = [
        el.getAttribute("alt"), el.getAttribute("title"), el.getAttribute("aria-label"), linkEl?.getAttribute("title"),
        isGif || isAdMarked || isExternal ? extractFileHint(imgSrc) : "", isExternal ? linkHost : "",
      ].filter((s) => s && s.trim().length >= 3).join(" ").replace(/\s+/g, " ").trim().slice(0, 140);
      cands.push({ bbox, kind, hint, el: targetEl, score, imgSrc, linkHost: isExternal ? linkHost : "" });
    }

    cands.sort((a, b) => b.score - a.score);
    const picked = [];
    for (const c of cands) {
      if (picked.length >= 12) break;
      if (picked.some((p) => p.el === c.el || p.el.contains(c.el) || c.el.contains(p.el) || boxIoU(p.bbox, c.bbox) >= 0.55)) continue;
      const id = `vr_${++visualSeq}`;
      picked.push({ ...c, id });
      visualRegionMap.set(id, { el: c.el, imgSrc: c.imgSrc, linkHost: c.linkHost });
    }
    hasMoreUncensoredAds = cands.length > picked.length;
    while (visualRegionMap.size > 64) visualRegionMap.delete(visualRegionMap.keys().next().value);
    lastVisualItems = picked;
    return picked.map(({ id, bbox, kind, hint }) => ({ id, bbox, kind, hint }));
  }

  function collectPayload(type) {
    sweepMatchingAds();
    return { type, domBlocks: extractDomBlocks(), visualRegions: extractVisualRegions(), captureUrl: location.href, captureScrollY: window.scrollY };
  }

  function checkRouteChange() {
    if (location.href === lastRenderedUrl) return false;
    lastRenderedUrl = location.href; lastSafeUrl = ""; lastSafeAt = 0; lastVerdict = "safe";
    dismissedKeys.clear();
    clearAllBindings(); hideVerifyPill();
    return true;
  }

  function triggerSnapshot(force = false) {
    if (!active || document.visibilityState !== "visible" || !document.hasFocus()) return;
    if (checkRouteChange()) force = true;
    const now = Date.now(), sig = quickSig();
    if (!force && (now - lastTriggerMs < THROTTLE_MS || sig === lastSig)) return;
    lastTriggerMs = now; lastSig = sig;
    try { chrome.runtime.sendMessage(collectPayload("INPUT_SNAPSHOT"), () => void chrome.runtime.lastError); }
    catch (err) { console.debug("antiscam sendMessage skipped:", err); }
  }

  const observer = new MutationObserver((muts) => {
    if (!active || document.visibilityState !== "visible" || !document.hasFocus()) return;
    if (!muts.some((m) => Array.from(m.addedNodes).some((n) => n.nodeType === 1 && n.id !== HOST_ID))) return;
    clearTimeout(mutTimer);
    mutTimer = setTimeout(() => triggerSnapshot(true), MUTATION_DEBOUNCE_MS);
  });
  if (document.body) observer.observe(document.body, { childList: true, subtree: true });

  const onAction = () => triggerSnapshot(false);
  const onScroll = () => {
    scheduleReposition();
    if (Math.abs(window.scrollY - lastPillScrollY) > 450) {
      for (const b of activeBindings.slice()) if (!b.el && b.overlayEl?.classList.contains("pill")) releaseBinding(b);
    }
    if (!active) return;
    triggerSnapshot(false);
    clearTimeout(scrollTimer);
    scrollTimer = setTimeout(() => triggerSnapshot(true), SCROLL_SETTLE_MS);
  };
  const onRouteChange = () => { if (checkRouteChange()) setTimeout(() => triggerSnapshot(true), 350); };

  window.addEventListener("mousedown", onAction, { passive: true });
  window.addEventListener("keydown", onAction, { passive: true });
  window.addEventListener("scroll", onScroll, { passive: true });
  document.addEventListener("scroll", scheduleReposition, { passive: true, capture: true });
  window.addEventListener("wheel", onScroll, { passive: true });
  window.addEventListener("resize", scheduleReposition, { passive: true });
  window.addEventListener("popstate", onRouteChange, { passive: true });
  window.addEventListener("hashchange", onRouteChange, { passive: true });

  function getLayer() {
    if (shadowRoot) return shadowRoot;
    const host = document.createElement("div");
    host.id = HOST_ID;
    host.style.cssText = "position:fixed;inset:0;z-index:2147483647;pointer-events:none;font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;";
    shadowRoot = host.attachShadow({ mode: "closed" });
    const style = document.createElement("style");
    style.textContent = `
      *,*::before,*::after{box-sizing:border-box;margin:0;padding:0}
      .veil{position:fixed;overflow:hidden;pointer-events:auto;display:flex;align-items:center;justify-content:center;border-radius:10px;color:#4a1d32;transition:box-shadow .15s}
      .veil.blur-card{background:rgba(255,241,246,.74);backdrop-filter:blur(8px);-webkit-backdrop-filter:blur(8px);border:1.5px solid rgba(236,72,153,.55);box-shadow:inset 0 0 0 1px rgba(255,255,255,.55),0 4px 16px rgba(157,23,77,.12)}
      .veil.overlay{background:rgba(255,245,248,.90);backdrop-filter:blur(10px);-webkit-backdrop-filter:blur(10px);border:1.5px solid rgba(225,29,72,.68);box-shadow:0 6px 20px rgba(190,18,60,.16)}
      .veil.shield{background:rgba(255,241,246,.62);backdrop-filter:blur(6px);-webkit-backdrop-filter:blur(6px);border:1.5px dashed rgba(225,29,72,.72)}
      .veil.pulse{box-shadow:0 0 0 3px rgba(225,29,72,.85),0 6px 20px rgba(190,18,60,.24)}
      .inner{display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center;gap:6px;padding:12px 14px;max-width:min(340px,calc(100% - 16px));max-height:calc(100% - 12px);overflow:hidden;background:rgba(255,250,252,.94);border:1px solid #fbcfe8;border-radius:10px;box-shadow:0 6px 20px rgba(157,23,77,.12)}
      .head{display:flex;align-items:center;justify-content:center;gap:6px;max-width:100%;min-width:0}
      .dot{width:8px;height:8px;border-radius:50%;background:#e11d48;flex-shrink:0}
      .title{font-weight:700;font-size:12.5px;line-height:1.25;color:#9d174d;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;min-width:0}
      .desc{font-size:11.5px;line-height:1.38;color:#5b233d;display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;overflow:hidden;word-break:break-word}
      .btn{background:#fce7f3;color:#9d174d;border:1px solid #f9a8d4;border-radius:999px;padding:4px 12px;font-size:11px;font-weight:600;line-height:1.2;cursor:pointer;flex-shrink:0;white-space:nowrap}
      .btn:hover{background:#fbcfe8;border-color:#f472b6}.btn:active{transform:scale(.98)}
      .veil:not([data-size="full"]) .inner{width:100%;max-width:100%;height:100%;max-height:100%;background:transparent;border:none;box-shadow:none;border-radius:0}
      .veil:not([data-size="full"]) .top-bar{display:flex;align-items:center;justify-content:space-between;width:100%;min-width:0}
      .veil[data-size="compact"] .inner{align-items:stretch;text-align:left;padding:8px 10px;gap:5px}
      .veil[data-size="compact"] .top-bar{gap:8px}.veil[data-size="compact"] .head{justify-content:flex-start;flex:1}
      .veil[data-size="compact"] .desc{-webkit-line-clamp:2;font-size:11px;line-height:1.32}.veil[data-size="compact"] .btn{padding:3px 10px}
      .veil[data-size="micro"] .inner{flex-direction:row;justify-content:space-between;padding:2px 8px;gap:6px}
      .veil[data-size="micro"] .top-bar{gap:6px}.veil[data-size="micro"] .head{justify-content:flex-start;flex:1}
      .veil[data-size="micro"] .desc{display:none}.veil[data-size="micro"] .title{font-size:11px}.veil[data-size="micro"] .btn{padding:2px 8px;font-size:10.5px}
      .veil[data-size="tiny"] .inner{flex-direction:row;padding:2px 4px;gap:4px}.veil[data-size="tiny"] .top-bar{justify-content:center}
      .veil[data-size="tiny"] .head,.veil[data-size="tiny"] .desc{display:none}.veil[data-size="tiny"] .btn{padding:2px 8px;font-size:10px}
      .veil[data-size="full"] .top-bar{display:contents}.veil[data-size="full"] .head{order:1}.veil[data-size="full"] .desc{order:2}.veil[data-size="full"] .btn{order:3;margin-top:2px}
      .pill{position:fixed;right:16px;bottom:16px;width:min(336px,calc(100vw - 32px));max-height:180px;overflow:hidden;background:rgba(255,245,248,.96);backdrop-filter:blur(10px);-webkit-backdrop-filter:blur(10px);color:#4a1d32;border:1px solid #f9a8d4;border-left:4px solid #ec4899;border-radius:12px;padding:10px 12px;box-shadow:0 10px 28px rgba(157,23,77,.18);pointer-events:auto;display:flex;flex-direction:column;gap:6px}
      .pill-top{display:flex;align-items:center;justify-content:space-between;gap:8px}`;
    shadowRoot.appendChild(style);
    (document.documentElement || document.body).appendChild(host);
    return shadowRoot;
  }

  function restoreEl(b, allow) {
    if (b.el?.isConnected) {
      if (b.savedFilter !== null) b.el.style.filter = b.savedFilter;
      if (b.savedSelect !== null) b.el.style.userSelect = b.savedSelect;
      if (b.savedPtr !== null) b.el.style.pointerEvents = b.savedPtr;
      delete b.el.dataset.antiscamBlocked;
      if (allow) allowedEls.add(b.el);
    }
    b.overlayEl?.remove();
  }

  function clearTransientBindings() {
    activeBindings = activeBindings.filter((b) => {
      if (b.el?.isConnected) return true;
      b.overlayEl?.remove();
      return false;
    });
    clearTimeout(clearTimer);
  }

  function clearAllBindings() {
    for (const b of activeBindings) restoreEl(b, false);
    activeBindings = [];
    visualRegionMap.clear(); blockedAdLinks.clear(); blockedAdSrcs.clear();
    clearTimeout(clearTimer); clearTimeout(followUpTimer);
  }

  function releaseBinding(b) {
    if (b.dismissKey) dismissedKeys.add(b.dismissKey);
    restoreEl(b, true);
    activeBindings = activeBindings.filter((x) => x !== b);
  }

  function positionOverlay(b) {
    if (!b.overlayEl) return;
    const vw = window.innerWidth || 1, vh = window.innerHeight || 1;
    let l, t, r, bt;
    if (b.el?.isConnected) { ({ left: l, top: t, right: r, bottom: bt } = b.el.getBoundingClientRect()); }
    else if (b.fallbackBox) { [l, t, r, bt] = [b.fallbackBox[0] * vw, b.fallbackBox[1] * vh, b.fallbackBox[2] * vw, b.fallbackBox[3] * vh]; }
    else return;

    const vl = Math.max(4, l), vt = Math.max(4, t), w = Math.min(vw - 4, r) - vl, h = Math.min(vh - 4, bt) - vt;
    if (w < 24 || h < 14) { b.overlayEl.style.display = "none"; return; }
    const fw = Math.min(vw - 8, Math.max(84, w)), fh = Math.min(vh - 8, Math.max(28, h));
    const fl = Math.max(4, Math.min(vl, vw - fw - 4)), ft = Math.max(4, Math.min(vt, vh - fh - 4));
    Object.assign(b.overlayEl.style, { display: "flex", left: `${Math.round(fl)}px`, top: `${Math.round(ft)}px`, width: `${Math.round(fw)}px`, height: `${Math.round(fh)}px` });
    b.overlayEl.dataset.size = fw < 145 ? "tiny" : fh < 90 || fw < 230 ? "micro" : fh < 164 || fw < 310 ? "compact" : "full";
  }

  function scheduleReposition() {
    if (rafPending || !activeBindings.length) return;
    rafPending = true;
    requestAnimationFrame(() => { rafPending = false; for (const b of activeBindings) positionOverlay(b); });
  }

  function promoteToCard(el) {
    const vw = window.innerWidth || 1, vh = window.innerHeight || 1, br = el.getBoundingClientRect();
    const baseArea = Math.max(1, br.width * br.height);
    let cur = el;
    if (INLINE_TAGS.has(cur.tagName) && cur.parentElement && cur.parentElement !== document.body) {
      const pr = cur.parentElement.getBoundingClientRect();
      if (pr.width * pr.height <= baseArea * 3.5 && pr.height <= vh * 0.45 && pr.width <= vw * 0.85) cur = cur.parentElement;
    }
    for (let d = 0, p = cur.parentElement; d < 2 && p && p !== document.body; d++, p = p.parentElement) {
      const r = p.getBoundingClientRect();
      if (r.height > vh * 0.55 || r.width > vw * 0.85) break;
      if (p.matches(CARD_SELECTOR) && r.width * r.height <= baseArea * 4.5) { cur = p; break; }
    }
    return cur;
  }

  function anchorTextScore(anchor, item) {
    if (!anchor) return 0;
    const frags = anchor.split(/\[(?:OTP|PHONE|EMAIL|URL|CARD)\]/gi).map(norm).filter((s) => s.length >= 4);
    let fragScore = 0, totalLen = 0;
    for (const f of frags) { totalLen += f.length; if (item.normText.includes(f)) fragScore += f.length; }
    const aToks = tokenize(frags.join(" "));
    let hits = 0;
    if (aToks.size && item.tokens?.size) for (const t of aToks) if (item.tokens.has(t)) hits++;
    return Math.max(totalLen ? fragScore / totalLen : 0, aToks.size ? (hits / aToks.size) * 0.9 : 0);
  }

  function findTargetElement(dir, captureScrollY) {
    const vw = window.innerWidth || 1, vh = window.innerHeight || 1;
    const dY = ((captureScrollY || window.scrollY) - window.scrollY) / vh;
    const bbox = Array.isArray(dir.bbox) ? dir.bbox : [0.05, 0.05, 0.95, 0.95];
    const adjBox = [bbox[0], bbox[1] + dY, bbox[2], bbox[3] + dY];
    const anchor = (dir.ocr_text_anchor || "").trim();

    const byId = dir.region_id && visualRegionMap.get(dir.region_id);
    if (byId?.el?.isConnected) return byId.el;

    let bestEl = null, bestScore = 0.50;
    for (const v of lastVisualItems) {
      if (!v.el?.isConnected || !isElVisible(v.el)) continue;
      const iou = boxIoU(bbox, v.bbox);
      if (iou > bestScore) { bestScore = iou; bestEl = v.el; }
    }
    if (bestEl) return bestEl;

    bestEl = null; bestScore = 0;
    for (const item of lastDomItems) {
      if (!item.el?.isConnected || !isElVisible(item.el)) continue;
      const iou = boxIoU(bbox, item.bbox), tScore = anchorTextScore(anchor, item);
      const sc = anchor.length >= 4 ? (tScore < 0.35 && iou < 0.25 ? 0 : tScore * 0.72 + iou * 0.28) : (iou < 0.22 ? 0 : iou);
      if (sc > bestScore) { bestScore = sc; bestEl = item.el; }
    }
    if (bestEl) return promoteToCard(bestEl);

    const cx = Math.max(2, Math.min(vw - 2, ((adjBox[0] + adjBox[2]) / 2) * vw));
    const cy = Math.max(2, Math.min(vh - 2, ((adjBox[1] + adjBox[3]) / 2) * vh));
    bestEl = null; bestScore = 0.20;
    for (const h of document.elementsFromPoint(cx, cy)) {
      if (h === document.documentElement || h === document.body || h.id === HOST_ID) continue;
      const r = h.getBoundingClientRect();
      if (r.height > vh * 0.65 || r.width > vw * 0.90 || r.width < 20 || r.height < 12) continue;
      const iou = boxIoU(adjBox, [r.left / vw, r.top / vh, r.right / vw, r.bottom / vh]);
      if (iou > bestScore) { bestScore = iou; bestEl = h; }
    }
    return bestEl ? promoteToCard(bestEl) : null;
  }

  function makePillEl(titleText, descText, btnLabel, onClick) {
    const btn = mk("button", "btn", btnLabel);
    btn.onclick = onClick;
    return mk("div", "pill", null,
      mk("div", "pill-top", null, mk("div", "head", null, mk("span", "dot"), mk("div", "title", titleText)), btn),
      mk("div", "desc", descText)
    );
  }

  function bindElementShield(targetEl, dir, meta = {}) {
    const dismissKey = (targetEl && getMediaSrc(targetEl)) || (dir.ocr_text_anchor ? `anc:${norm(dir.ocr_text_anchor)}` : "");
    if (dismissKey && dismissedKeys.has(dismissKey)) return false;
    if (targetEl && (allowedEls.has(targetEl) || isAlreadyBound(targetEl))) return false;
    const cls = dir.action === "overlay_warning" ? "overlay" : dir.action === "block_interaction" ? "shield" : "blur-card";
    const expl = dir.human_explanation || "Potentially malicious content blocked.";
    const btn = mk("button", "btn", "Reveal");
    const veil = mk("div", `veil ${cls}`, null,
      mk("div", "inner", null,
        mk("div", "top-bar", null, mk("div", "head", null, mk("span", "dot"), mk("div", "title", `${fmtCat(dir.category)} · ${Math.round((dir.confidence || 0) * 100)}%`)), btn),
        mk("div", "desc", expl)
      )
    );
    veil.title = expl;
    if (targetEl) {
      const rad = parseFloat(getComputedStyle(targetEl).borderRadius || "0");
      if (Number.isFinite(rad) && rad > 0) veil.style.borderRadius = `${Math.max(6, Math.min(14, Math.round(rad)))}px`;
    }

    const dY = ((meta.captureScrollY || window.scrollY) - window.scrollY) / (window.innerHeight || 1);
    const rb = Array.isArray(dir.bbox) ? dir.bbox : [0.05, 0.05, 0.95, 0.95];
    const binding = { el: targetEl, savedFilter: null, savedSelect: null, savedPtr: null, overlayEl: veil, dismissKey, fallbackBox: [rb[0], rb[1] + dY, rb[2], rb[3] + dY] };
    if (targetEl) {
      targetEl.dataset.antiscamBlocked = dir.directive_id || "1";
      binding.savedFilter = targetEl.style.filter; binding.savedSelect = targetEl.style.userSelect; binding.savedPtr = targetEl.style.pointerEvents;
      targetEl.style.filter = "blur(10px)"; targetEl.style.userSelect = "none";
      if (targetEl.tagName === "IFRAME") targetEl.style.pointerEvents = "none";
    }
    btn.onclick = (e) => { e.stopPropagation(); releaseBinding(binding); };
    getLayer().appendChild(veil);
    activeBindings.push(binding);
    positionOverlay(binding);
    return true;
  }

  function recordConfirmedScamAd(targetEl, dir) {
    if (!targetEl || dir.category !== "scam_ad") return;
    const { key } = getLinkInfo(targetEl, location.hostname.toLowerCase()), src = getMediaSrc(targetEl);
    const tpl = {
      directive_id: dir.directive_id || "ad_prop", action: dir.action || "blur_region",
      category: dir.category, confidence: dir.confidence || 0.9, human_explanation: dir.human_explanation || "Likely scam ad blocked.",
    };
    if (key) blockedAdLinks.set(key, tpl);
    if (src && src.length >= 12) blockedAdSrcs.set(src, tpl);
  }

  function sweepMatchingAds() {
    if (!active || (!blockedAdLinks.size && !blockedAdSrcs.size) || !document.body) return;
    const curHost = location.hostname.toLowerCase();
    const nodes = document.body.querySelectorAll("a[href] img, a[href] video, img[src], video[src], iframe[src]");
    for (let i = 0; i < nodes.length && i < 200; i++) {
      const el = nodes[i];
      if (!el || el.id === HOST_ID || !isElVisible(el)) continue;
      const { linkEl, key } = getLinkInfo(el, curHost), src = getMediaSrc(el);
      const tpl = (src && blockedAdSrcs.get(src)) || (key && blockedAdLinks.get(key));
      if (!tpl) continue;
      const targetEl = maybeWrapLink(el, linkEl);
      if (!isSkipped(el, targetEl)) bindElementShield(targetEl, tpl);
    }
  }

  function renderDirectives(payload, meta = {}) {
    if ((meta.captureUrl && meta.captureUrl !== location.href) || !payload) return;
    lastVerdict = payload.verdict || "safe";
    if (payload.verdict === "safe" || !Array.isArray(payload.directives) || !payload.directives.length) {
      lastSafeUrl = location.href; lastSafeAt = Date.now();
      clearTransientBindings();
      return;
    }
    clearTransientBindings();
    let maxTTL = 0, renderedPill = false;
    for (const dir of payload.directives) {
      if (dir.action === "badge_warn") {
        if (renderedPill || (dir.confidence || 0) < 0.74) continue;
        renderedPill = true; lastPillScrollY = window.scrollY;
        maxTTL = Math.max(maxTTL, dir.ttl_ms || 6000);
        const binding = { el: null, savedFilter: null, savedSelect: null, savedPtr: null, overlayEl: null, fallbackBox: null };
        binding.overlayEl = makePillEl(
          `${fmtCat(dir.category)} (${Math.round((dir.confidence || 0) * 100)}%)`,
          dir.human_explanation || "Suspicious content detected.", "Dismiss", () => releaseBinding(binding)
        );
        getLayer().appendChild(binding.overlayEl);
        activeBindings.push(binding);
        continue;
      }
      const targetEl = findTargetElement(dir, meta.captureScrollY);
      if (targetEl && (allowedEls.has(targetEl) || isAlreadyBound(targetEl))) continue;
      if (!targetEl && lastDomItems.length > 0 && dir.category !== "scam_video") continue;
      if (bindElementShield(targetEl, dir, meta)) {
        if (!targetEl) maxTTL = Math.max(maxTTL, dir.ttl_ms || 10000);
        else recordConfirmedScamAd(targetEl, dir);
      }
    }
    sweepMatchingAds();
    if (maxTTL > 0) clearTimer = setTimeout(clearTransientBindings, maxTTL);
    if (hasMoreUncensoredAds) {
      clearTimeout(followUpTimer);
      followUpTimer = setTimeout(() => triggerSnapshot(true), 350);
    }
  }

  function hideVerifyPill() { statusPillEl?.remove(); statusPillEl = null; }
  function showVerifyPill(text, onProceed) {
    hideVerifyPill();
    statusPillEl = makePillEl("AntiScam Guard", text, "Proceed", () => { hideVerifyPill(); onProceed?.(); });
    getLayer().appendChild(statusPillEl);
  }

  const isRecentlySafe = () => lastSafeUrl === location.href && Date.now() - lastSafeAt < SAFE_CACHE_TTL_MS;

  function isTrustedHost(host) {
    const h = (host || "").toLowerCase();
    return Boolean(h) && TRUSTED_HOST_SUFFIXES.some((s) => h === s || h.endsWith("." + s));
  }

  function isSuspiciousPageHost() {
    const h = location.hostname.toLowerCase();
    if (!h || isTrustedHost(h)) return false;
    if (h.includes("xn--")) return true;
    if (/^\d{1,3}(?:\.\d{1,3}){3}$/.test(h) && !/^(127\.|10\.|192\.168\.)/.test(h)) return true;
    if (BRAND_HOST_RE.test(h)) return true;
    return (h.match(/-/g) || []).length >= 2 && PHISH_HOST_RE.test(h);
  }

  function isFormActionExternal(form) {
    const raw = form?.getAttribute?.("action");
    if (!raw || raw.startsWith("#") || raw.startsWith("javascript:")) return false;
    try {
      const target = new URL(raw, location.href).hostname.toLowerCase();
      const cur = location.hostname.toLowerCase();
      return Boolean(target) && target !== cur && !target.endsWith("." + cur) && !cur.endsWith("." + target);
    } catch (err) {
      console.debug("form action parse skipped:", err);
      return false;
    }
  }

  function isFormSensitive(form) {
    if (!form) return false;
    let hasSensitive = Boolean(form.querySelector('input[type="password"]'));
    if (!hasSensitive) {
      for (const inp of form.querySelectorAll("input")) {
        if (RE_SENSITIVE_INPUT.test(`${inp.name} ${inp.id} ${inp.placeholder} ${inp.autocomplete}`)) {
          hasSensitive = true;
          break;
        }
      }
    }
    if (!hasSensitive) return false;
    // Never interrupt legitimate same-origin HTTPS logins on trusted/safe pages.
    const host = location.hostname.toLowerCase();
    const insecureHttp = location.protocol === "http:" && host !== "localhost" && host !== "127.0.0.1";
    if (lastVerdict !== "safe" || insecureHttp || isFormActionExternal(form) || isSuspiciousPageHost()) {
      return true;
    }
    return !isTrustedHost(host) && RE_RISKY_ACTION.test((form.textContent || "").slice(0, 500));
  }

  function isRiskyClickTarget(target) {
    const interactive = target.closest?.("a[href], button, [role='button'], input[type='submit']");
    if (!interactive || allowedEls.has(interactive)) return null;
    if (isTrustedHost(location.hostname) && lastVerdict === "safe") return null;
    const card = promoteToCard(interactive);
    return RE_RISKY_ACTION.test((card?.textContent || interactive.textContent || "").slice(0, 400)) ? interactive : null;
  }

  function holdAndVerify(el, resumeFn) {
    if (verifying) return;
    verifying = true;
    const allowAndResume = () => { verifying = false; allowedEls.add(el); resumeFn(); };
    showVerifyPill("Checking link/action safety...", allowAndResume);
    chrome.runtime.sendMessage(collectPayload("VERIFY_ACTION"), (res) => {
      verifying = false;
      if (chrome.runtime.lastError || !res?.ok || !res.payload) {
        showVerifyPill("Could not verify in time. Proceed only if you trust this site.", allowAndResume);
        return;
      }
      hideVerifyPill();
      if (res.payload.verdict === "safe") { lastSafeUrl = location.href; lastSafeAt = Date.now(); allowAndResume(); return; }
      renderDirectives(res.payload, res.meta || { captureUrl: location.href, captureScrollY: window.scrollY });
    });
  }

  window.addEventListener("click", (e) => {
    if (!active || !e.isTrusted) return;
    const blocked = hasBlockedAncestor(e.target);
    if (blocked) {
      e.preventDefault(); e.stopImmediatePropagation();
      const ov = activeBindings.find((x) => x.el === blocked)?.overlayEl;
      if (ov) { ov.classList.add("pulse"); setTimeout(() => ov.classList.remove("pulse"), 500); }
      return;
    }
    if (isRecentlySafe()) return;
    const risky = isRiskyClickTarget(e.target);
    if (!risky) return;
    e.preventDefault(); e.stopImmediatePropagation();
    holdAndVerify(risky, () => risky.click());
  }, true);

  window.addEventListener("submit", (e) => {
    if (!active || !e.isTrusted) return;
    const form = e.target;
    if (!(form instanceof HTMLFormElement) || allowedEls.has(form)) return;
    if (hasBlockedAncestor(form)) { e.preventDefault(); e.stopImmediatePropagation(); return; }
    if (isRecentlySafe() || !isFormSensitive(form)) return;
    e.preventDefault(); e.stopImmediatePropagation();
    holdAndVerify(form, () => (typeof HTMLFormElement.prototype.requestSubmit === "function"
      ? HTMLFormElement.prototype.requestSubmit : HTMLFormElement.prototype.submit).call(form));
  }, true);

  chrome.runtime.onMessage.addListener((msg) => { if (msg?.type === "RENDER_DIRECTIVES") renderDirectives(msg.payload, msg.meta || {}); });
})();
