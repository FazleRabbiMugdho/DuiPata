/* DuiPata — behaviour layer, part 2. Plain JS, no dependencies, safe to include on any page. */
(() => {
  /* ---------- deterministic hash -> PRNG (same id always draws the same picture) ---------- */
  const xmur3 = (s) => { let h = 1779033703 ^ s.length; for (let i = 0; i < s.length; i++) { h = Math.imul(h ^ s.charCodeAt(i), 3432918353); h = (h << 13) | (h >>> 19); } return () => { h = Math.imul(h ^ (h >>> 16), 2246822507); h = Math.imul(h ^ (h >>> 13), 3266489909); return (h ^= h >>> 16) >>> 0; }; };
  const mulberry = (a) => () => { a |= 0; a = (a + 0x6D2B79F5) | 0; let t = Math.imul(a ^ (a >>> 15), 1 | a); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
  const rng = (seed) => mulberry(xmur3(String(seed))());
  let uid = 0;

  /* ---------- sigil: a record's face. 5x5 mirrored grid of tea leaves; an amber bud marks a human hand ---------- */
  window.dpSigil = (seed, { human = false } = {}) => {
    const r = rng("sigil:" + seed), cell = 12;
    const leaf = (cx, cy, rot, s, flip) => `<g transform="translate(${cx} ${cy}) scale(${flip ? -s : s} ${s}) rotate(${rot})"><path d="M0 -4.6C3.1 -2 3.1 2.4 0 4.6-3.1 2.4-3.1-2 0-4.6Z" fill="currentColor"/><path d="M0 -3V3.4" stroke="var(--dp-panel,#111A17)" stroke-width=".7" stroke-linecap="round"/></g>`;
    let g = ""; const budCell = human ? Math.floor(r() * 15) : -1; let idx = 0;
    for (let row = 0; row < 5; row++) for (let col = 0; col < 3; col++) {
      const v = r(), rot = Math.floor(r() * 4) * 45 - 45, s = .8 + r() * .35, i = idx++;
      if (v < .38) continue;
      const cx = col * cell + 6, cy = row * cell + 6, mx = (4 - col) * cell + 6;
      if (i === budCell) { g += `<path transform="translate(${cx} ${cy}) rotate(-45)" d="M-3.4 3.4a3.4 3.4 0 1 1 6.8 0 3.4 3.4 0 0 1-6.8 0Z M-3.4 3.4V-3.4H3.4" fill="var(--dp-human,#E3A44A)" stroke="none"/>`; continue; }
      g += leaf(cx, cy, rot, s, false);
      if (col < 2) g += leaf(mx, cy, rot, s, true);
    }
    return `<svg viewBox="0 0 60 60" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">${g}</svg>`;
  };

  /* ---------- seal: the round chop pressed on a closed record ---------- */
  window.dpSeal = ({ top = "DUIPATA · RESOLVED", bottom = "INC-004 · 02:31 BST", big = "1.64%", small = "BUDGET CONSUMED" } = {}) => {
    const k = ++uid, id = `seal${k}`;
    let ticks = ""; for (let i = 0; i < 72; i++) { const a = i * 5 * Math.PI / 180, l = i % 6 === 0 ? 6 : 3.2; const x1 = 110 + Math.sin(a) * 99, y1 = 110 - Math.cos(a) * 99, x2 = 110 + Math.sin(a) * (99 - l), y2 = 110 - Math.cos(a) * (99 - l); ticks += `<path d="M${x1.toFixed(1)} ${y1.toFixed(1)}L${x2.toFixed(1)} ${y2.toFixed(1)}"/>`; }
    return `<svg viewBox="0 0 220 220" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="${top} ${bottom}">
<defs><filter id="${id}f" x="-5%" y="-5%" width="110%" height="110%"><feTurbulence type="fractalNoise" baseFrequency=".9" numOctaves="2" seed="5" result="n"/><feColorMatrix in="n" type="matrix" values="0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 -1.5 1.38" result="m"/><feComposite in="SourceGraphic" in2="m" operator="in" result="e"/><feTurbulence type="fractalNoise" baseFrequency=".05" numOctaves="2" seed="2" result="w"/><feDisplacementMap in="e" in2="w" scale="1.8"/></filter>
<path id="${id}t" d="M 34 110 A 76 76 0 0 1 186 110"/><path id="${id}b" d="M 22 110 A 88 88 0 0 0 198 110"/></defs>
<g filter="url(#${id}f)" fill="currentColor" stroke="currentColor">
<circle cx="110" cy="110" r="106" fill="none" stroke-width="3.2"/><circle cx="110" cy="110" r="101" fill="none" stroke-width=".9"/>
<g stroke-width="1.2" fill="none">${ticks}</g>
<circle cx="110" cy="110" r="68" fill="none" stroke-width="1.4"/><circle cx="110" cy="110" r="64" fill="none" stroke-width=".7" stroke-dasharray="2 3"/>
<text font-family="'JetBrains Mono',ui-monospace,monospace" font-size="12.5" font-weight="600" letter-spacing="3.2" stroke="none"><textPath href="#${id}t" startOffset="50%" text-anchor="middle">${top}</textPath></text>
<text font-family="'JetBrains Mono',ui-monospace,monospace" font-size="11" font-weight="500" letter-spacing="2.2" stroke="none"><textPath href="#${id}b" startOffset="50%" text-anchor="middle">${bottom}</textPath></text>
<g stroke="none"><circle cx="30" cy="110" r="2.6"/><circle cx="190" cy="110" r="2.6"/></g>
<g transform="translate(110 72) scale(1.05) translate(-12 -12)" stroke="none"><path d="M11.4 21.2C6.3 20.4 3.4 15.6 4.6 8.6c4.5 1.2 7.4 5.4 6.8 12.6Z"/><path d="M12.6 21.2c5.1-.8 8-5.6 6.8-12.6-4.5 1.2-7.4 5.4-6.8 12.6Z"/><path d="M12 2.4c2.1 2 2.6 5 0 7.6-2.6-2.6-2.1-5.6 0-7.6Z"/></g>
<text x="110" y="124" text-anchor="middle" font-family="'Public Sans',sans-serif" font-size="30" font-weight="600" stroke="none">${big}</text>
<text x="110" y="141" text-anchor="middle" font-family="'JetBrains Mono',monospace" font-size="8.2" letter-spacing="1.6" stroke="none">${small}</text>
<path d="M82 150H138" stroke-width="1" fill="none"/>
<text x="110" y="162" text-anchor="middle" font-family="'JetBrains Mono',monospace" font-size="7.6" letter-spacing="1.4" stroke="none">VERIFIED · HUMAN CLOSED</text>
</g></svg>`;
  };

  /* ---------- text-tile watermark: dpTextWatermark(el, "PROPOSED · NOT EXECUTED", {ink:"var(--dp-human)"}) ---------- */
  window.dpTextWatermark = (el, text, { angle = -16, w = 300, h = 120, ink } = {}) => {
    const esc = text.replace(/&/g, "&amp;").replace(/</g, "&lt;");
    const svg = `<svg xmlns='http://www.w3.org/2000/svg' width='${w}' height='${h}'><g transform='rotate(${angle} ${w / 2} ${h / 2})' font-family='monospace' font-weight='600' font-size='12' letter-spacing='3'><text x='-20' y='${h / 2 - 8}'>${esc}</text><text x='-170' y='${h / 2 + 34}'>${esc}</text><text x='130' y='${h / 2 + 34}'>${esc}</text></g></svg>`;
    el.classList.add("dp-wm-tile"); el.style.setProperty("--dp-tile-url", `url("data:image/svg+xml,${encodeURIComponent(svg)}")`);
    el.style.setProperty("--dp-tile-w", w + "px"); el.style.setProperty("--dp-tile-h", h + "px"); if (ink) el.style.setProperty("--dp-tile-ink", ink);
  };

  /* ---------- odometer ---------- */
  window.dpOdometer = (el, value) => {
    const s = String(value);
    if (el.dataset.len !== String(s.length)) {
      el.dataset.len = s.length; el.classList.add("dp-odo");
      el.innerHTML = [...s].map((ch, k) => /\d/.test(ch)
        ? `<span class="dp-odo__col"><span class="dp-odo__strip" style="--d:0;--k:${k}">${[...Array(10).keys()].map((d) => `<span>${d}</span>`).join("")}</span></span>`
        : `<span class="dp-odo__col"><span class="dp-odo__ch">${ch}</span></span>`).join("");
    }
    el.querySelectorAll(".dp-odo__col").forEach((col, k) => { const st = col.firstElementChild; if (st.classList.contains("dp-odo__strip")) st.style.setProperty("--d", s[k]); else st.textContent = s[k]; });
    el.setAttribute("aria-label", s);
  };

  /* ---------- split-flap word ---------- */
  window.dpFlapWord = (el, text) => {
    const t = [...String(text)];
    if (!el.classList.contains("dp-flapword")) { el.classList.add("dp-flapword"); el.innerHTML = ""; }
    while (el.children.length < t.length) { const c = document.createElement("span"); c.className = "dp-fc"; c.innerHTML = "<b>&nbsp;</b>"; el.appendChild(c); }
    while (el.children.length > t.length) el.lastChild.remove();
    const step = 55 * (parseFloat(getComputedStyle(document.documentElement).getPropertyValue("--dp-speed")) || 1);
    [...el.children].forEach((c, i) => {
      const b = c.firstElementChild, nxt = t[i] === " " ? " " : t[i];
      if (b.textContent === nxt) return;
      setTimeout(() => { c.classList.remove("flip"); void c.offsetWidth; c.classList.add("flip"); setTimeout(() => { b.textContent = nxt; }, 190 * (step / 55)); }, i * step);
    });
    el.setAttribute("aria-label", text);
  };

  /* ---------- teacup (error budget) ---------- */
  window.dpCup = (svg, lvl) => { svg.style.setProperty("--lvl", Math.max(0, Math.min(1, lvl))); if (lvl < .25) svg.setAttribute("data-low", ""); else svg.removeAttribute("data-low"); };

  /* ---------- leaf-fall ---------- */
  window.dpLeafFall = (host, n = 18) => {
    host.querySelectorAll(".dp-fall").forEach((e) => e.remove());
    const f = document.createElement("div"); f.className = "dp-fall"; host.appendChild(f);
    const h = host.clientHeight + 30;
    for (let i = 0; i < n; i++) {
      const i1 = document.createElement("i"), b = document.createElement("b");
      i1.style.cssText = `--x:${(Math.random() * 100).toFixed(1)}%;--t:${(2.6 + Math.random() * 1.8).toFixed(2)}s;--dl:${(Math.random() * 1.1).toFixed(2)}s;--h:${h}px`;
      b.style.cssText = `--w:${(9 + Math.random() * 9).toFixed(0)}px;--c:${Math.random() < .14 ? "var(--dp-accent)" : "var(--dp-brand)"}`;
      i1.appendChild(b); f.appendChild(i1);
    }
    setTimeout(() => f.remove(), 6500);
  };

  /* ---------- ink-draw: measure paths, then run ---------- */
  window.dpInk = (svgWrap) => {
    svgWrap.classList.remove("run");
    svgWrap.querySelectorAll("path.ink").forEach((p) => p.style.setProperty("--len", Math.ceil(p.getTotalLength()) + 2));
    void svgWrap.getBoundingClientRect(); requestAnimationFrame(() => svgWrap.classList.add("run"));
  };

  /* ---------- generic replay of a CSS animation class ---------- */
  window.dpReplayClass = (el, cls) => { el.classList.remove(cls); void el.offsetWidth; el.classList.add(cls); };

  /* ---------- SMIL (SVG <animate>) ignores CSS, so honour reduced motion here ---------- */
  const syncSmil = () => {
    const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches || document.documentElement.dataset.motion === "reduced";
    document.querySelectorAll("svg").forEach((s) => { try { reduced ? s.pauseAnimations() : s.unpauseAnimations(); } catch (e) {} });
  };
  document.addEventListener("DOMContentLoaded", syncSmil);
  new MutationObserver(syncSmil).observe(document.documentElement, { attributes: true, attributeFilter: ["data-motion"] });

  /* ---------- fill any declarative placeholders ---------- */
  const hydrate = (root = document) => {
    root.querySelectorAll("[data-sigil]").forEach((el) => { el.innerHTML = dpSigil(el.dataset.sigil, { human: el.dataset.by === "human" }); el.removeAttribute("data-sigil"); });
    root.querySelectorAll("[data-seal]").forEach((el) => { try { el.innerHTML = dpSeal(JSON.parse(el.dataset.seal)); } catch (e) {} el.removeAttribute("data-seal"); });
  };
  document.addEventListener("DOMContentLoaded", () => hydrate());
  document.addEventListener("htmx:afterSwap", (e) => hydrate(e.target));
  window.dpHydrate = hydrate;
})();
