/* CHA-BAGAN OPS AI design kit: shared header, theme switch, picks tray, copy and download.
   Needs window.KIT from shared/kit-data.js. No dependencies, no build step. */
(function () {
  "use strict";
  var KIT = window.KIT;
  var KEY = "cbo-design-kit-v1";
  var SINGLE = KIT.meta.single_pick; // F P W A
  var ORDER = ["F", "P", "W", "A", "I", "C", "S", "M"];
  var NAMES = { F: "Fonts", P: "Palette", W: "Watermark", A: "Illustration", I: "Icons", C: "Cards", S: "Screens", M: "Motion" };
  var PAGES = [
    ["index.html", "Overview"], ["01-fonts.html", "Fonts"], ["02-palettes.html", "Palettes"], ["03-watermarks.html", "Watermarks"],
    ["04-cards.html", "Cards"], ["05-icons.html", "Icons"], ["06-illustrations.html", "Illustrations"], ["07-screens.html", "Screens"], ["08-motion.html", "Motion"]
  ];

  /* ---------------------------------------------------------- storage (never throws) */
  var memory = null;
  function blank() { return { picks: { F: null, P: null, W: null, A: null, I: [], C: [], S: [], M: [] }, form: {}, theme: "dark" }; }
  function load() {
    var s = null;
    try { s = JSON.parse(window.localStorage.getItem(KEY) || "null"); } catch (e) { s = null; }
    if (!s && memory) s = memory;
    var b = blank();
    if (!s || typeof s !== "object") return b;
    var p = s.picks || {};
    ORDER.forEach(function (k) {
      if (SINGLE.indexOf(k) >= 0) b.picks[k] = typeof p[k] === "string" ? p[k] : null;
      else b.picks[k] = Array.isArray(p[k]) ? p[k].filter(function (x) { return typeof x === "string"; }) : [];
    });
    b.form = s.form && typeof s.form === "object" ? s.form : {};
    b.theme = s.theme === "light" ? "light" : "dark";
    return b;
  }
  function save() {
    memory = state;
    try { window.localStorage.setItem(KEY, JSON.stringify(state)); } catch (e) { /* file:// or private mode: page still works alone */ }
  }
  var state = load();

  /* ---------------------------------------------------------- helpers */
  function esc(s) { return String(s).replace(/[&<>"']/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]; }); }
  function catOf(id) { var m = /^([A-Z])\d+$/.exec(id); return m ? m[1] : null; }
  function num(id) { return parseInt(id.slice(1), 10); }
  function byId(list, id) { for (var i = 0; i < list.length; i++) if (list[i].id === id) return list[i]; return null; }
  function svg(inner, cls) { return '<svg class="' + (cls || "") + '" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + inner + "</svg>"; }
  function icon(id, cls) { var i = byId(KIT.icons, id); return i ? svg(i.paths, cls) : ""; }

  var G = { // small glyphs so state, severity, source and evidence never rely on colour alone
    "DETECTED": '<circle cx="12" cy="12" r="5" fill="currentColor"/>',
    "ATTRIBUTING": '<circle cx="12" cy="12" r="3" fill="currentColor"/><path d="M12 4a8 8 0 0 1 8 8"/>',
    "ATTRIBUTED": '<path d="M12 21s-6-5.5-6-11a6 6 0 0 1 12 0c0 5.5-6 11-6 11z"/><circle cx="12" cy="10" r="2"/>',
    "NEEDS_REVIEW": '<path d="M12 3l9 9-9 9-9-9z"/><path d="M10 10a2 2 0 1 1 3 1.7c-.7.4-1 .9-1 1.6M12 16.5v.2"/>',
    "PLANNING": '<path d="M8 6h12M8 12h12M8 18h12M4 6h.01M4 12h.01M4 18h.01"/>',
    "AWAITING_APPROVAL": '<path d="M7 3h10M7 21h10M8 3v3.5l4 5.5-4 5.5V21M16 3v3.5L12 12l4 5.5V21"/>',
    "EXECUTING": '<path d="M7 4l13 8-13 8z"/>',
    "VERIFYING": '<circle cx="10.5" cy="10.5" r="6.5"/><path d="M15.3 15.3L21 21"/>',
    "RESOLVED": '<path d="M4 12.5l5 5L20 6.5"/>',
    "ESCALATED": '<path d="M12 20V5M6 11l6-6 6 6"/>'
  };
  var STATE_VAR = { DETECTED: "st-detected", ATTRIBUTING: "st-attributing", ATTRIBUTED: "st-attributed", NEEDS_REVIEW: "st-needs-review", PLANNING: "st-planning", AWAITING_APPROVAL: "st-awaiting-approval", EXECUTING: "st-executing", VERIFYING: "st-verifying", RESOLVED: "st-resolved", ESCALATED: "st-escalated" };
  var STATE_MEANING = {
    DETECTED: "An anomaly was observed and an incident opened.", ATTRIBUTING: "The platform is looking for the object, field and change.",
    ATTRIBUTED: "A cause is claimed with evidence and a ruled-out alternative.", NEEDS_REVIEW: "Evidence is not enough; a human must choose or supply input.",
    PLANNING: "A recovery-ladder plan is being assembled.", AWAITING_APPROVAL: "An action needs a named human to approve it.",
    EXECUTING: "An approved action is being applied.", VERIFYING: "Waiting for the indicator to recover.",
    RESOLVED: "Recovered, verified, and closed by a human.", ESCALATED: "Automatic handling stopped; a human owns the outcome."
  };
  function stateChip(s) {
    var v = STATE_VAR[s] || "st-detected";
    return '<span class="chip" title="' + esc(STATE_MEANING[s] || "") + '" style="--c:var(--' + v + ');--cbg:var(--' + v + '-bg)">' + svg(G[s] || "") + esc(s) + "</span>";
  }
  var SEV = {
    "SEV-1": ["sev-1", '<path d="M12 4l9 16H3z" fill="currentColor"/>', "User-visible failures burning the 30-day budget above the page threshold."],
    "SEV-2": ["sev-2", '<path d="M12 4l9 16H3z"/><path d="M12 4L3 20h9z" fill="currentColor"/>', "Degradation confined to a subset: canary, one pod, one route, one internal dependency."],
    "SEV-3": ["sev-3", '<path d="M12 4l9 16H3z"/>', "Configuration or health anomaly with no measured user-visible impact."],
    "UNATTRIBUTED": ["sev-un", '<path d="M12 4l9 16H3z" stroke-dasharray="3 3"/><path d="M10.6 11.5a1.5 1.5 0 1 1 2.1 1.4c-.5.3-.7.6-.7 1.1M12 16.6v.1"/>', "Anomaly detected, but evidence does not support a specific cause."]
  };
  function sev(level) {
    var d = SEV[level] || SEV["SEV-3"];
    return '<span class="sev" title="' + esc(d[2]) + '" style="--c:var(--' + d[0] + ');--cbg:var(--' + d[0] + '-bg)">' + svg(d[1]) + esc(level) + "</span>";
  }
  var SRC = {
    ai: ["AI proposed", "I29", "The model proposed this. Code has not decided anything yet."],
    rule: ["rule decided", null, "A coded rule or guard decided this, with the rule named."],
    human: ["human confirmed", "I15", "A named person confirmed or approved this."],
    refused: ["system refused", "I20", "The platform refused to act and recorded why."]
  };
  var RULE_GLYPH = '<rect x="4" y="7" width="16" height="10" rx="1.5"/><path d="M8 7v4M12 7v3M16 7v4"/>';
  function src(kind, text) {
    var d = SRC[kind] || SRC.rule;
    var g = kind === "rule" ? svg(RULE_GLYPH) : icon(d[1]);
    return '<span class="src src-' + kind + '" title="' + esc(d[2]) + '"' + (kind === "refused" ? ' style="background-image:repeating-linear-gradient(135deg,color-mix(in srgb,var(--src-refused) 18%,transparent) 0 4px,transparent 4px 8px)"' : "") + ">" + g + esc(text || d[0]) + "</span>";
  }
  var EVM = { implemented: "Built and running in our app.", simulated: "Demo action; does not touch a real cluster (§3).", measured: "Computed from stored telemetry, with method stated.", proposed: "Designed, not built yet." };
  function ev(kind) { return '<span class="ev ev-' + kind + '" title="' + esc(EVM[kind] || "") + '">' + esc(kind) + "</span>"; }

  /* ---------------------------------------------------------- theme, palette, font */
  function activePalette() { return byId(KIT.palettes, state.picks.P || KIT.meta.recommended.P); }
  function activeFont() { return byId(KIT.fonts, state.picks.F || KIT.meta.recommended.F); }
  function applyLook() {
    var root = document.documentElement;
    root.setAttribute("data-theme", state.theme);
    var p = activePalette(), t = p[state.theme];
    Object.keys(t).forEach(function (k) { root.style.setProperty("--" + k, t[k]); });
    var f = activeFont();
    root.style.setProperty("--font-ui", f.stack.ui); root.style.setProperty("--font-bn", f.stack.bn); root.style.setProperty("--font-mono", f.stack.mono);
    var link = document.getElementById("kit-font");
    if (!link) { link = document.createElement("link"); link.id = "kit-font"; link.rel = "stylesheet"; document.head.appendChild(link); }
    if (link.getAttribute("href") !== f.href) link.setAttribute("href", f.href);
    var tb = document.querySelector("[data-theme-toggle] span"); if (tb) tb.textContent = state.theme === "dark" ? "Dark" : "Light";
  }

  /* ---------------------------------------------------------- header */
  var SUN = '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>';
  var MOON = '<path d="M20 14.5A8 8 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5z"/>';
  function renderHeader() {
    var host = document.getElementById("kit-header"); if (!host) return;
    var here = (location.pathname.split("/").pop() || "index.html");
    var nav = PAGES.map(function (p) { return '<a href="' + p[0] + '"' + (p[0] === here ? ' aria-current="page"' : "") + ">" + p[1] + "</a>"; }).join("");
    host.className = "topbar";
    host.innerHTML = '<a class="brand" href="index.html">' + KIT.logo.replace("<svg ", '<svg role="img" aria-label="CHA-BAGAN OPS AI mark" ') + '<span>CHA-BAGAN OPS AI<small>Design kit · pick, then build</small></span></a>' +
      '<button class="theme-btn nav-toggle" type="button" aria-expanded="false" aria-controls="kit-nav">' + svg('<path d="M4 7h16M4 12h16M4 17h16"/>') + '<span>Pages</span></button>' +
      '<nav class="nav" id="kit-nav" aria-label="Kit pages">' + nav + "</nav>" +
      '<button class="theme-btn" type="button" data-theme-toggle aria-label="Switch light or dark theme">' + svg(state.theme === "dark" ? MOON : SUN) + "<span></span></button>";
    var tog = host.querySelector(".nav-toggle");
    tog.addEventListener("click", function () { var o = host.getAttribute("data-nav-open") === "true"; host.setAttribute("data-nav-open", String(!o)); tog.setAttribute("aria-expanded", String(!o)); });
    host.querySelector("[data-theme-toggle]").addEventListener("click", function (e) {
      state.theme = state.theme === "dark" ? "light" : "dark"; save(); applyLook();
      e.currentTarget.querySelector("svg").outerHTML = svg(state.theme === "dark" ? MOON : SUN);
      document.dispatchEvent(new CustomEvent("kit:theme"));
    });
  }

  /* ---------------------------------------------------------- picks */
  function isPicked(id) { var c = catOf(id); if (!c) return false; return SINGLE.indexOf(c) >= 0 ? state.picks[c] === id : state.picks[c].indexOf(id) >= 0; }
  function toggle(id) {
    var c = catOf(id); if (!c) return;
    if (SINGLE.indexOf(c) >= 0) state.picks[c] = state.picks[c] === id ? null : id;
    else { var a = state.picks[c], i = a.indexOf(id); if (i >= 0) a.splice(i, 1); else a.push(id); a.sort(function (x, y) { return num(x) - num(y); }); }
    save(); syncButtons(); renderTray();
    if (c === "P" || c === "F") applyLook();
    toast((isPicked(id) ? "Picked " : "Removed ") + id);
    document.dispatchEvent(new CustomEvent("kit:picks"));
  }
  function syncButtons() {
    document.querySelectorAll("[data-pick]").forEach(function (b) {
      var on = isPicked(b.getAttribute("data-pick"));
      b.setAttribute("aria-pressed", String(on));
      b.querySelector(".lbl").textContent = on ? "Picked" : "Pick";
      var o = b.closest(".opt"); if (o) o.classList.toggle("is-picked", on);
    });
  }
  function pickButton(id, name) {
    return '<button class="pick" type="button" data-pick="' + id + '" aria-pressed="false" aria-label="Pick ' + esc(id + (name ? " " + name : "")) + '">' + svg('<path d="M5 12.5l4.5 4.5L19 7.5"/>') + '<span class="lbl">Pick</span></button>';
  }
  function line() {
    var out = [];
    ORDER.forEach(function (k) { var v = state.picks[k]; if (SINGLE.indexOf(k) >= 0) { if (v) out.push(v); } else out = out.concat(v); });
    return out.join(", ");
  }
  function count() { return line() ? line().split(", ").length : 0; }

  /* ---------------------------------------------------------- tray */
  var tray;
  function renderTray() {
    if (!tray) {
      tray = document.createElement("aside"); tray.className = "tray"; tray.setAttribute("aria-label", "Your picks"); tray.setAttribute("data-open", "false");
      document.body.appendChild(tray);
    }
    var open = tray.getAttribute("data-open") === "true";
    var groups = ORDER.map(function (k) {
      var v = state.picks[k]; var txt = SINGLE.indexOf(k) >= 0 ? (v || "none yet") : (v.length ? v.join(", ") : "none yet");
      return "<div><dt>" + NAMES[k] + "</dt><dd>" + esc(txt) + "</dd></div>";
    }).join("");
    tray.innerHTML = '<button class="tray-toggle" type="button" aria-expanded="' + open + '" aria-controls="tray-body">' + icon("I19") + "Your picks" +
      '<span class="count">' + count() + "</span>" + svg('<path d="M6 15l6-6 6 6"/>', "chev") + "</button>" +
      '<div class="tray-body" id="tray-body"><div class="tray-line" aria-live="polite">' + (esc(line()) || "Nothing picked yet. Press Pick on any option.") + "</div>" +
      '<dl class="tray-groups">' + groups + "</dl>" +
      '<div class="tray-actions"><button class="btn brand" type="button" data-act="copy">' + svg('<rect x="8" y="8" width="12" height="12" rx="2"/><path d="M4 16V6a2 2 0 0 1 2-2h10"/>') + "Copy picks</button>" +
      '<button class="btn" type="button" data-act="download">' + svg('<path d="M12 4v11M7 10l5 5 5-5M5 20h14"/>') + "Download picks.json</button>" +
      '<button class="btn danger" type="button" data-act="clear">Clear</button></div>' +
      '<p class="tray-note">Fonts, palette, watermark, illustration: one each. Icons, cards, screens, motion: pick many. Picking a palette or font re-themes the whole kit.</p></div>';
    tray.querySelector(".tray-toggle").addEventListener("click", function () { tray.setAttribute("data-open", String(!(tray.getAttribute("data-open") === "true"))); renderTray(); });
    tray.querySelector('[data-act="copy"]').addEventListener("click", copyPicks);
    tray.querySelector('[data-act="download"]').addEventListener("click", downloadPicks);
    tray.querySelector('[data-act="clear"]').addEventListener("click", function () { var t = state.theme, f = state.form; state = blank(); state.theme = t; state.form = f; save(); syncButtons(); renderTray(); applyLook(); toast("Picks cleared"); document.dispatchEvent(new CustomEvent("kit:picks")); });
  }
  function copyPicks() {
    var txt = line() || "(no picks)";
    function fallback() {
      var ta = document.createElement("textarea"); ta.value = txt; ta.setAttribute("readonly", ""); ta.style.position = "fixed"; ta.style.opacity = "0"; document.body.appendChild(ta); ta.select();
      var ok = false; try { ok = document.execCommand("copy"); } catch (e) { ok = false; }
      document.body.removeChild(ta); toast(ok ? "Copied: " + txt : "Copy blocked by the browser. Select the line in the tray and copy it.");
    }
    try {
      if (navigator.clipboard && window.isSecureContext) navigator.clipboard.writeText(txt).then(function () { toast("Copied: " + txt); }, fallback);
      else fallback();
    } catch (e) { fallback(); }
  }
  function exportObj() { return { picks: JSON.parse(JSON.stringify(state.picks)), line: line(), form: state.form, theme: state.theme, kit_version: KIT.meta.version, timestamp: new Date().toISOString() }; }
  function downloadPicks() {
    var blob = new Blob([JSON.stringify(exportObj(), null, 2)], { type: "application/json" });
    var a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = "picks.json"; document.body.appendChild(a); a.click();
    setTimeout(function () { URL.revokeObjectURL(a.href); a.remove(); }, 500);
    toast("Downloaded picks.json");
  }

  var toastEl, toastT;
  function toast(msg) {
    if (!toastEl) { toastEl = document.createElement("div"); toastEl.className = "toast"; toastEl.setAttribute("role", "status"); document.body.appendChild(toastEl); }
    toastEl.textContent = msg; toastEl.classList.add("show"); clearTimeout(toastT); toastT = setTimeout(function () { toastEl.classList.remove("show"); }, 2200);
  }

  /* ---------------------------------------------------------- option shell used by every page */
  function opt(o, preview, extraFoot) {
    var rec = KIT.meta.recommended, c = catOf(o.id), isRec = SINGLE.indexOf(c) >= 0 ? rec[c] === o.id : (rec[c] || []).indexOf(o.id) >= 0;
    return '<article class="opt' + (isRec ? " is-recommended" : "") + '" id="' + o.id + '" aria-labelledby="h-' + o.id + '">' +
      '<header class="opt-head"><span class="id">' + o.id + '</span><h3 id="h-' + o.id + '">' + esc(o.name) + "</h3>" + pickButton(o.id, o.name) + "</header>" +
      '<div class="opt-body">' + preview + "</div>" +
      '<footer class="opt-foot"><span><b>Fits best:</b> ' + esc(o.best_for || "") + "</span>" + (o.user ? "<span><b>Serves:</b> " + esc(o.user) + "</span>" : "") + (extraFoot || "") + "</footer></article>";
  }

  function setForm(obj) { state.form = obj; save(); renderTray(); }
  function setPicks(p) {
    ORDER.forEach(function (k) { if (k in p) state.picks[k] = SINGLE.indexOf(k) >= 0 ? (p[k] || null) : (p[k] || []).slice(); });
    save(); syncButtons(); renderTray(); applyLook(); document.dispatchEvent(new CustomEvent("kit:picks"));
  }
  function getState() { return JSON.parse(JSON.stringify(state)); }

  window.addEventListener("storage", function (e) { if (e.key === KEY) { state = load(); applyLook(); syncButtons(); renderTray(); document.dispatchEvent(new CustomEvent("kit:picks")); } });
  document.addEventListener("click", function (e) { var b = e.target.closest && e.target.closest("[data-pick]"); if (b) toggle(b.getAttribute("data-pick")); });

  window.KITUI = { esc: esc, icon: icon, svg: svg, state: stateChip, sev: sev, src: src, ev: ev, opt: opt, pickButton: pickButton, byId: byId,
    syncButtons: syncButtons, toast: toast, setForm: setForm, setPicks: setPicks, getState: getState, exportObj: exportObj, line: line, STATE_MEANING: STATE_MEANING,
    activePalette: activePalette, activeFont: activeFont };

  applyLook();
  document.addEventListener("DOMContentLoaded", function () { renderHeader(); applyLook(); renderTray(); syncButtons(); });
})();
