// Installed only on the active tab after the user enables the guard.
(() => {
<<<<<<< HEAD
  if(globalThis.scamLensGuardInstalled)return;
  globalThis.scamLensGuardInstalled=true;
  let on=false,permit=null,generation=0;
  chrome.runtime.onMessage.addListener((msg,_sender,reply)=>{
    if(msg.type==="guard-toggle"){on=!on;permit=null;generation++;}
    if(msg.type==="guard-status"||msg.type==="guard-toggle")reply({on});
  });
  const riskyAction = /chuyển tiền|chuyển khoản|thanh toán|đặt cọc|transfer|pay now|gửi mã|đọc mã OTP|quét mã QR nhận|urgent deposit/i;
  const sensitiveField = /(?:otp|pin|cvv|card.?num|mật khẩu|mã xác nhận|số thẻ)/i;
  function destination(action, form){
=======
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
    "iframe, ins, [data-ad], [data-ad-slot], img[src*='.gif'], img[src*='gif'], img[data-src*='.gif'], img[srcset*='.gif'], img[onclick], a[rel*='sponsored'] img, video[autoplay][loop], [class*='banner'], [id*='banner'], [class*='ads'], [id*='ads'], [class*='ad-'], [id*='ad-'], [class*='catfish'], [id*='catfish'], [class*='float-ad'], [class*='sticky-ad']";
  const LINKED_VISUAL_SELECTOR = "a[href] img, a[href] picture, a[href] video";
  const CHILD_AD_SELECTOR = "iframe, ins, a[href] img, a[href] picture, a[href] video, img[src*='.gif'], video[autoplay][loop]";
  const AD_REDIRECT_RE = /(\/(go|out|click|redirect|ads?|banner|promo|track|aff)\b|\?.*(utm_|aff|ref=|banner|click))/i;
  const SHARED_HOSTS = new Set(
    "facebook.com www.facebook.com m.facebook.com fb.com youtube.com www.youtube.com youtu.be x.com twitter.com instagram.com www.instagram.com tiktok.com www.tiktok.com t.me telegram.me zalo.me reddit.com www.reddit.com github.com google.com www.google.com bit.ly tinyurl.com linktr.ee".split(" ")
  );
  const GENERIC_SEGS = new Set(
    "watch shorts reel reels stories story post posts chapter chap truyen manga comic read share sharer sharer.php groups pages profile.php photo photo.php story.php search home login signup feed r p".split(" ")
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
      const isExternal = host !== curHost && !host.endsWith("." + curHost) && !curHost.endsWith("." + host);
      let key = isExternal ? host : "";
      if (isExternal && SHARED_HOSTS.has(host)) {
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

  function hasFixedAncestor(el) {
    for (let cur = el, d = 0; cur && cur !== document.body && d < 5; cur = cur.parentElement, d++) {
      const pos = getComputedStyle(cur).position;
      if (pos === "fixed" || pos === "sticky") return true;
    }
    return false;
  }

  function extractBgUrl(el) {
    const bg = getComputedStyle(el).backgroundImage || "";
    const m = /url\(["']?([^"')]+)["']?\)/i.exec(bg);
    return m ? m[1] : "";
  }

  function extractVisualRegions() {
    const body = document.body;
    if (!body) return [];
    const vw = window.innerWidth || 1, vh = window.innerHeight || 1, vpArea = vw * vh, t0 = performance.now();
    const curHost = location.hostname.toLowerCase(), pool = [], seenRaw = new Set();
    for (const sel of [PRIORITY_VISUAL_SELECTOR, LINKED_VISUAL_SELECTOR]) {
      for (const n of body.querySelectorAll(sel)) {
        if (pool.length >= 280) break;
        if (!seenRaw.has(n)) { seenRaw.add(n); pool.push(n); }
      }
    }

    const cands = [], seenEls = new Set();
    for (let i = 0; i < pool.length; i++) {
      if ((i & 15) === 15 && performance.now() - t0 > 5.0) break;
      const el = pool[i];
      if (!el || el.id === HOST_ID || el.closest?.(`#${HOST_ID}`) || !isElVisible(el)) continue;
      const r = el.getBoundingClientRect();
      const validSize = (r.width >= 88 && r.height >= 40) || (r.width >= 200 && r.height >= 30) || (r.width >= 68 && r.height >= 160);
      const isFullWidthBanner = r.width <= vw * 1.02 && r.height <= vh * 0.30;
      if (!validSize || (!isFullWidthBanner && r.width > vw * 0.96) || r.height > vh * 0.78 || r.width * r.height > vpArea * 0.50) continue;
      const visW = Math.min(vw, r.right) - Math.max(0, r.left), visH = Math.min(vh, r.bottom) - Math.max(0, r.top);
      if (visW < 64 || visH < 28 || (visW * visH) / (r.width * r.height) < 0.45) continue;

      const tag = el.tagName, clsId = `${el.id || ""} ${typeof el.className === "string" ? el.className : ""}`;
      const isAdMarked = tag === "INS" || el.hasAttribute("data-ad") || el.hasAttribute("data-ad-slot") || AD_HINT_RE.test(clsId);
      const bgUrl = !["IFRAME", "IMG", "VIDEO", "PICTURE"].includes(tag) ? extractBgUrl(el) : "";
      if ((isAdMarked || bgUrl) && !["IFRAME", "IMG", "VIDEO", "INS", "PICTURE"].includes(tag)) {
        let visKids = 0;
        for (const ch of el.querySelectorAll(CHILD_AD_SELECTOR)) {
          if (isElVisible(ch)) {
            const cr = ch.getBoundingClientRect();
            if (cr.width >= 72 && cr.height >= 28 && ++visKids >= 2) break;
          }
        }
        if (visKids >= 2) continue;
      }

      const { linkEl, isExternal, host: linkHost } = getLinkInfo(el, curHost);
      const rawSrc = String(el.currentSrc || el.src || el.getAttribute("data-src") || el.getAttribute("srcset") || bgUrl || "");
      const srcLow = rawSrc.toLowerCase();
      const isGif = srcLow.includes(".gif") || srcLow.startsWith("data:image/gif") || srcLow.includes("/gif/") || srcLow.includes("format=gif");
      const isLoopVid = tag === "VIDEO" && el.autoplay && el.loop && (el.muted || el.hasAttribute("muted"));
      const isFixed = hasFixedAncestor(el);
      const aspect = r.width / Math.max(1, r.height);
      const isBanShape = aspect >= 2.3 || aspect <= 0.45;
      const isStripBanner = aspect >= 2.3 && r.height <= vh * 0.28;
      const isCornerFloat = isFixed && r.width <= 340 && r.height <= 280;
      const linkHref = linkEl?.href || "";
      const isAdRedirect = Boolean(linkEl && (/sponsored/i.test(linkEl.rel || "") || AD_REDIRECT_RE.test(linkHref)));
      const hasClick = Boolean(el.onclick || el.hasAttribute("onclick"));
      const isBanUrl = srcLow.includes("banner") || srcLow.includes("/ads/") || srcLow.includes("catfish") || srcLow.includes("nhacai");
      let targetEl = el, kind = "ad_slot", score = 0;

      if (tag === "IFRAME") {
        // Skip trusted same-origin or standard media embed iframes; keep ad/external iframes.
        const ifSrc = String(el.src || "").toLowerCase();
        if (ifSrc && /(youtube\.com\/embed|youtu\.be|vimeo\.com|maps\.google|recaptcha)/.test(ifSrc) && !isAdMarked) continue;
        kind = "iframe"; score = 95 + (isFixed ? 12 : 0);
      } else if (isGif || isLoopVid) {
        // Skip same-origin story/feed video loops unless explicitly ad-marked or banner-shaped.
        if (isLoopVid && !isExternal && !isAdMarked && !isStripBanner) continue;
        kind = "gif_ad";
        score = 104 + (isFixed ? 14 : 0) + (isExternal ? 12 : 0) + (isBanShape ? 10 : 0);
        targetEl = maybeWrapLink(el, linkEl);
      } else if (isFixed && (isStripBanner || isCornerFloat) && (isExternal || isAdMarked || isAdRedirect || isBanUrl)) {
        kind = "fixed_ad";
        score = 102 + (isExternal ? 10 : 0) + (isBanShape ? 10 : 0);
        targetEl = maybeWrapLink(el, linkEl);
      } else if (isAdMarked) {
        kind = "ad_slot"; score = 90 + (isFixed ? 10 : 0);
        targetEl = maybeWrapLink(el, linkEl);
      } else if (tag === "IMG" || tag === "PICTURE" || tag === "VIDEO") {
        // Never capture normal same-origin content (stories, manga chapters, feed photos) as ads!
        if (!isExternal && !isBanUrl && !isAdRedirect && !hasClick) continue;
        kind = isBanUrl || isAdRedirect || hasClick || (isExternal && isBanShape) ? "ad_slot" : "linked_media";
        score = 54 + (isExternal ? 24 : 0) + (isBanUrl ? 22 : 0) + (isAdRedirect ? 18 : 0) + (hasClick ? 14 : 0) + (linkEl?.target === "_blank" ? 10 : 0) + (isBanShape ? 14 : 0);
        targetEl = maybeWrapLink(el, linkEl);
      } else continue;

      if (isSkipped(el, targetEl) || seenEls.has(targetEl)) continue;
      seenEls.add(targetEl);
      const tr = targetEl.getBoundingClientRect();
      const bbox = [clamp01(tr.left / vw), clamp01(tr.top / vh), clamp01(tr.right / vw), clamp01(tr.bottom / vh)];
      if (bbox[2] - bbox[0] < 0.03 || bbox[3] - bbox[1] < 0.025) continue;

      const imgSrc = rawSrc.startsWith("data:") ? "" : rawSrc.split(/\s+/)[0] || getMediaSrc(targetEl);
      const hint = [
        el.getAttribute("alt"), el.getAttribute("title"), el.getAttribute("aria-label"), linkEl?.getAttribute("title"),
        isGif || isFixed || isAdMarked || isExternal ? extractFileHint(imgSrc) : "", isExternal ? linkHost : "",
      ].filter((s) => s && s.trim().length >= 3).join(" ").replace(/\s+/g, " ").trim().slice(0, 140);
      cands.push({ bbox, kind, hint, el: targetEl, score, imgSrc, linkHost: isExternal ? linkHost : "" });
    }

    cands.sort((a, b) => b.score - a.score);
    const picked = [];
    for (const c of cands) {
      if (picked.length >= 8) break;
      if (picked.some((p) => p.el === c.el || p.el.contains(c.el) || c.el.contains(p.el) || boxIoU(p.bbox, c.bbox) >= 0.55)) continue;
      const id = `vr_${++visualSeq}`;
      picked.push({ ...c, id });
      visualRegionMap.set(id, { el: c.el, imgSrc: c.imgSrc, linkHost: c.linkHost });
    }
    hasMoreUncensoredAds = cands.length > picked.length;
    while (visualRegionMap.size > 80) visualRegionMap.delete(visualRegionMap.keys().next().value);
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
  if (document.body) {
    observer.observe(document.body, { childList: true, subtree: true });
    if (typeof ResizeObserver === "function") new ResizeObserver(scheduleReposition).observe(document.body);
  }

  const onAction = () => triggerSnapshot(false);
  const onScroll = () => {
    repositionFixedAndInner(false);
    if (Math.abs(window.scrollY - lastPillScrollY) > 450) {
      for (const b of activeBindings.slice()) if (!b.el && !b.anchorEl && b.overlayEl?.classList.contains("pill")) releaseBinding(b);
    }
    if (!active) return;
    triggerSnapshot(false);
    clearTimeout(scrollTimer);
    scrollTimer = setTimeout(() => triggerSnapshot(true), SCROLL_SETTLE_MS);
  };
  const onCaptureScroll = (e) => {
    const isDocScroll = e.target === document || e.target === document.documentElement || e.target === document.body;
    repositionFixedAndInner(!isDocScroll);
  };
  const onRouteChange = () => { if (checkRouteChange()) setTimeout(() => triggerSnapshot(true), 350); };

  window.addEventListener("mousedown", onAction, { passive: true });
  window.addEventListener("keydown", onAction, { passive: true });
  window.addEventListener("scroll", onScroll, { passive: true });
  document.addEventListener("scroll", onCaptureScroll, { passive: true, capture: true });
  window.addEventListener("wheel", onScroll, { passive: true });
  window.addEventListener("resize", scheduleReposition, { passive: true });
  window.addEventListener("popstate", onRouteChange, { passive: true });
  window.addEventListener("hashchange", onRouteChange, { passive: true });

  function getLayer() {
    if (shadowRoot) return shadowRoot;
    const host = document.createElement("div");
    host.id = HOST_ID;
    host.style.cssText = "position:absolute;top:0;left:0;width:0;height:0;overflow:visible;z-index:2147483647;pointer-events:none;font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;";
    shadowRoot = host.attachShadow({ mode: "closed" });
    const style = document.createElement("style");
    style.textContent = `
      *,*::before,*::after{box-sizing:border-box;margin:0;padding:0}
      .veil{position:fixed;overflow:hidden;pointer-events:auto;display:flex;align-items:center;justify-content:center;border-radius:10px;color:#4a1d32;transition:box-shadow .15s}
      .veil.doc-pos{position:absolute}
      .veil.blur-card{background:rgba(255,241,246,.88);backdrop-filter:blur(14px);-webkit-backdrop-filter:blur(14px);border:1.5px solid rgba(236,72,153,.62);box-shadow:inset 0 0 0 1px rgba(255,255,255,.55),0 4px 16px rgba(157,23,77,.12)}
      .veil.overlay{background:rgba(255,245,248,.94);backdrop-filter:blur(14px);-webkit-backdrop-filter:blur(14px);border:1.5px solid rgba(225,29,72,.72);box-shadow:0 6px 20px rgba(190,18,60,.16)}
      .veil.shield{background:rgba(255,241,246,.84);backdrop-filter:blur(12px);-webkit-backdrop-filter:blur(12px);border:1.5px dashed rgba(225,29,72,.76)}
      .veil.qr-shield{background:rgba(255,241,246,.99);backdrop-filter:blur(24px);-webkit-backdrop-filter:blur(24px);border:2px solid rgba(225,29,72,.92);box-shadow:0 6px 20px rgba(190,18,60,.22)}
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

  function getScrollMode(el) {
    if (!el) return { mode: "doc", scrollEl: null };
    for (let cur = el; cur && cur !== document.body && cur !== document.documentElement; cur = cur.parentElement) {
      const cs = getComputedStyle(cur);
      if (cs.position === "fixed" || cs.position === "sticky") return { mode: "fixed", scrollEl: null };
      if (cur !== el) {
        const oy = cs.overflowY, ox = cs.overflowX;
        const canY = (oy === "auto" || oy === "scroll") && cur.scrollHeight > cur.clientHeight + 4;
        const canX = (ox === "auto" || ox === "scroll") && cur.scrollWidth > cur.clientWidth + 4;
        if (canY || canX) return { mode: "inner", scrollEl: cur };
      }
    }
    return { mode: "doc", scrollEl: null };
  }

  function restoreEl(b, allow) {
    clearTimeout(b.jiggleTimer);
    if (b.anchorEl?.isConnected && b.anchorSavedFilter !== undefined) {
      b.anchorEl.style.filter = b.anchorSavedFilter;
    }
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
      if (b.el?.isConnected || b.anchorEl?.isConnected) return true;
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

  function triggerAntiJiggleBlur(b) {
    if (!b.anchorEl?.isConnected || b.mode !== "inner") return;
    if (b.anchorSavedFilter === undefined) b.anchorSavedFilter = b.anchorEl.style.filter;
    b.anchorEl.style.filter = "blur(22px)";
    clearTimeout(b.jiggleTimer);
    b.jiggleTimer = setTimeout(() => {
      if (b.anchorEl?.isConnected && b.anchorSavedFilter !== undefined) {
        b.anchorEl.style.filter = b.anchorSavedFilter;
      }
    }, 180);
  }

  function positionOverlay(b) {
    if (!b.overlayEl || b.overlayEl.classList.contains("pill")) return;
    const vw = window.innerWidth || 1, vh = window.innerHeight || 1;
    let l, t, r, bt;
    if (b.anchorEl?.isConnected && b.relBox) {
      const ar = b.anchorEl.getBoundingClientRect();
      l = ar.left + b.relBox[0] * ar.width;
      t = ar.top + b.relBox[1] * ar.height;
      r = ar.left + b.relBox[2] * ar.width;
      bt = ar.top + b.relBox[3] * ar.height;
    } else if (b.el?.isConnected) {
      ({ left: l, top: t, right: r, bottom: bt } = b.el.getBoundingClientRect());
    } else if (b.docFallbackRect) {
      const [dl, dt, dr, db] = b.docFallbackRect;
      l = dl - window.scrollX; t = dt - window.scrollY; r = dr - window.scrollX; bt = db - window.scrollY;
    } else return;

    if (b.mode === "doc") {
      // Document-coordinate position:absolute scrolls on Chrome's GPU compositor with 0-frame lag!
      const w = r - l, h = bt - t;
      if (w < 16 || h < 12) { b.overlayEl.style.display = "none"; return; }
      const fw = Math.max(84, w), fh = Math.max(28, h);
      const docL = l + window.scrollX, docT = t + window.scrollY;
      b.overlayEl.classList.add("doc-pos");
      Object.assign(b.overlayEl.style, {
        display: "flex", left: `${Math.round(docL)}px`, top: `${Math.round(docT)}px`,
        width: `${Math.round(fw)}px`, height: `${Math.round(fh)}px`,
      });
      b.overlayEl.dataset.size = fw < 145 ? "tiny" : fh < 90 || fw < 230 ? "micro" : fh < 164 || fw < 310 ? "compact" : "full";
      return;
    }

    b.overlayEl.classList.remove("doc-pos");
    let minL = 0, minT = 0, maxR = vw, maxB = vh;
    if (b.scrollEl?.isConnected) {
      const sr = b.scrollEl.getBoundingClientRect();
      minL = Math.max(0, sr.left); minT = Math.max(0, sr.top);
      maxR = Math.min(vw, sr.right); maxB = Math.min(vh, sr.bottom);
    }
    const vl = Math.max(minL, l), vt = Math.max(minT, t);
    const w = Math.min(maxR, r) - vl, h = Math.min(maxB, bt) - vt;
    if (w < 12 || h < 10) { b.overlayEl.style.display = "none"; return; }
    const fw = Math.min(maxR - minL, Math.max(84, w)), fh = Math.min(maxB - minT, Math.max(28, h));
    const fl = Math.max(minL, Math.min(vl, maxR - fw)), ft = Math.max(minT, Math.min(vt, maxB - fh));
    Object.assign(b.overlayEl.style, {
      display: "flex", left: `${Math.round(fl)}px`, top: `${Math.round(ft)}px`,
      width: `${Math.round(fw)}px`, height: `${Math.round(fh)}px`,
    });
    b.overlayEl.dataset.size = fw < 145 ? "tiny" : fh < 90 || fw < 230 ? "micro" : fh < 164 || fw < 310 ? "compact" : "full";
  }

  function repositionFixedAndInner(isInnerScroll) {
    if (!activeBindings.length) return;
    for (const b of activeBindings) {
      if (b.mode === "inner") {
        if (isInnerScroll) triggerAntiJiggleBlur(b);
        positionOverlay(b);
      } else if (b.mode === "fixed") {
        positionOverlay(b);
      }
    }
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

  function findQrTarget(dir, captureScrollY) {
    const vw = window.innerWidth || 1, vh = window.innerHeight || 1;
    const dY = ((captureScrollY || window.scrollY) - window.scrollY) / vh;
    const bbox = Array.isArray(dir.bbox) ? dir.bbox : [0.05, 0.05, 0.95, 0.95];
    const adjBox = [bbox[0], bbox[1] + dY, bbox[2], bbox[3] + dY];
    const boxArea = Math.max(1e-6, (adjBox[2] - adjBox[0]) * (adjBox[3] - adjBox[1]));

    let tightEl = null, tightScore = 0.50;
    let containerEl = null, containerArea = Infinity, relBox = null;
    for (const el of document.querySelectorAll("img, canvas, svg, video")) {
      if (!isElVisible(el) || el.id === HOST_ID) continue;
      const r = el.getBoundingClientRect();
      if (r.width < 32 || r.height < 32) continue;
      const eb = [r.left / vw, r.top / vh, r.right / vw, r.bottom / vh];
      const eArea = Math.max(1e-6, (eb[2] - eb[0]) * (eb[3] - eb[1]));
      const iou = boxIoU(adjBox, eb);
      // Standalone QR image: tightly matches QR square (won't cover receiver name below).
      if (iou >= tightScore && eArea <= boxArea * 2.1) {
        tightScore = iou;
        tightEl = el;
      }
      // Composite card image (e.g. VietQR with QR on top + receiver name below): anchor sub-box!
      const iw = Math.min(adjBox[2], eb[2]) - Math.max(adjBox[0], eb[0]);
      const ih = Math.min(adjBox[3], eb[3]) - Math.max(adjBox[1], eb[1]);
      if (iw > 0 && ih > 0 && (iw * ih) / boxArea >= 0.65 && eArea < containerArea) {
        containerArea = eArea;
        containerEl = el;
        relBox = [
          clamp01((adjBox[0] - eb[0]) / Math.max(1e-4, eb[2] - eb[0])),
          clamp01((adjBox[1] - eb[1]) / Math.max(1e-4, eb[3] - eb[1])),
          clamp01((adjBox[2] - eb[0]) / Math.max(1e-4, eb[2] - eb[0])),
          clamp01((adjBox[3] - eb[1]) / Math.max(1e-4, eb[3] - eb[1])),
        ];
      }
    }
    if (tightEl) return { el: tightEl, anchorEl: null, relBox: null };
    return { el: null, anchorEl: containerEl, relBox };
  }

  function hasOverlappingQrBinding(adjBox, anchorEl) {
    return activeBindings.some((b) => {
      if (!b.isQR) return false;
      if (anchorEl && b.anchorEl === anchorEl && b.relBox) return true;
      return b.fallbackBox && boxIoU(b.fallbackBox, adjBox) >= 0.40;
    });
  }

  function bindElementShield(targetEl, dir, meta = {}, qrAnchor = null) {
    const isQR = Boolean(dir.region_id && dir.region_id.startsWith("qr_"));
    const dY = ((meta.captureScrollY || window.scrollY) - window.scrollY) / (window.innerHeight || 1);
    const rb = Array.isArray(dir.bbox) ? dir.bbox : [0.05, 0.05, 0.95, 0.95];
    const adjBox = [rb[0], rb[1] + dY, rb[2], rb[3] + dY];
    const vw = window.innerWidth || 1, vh = window.innerHeight || 1;
    const qrSrc = isQR && qrAnchor?.anchorEl ? getMediaSrc(qrAnchor.anchorEl) : "";
    const qrKey = isQR
      ? (qrSrc ? `qr:${qrSrc}` : `qr:${Math.round(adjBox[0] * 20)}:${Math.round((adjBox[1] * vh + window.scrollY) / 40)}`)
      : "";
    const dismissKey = qrKey || (targetEl && getMediaSrc(targetEl)) || (dir.ocr_text_anchor ? `anc:${norm(dir.ocr_text_anchor)}` : "");
    if (dismissKey && dismissedKeys.has(dismissKey)) return false;
    if (isQR && hasOverlappingQrBinding(adjBox, qrAnchor?.anchorEl)) return false;
    if (targetEl && (allowedEls.has(targetEl) || isAlreadyBound(targetEl))) return false;
    const cls = isQR ? "qr-shield" : dir.action === "overlay_warning" ? "overlay" : dir.action === "block_interaction" ? "shield" : "blur-card";
    const expl = dir.human_explanation || "Potentially malicious content blocked.";
    const label = isQR ? "Scam QR Blocked" : fmtCat(dir.category);
    const btn = mk("button", "btn", "Reveal");
    const veil = mk("div", `veil ${cls}`, null,
      mk("div", "inner", null,
        mk("div", "top-bar", null, mk("div", "head", null, mk("span", "dot"), mk("div", "title", `${label} · ${Math.round((dir.confidence || 0) * 100)}%`)), btn),
        mk("div", "desc", expl)
      )
    );
    veil.title = expl;
    if (targetEl) {
      const rad = parseFloat(getComputedStyle(targetEl).borderRadius || "0");
      if (Number.isFinite(rad) && rad > 0) veil.style.borderRadius = `${Math.max(6, Math.min(14, Math.round(rad)))}px`;
    }

    const { mode, scrollEl } = getScrollMode(targetEl || qrAnchor?.anchorEl || null);
    const docFallbackRect = [
      adjBox[0] * vw + window.scrollX,
      adjBox[1] * vh + window.scrollY,
      adjBox[2] * vw + window.scrollX,
      adjBox[3] * vh + window.scrollY,
    ];
    const binding = {
      el: targetEl,
      anchorEl: qrAnchor?.anchorEl || null,
      relBox: qrAnchor?.relBox || null,
      mode,
      scrollEl,
      isQR,
      savedFilter: null, savedSelect: null, savedPtr: null, overlayEl: veil, dismissKey,
      fallbackBox: adjBox,
      docFallbackRect,
      anchorSavedFilter: undefined,
      jiggleTimer: null,
    };
    if (targetEl) {
      targetEl.dataset.antiscamBlocked = dir.directive_id || "1";
      binding.savedFilter = targetEl.style.filter; binding.savedSelect = targetEl.style.userSelect; binding.savedPtr = targetEl.style.pointerEvents;
      targetEl.style.filter = isQR ? "blur(24px)" : "blur(18px)"; targetEl.style.userSelect = "none";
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
      if (dir.region_id && dir.region_id.startsWith("qr_")) {
        const qrT = findQrTarget(dir, meta.captureScrollY);
        if (bindElementShield(qrT.el, dir, meta, qrT)) {
          if (!qrT.el && !qrT.anchorEl) maxTTL = Math.max(maxTTL, dir.ttl_ms || 15000);
        }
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
>>>>>>> ea2f7d0 (tune models)
    try {
      if (form) {
        const overridden = action?.hasAttribute("formaction");
        const raw = overridden ? action.getAttribute("formaction") : form.getAttribute("action");
        const url = !raw ? location.href : (overridden ? action.formAction : form.action);
        const target = action?.hasAttribute("formtarget") ? action.formTarget : form.target;
        return JSON.stringify([url, target || document.querySelector("base[target]")?.target || "_self"]);
      }
      return JSON.stringify([action?.href || new URL(action?.getAttribute("href") || "", document.baseURI).href,
        action?.target || document.querySelector("base[target]")?.target || "_self"]);
    } catch { return ""; }
  }
  function intercept(e){
    if(!on||!e.isTrusted)return;
    const submitting = e.type === "submit";
    const target = submitting ? e.target : e.target.closest?.("a,button,[role=button],input[type=submit]");
    if (!target) return;
    if (!submitting && target.form && target.type === "submit") return;
    const action = submitting ? e.submitter : target;
    const label = (action?.innerText || action?.getAttribute("aria-label") || "").trim().slice(0, 240);
    const sensitiveForm = submitting && [...target.querySelectorAll("input")].some(input =>
      input.type === "password" || /one-time-code|cc-number|cc-csc/.test(input.autocomplete) ||
      sensitiveField.test(input.name));
    if (!sensitiveForm && !riskyAction.test(label)) return;
    const origin = destination(action, submitting ? target : null);
    if(permit?.target===target && permit.action===action && permit.origin===origin && permit.type===e.type && Date.now()<permit.until){permit=null;return;}
    e.preventDefault();e.stopImmediatePropagation();
    const epoch=++generation;
    const text=(label || "Gửi biểu mẫu có trường bảo mật").replace(/https?:\/\/\S+|\S+@\S+|\d(?:[ .-]?\d){3,}/gi,"[ẩn]");
    if(!window.confirm("Tạm dừng thao tác. Gửi riêng nhãn sau để kiểm tra?\n"+text))return;
    const timer=setTimeout(()=>finish("Hết thời gian xác minh."),4000);
    function finish(result){
      if(epoch!==generation || !on)return;
      generation++; clearTimeout(timer);
      if(window.confirm(result+"\nCho phép bạn tự thực hiện lại thao tác này một lần trong 10 giây?")){
        permit={target,action,origin,type:e.type,until:Date.now()+10000};
      }
    }
    chrome.runtime.sendMessage({type:"guard-assess",text}).then(finish,()=>finish("Chưa thể xác minh."));
  }
  for(const type of ["click","submit"])window.addEventListener(type,intercept,true);
})();
