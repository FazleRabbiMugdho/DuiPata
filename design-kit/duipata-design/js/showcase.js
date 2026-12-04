/* showcase-only behaviour; every block is guarded so each preview page can include it */
(() => {
  const root = document.documentElement, $ = (id) => document.getElementById(id);
  const toast = (t) => { const el = $("toast"); if (!el) return; el.textContent = t; el.setAttribute("data-on", ""); clearTimeout(el._t); el._t = setTimeout(() => el.removeAttribute("data-on"), 1400); };
  const themeBtn = $("themeBtn"); if (themeBtn) themeBtn.onclick = () => root.dataset.theme = root.dataset.theme === "dark" ? "light" : "dark";
  const mb = $("motionBtn"); if (mb) mb.onclick = () => { const r = root.dataset.motion === "reduced"; root.dataset.motion = r ? "full" : "reduced"; mb.lastChild.textContent = r ? "Motion: full" : "Motion: reduced"; };
  const cover = document.querySelector(".dp-kill__cover");
  if (cover) cover.addEventListener("keydown", e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); e.target.click(); } });

  const grid = $("iconGrid");
  if (grid) {
    const groups = [["Brand",["dp-mark"]],["Eight stages",["dp-collect","dp-observe","dp-correlate","dp-attribute","dp-decide","dp-remediate","dp-verify","dp-learn"]],
     ["Lifecycle",["dp-detected","dp-needs-review","dp-awaiting","dp-executing","dp-resolved","dp-escalated"]],
     ["Safety & control",["dp-guard","dp-refused","dp-kill","dp-approve","dp-autonomy","dp-human","dp-agent","dp-court","dp-injection"]],
     ["Court verdicts",["dp-supported","dp-ruled-out","dp-insufficient"]],
     ["Evidence & mesh",["dp-metric","dp-log","dp-span","dp-gap","dp-commit","dp-pull-request","dp-mesh-rule","dp-pool","dp-pod","dp-canary","dp-rate-limit","dp-retry","dp-self-heal","dp-flap"]],
     ["SLO",["dp-budget","dp-burn","dp-window","dp-exclude"]],
     ["Utility",["dp-replay","dp-reseed","dp-history","dp-degraded","dp-dry-run","dp-edit","dp-arrow"]]];
    grid.innerHTML = groups.map(([g, ids]) => `<div class="sc-icongrp">${g}</div><div class="sc-icons">` +
      ids.map(id => `<button class="sc-icon" type="button" data-id="${id}"><svg><use href="#${id}"/></svg><span>${id.slice(3)}</span></button>`).join("") + `</div>`).join("");
    grid.addEventListener("click", (e) => { const b = e.target.closest(".sc-icon"); if (!b) return;
      navigator.clipboard?.writeText(`<svg class="dp-icon"><use href="/static/icons/icons.svg#${b.dataset.id}"/></svg>`); toast("copied #" + b.dataset.id); });
  }
  const strip = $("strip");
  if (strip) strip.innerHTML = Array.from({length:8}, (_, i) => `<div><i style="-webkit-mask-position:${-48*i}px 0;mask-position:${-48*i}px 0"></i><span>f${i}</span></div>`).join("");

  const replay = (el, cls) => { el.classList.remove(cls); void el.offsetWidth; el.classList.add(cls); };
  document.querySelectorAll("[data-play]").forEach(b => b.onclick = () => {
    const k = b.dataset.play, st = $("mo-" + k);
    if (k === "steep") replay(st.firstElementChild, "dp-steep-in");
    if (k === "pluck") replay(st.firstElementChild, "dp-pluck-in");
    if (k === "unfurl") st.querySelectorAll(".dp-ev").forEach(c => replay(c, "dp-unfurl-in"));
    if (k === "gate") replay(st, "dp-gate");
    if (k === "stamp") st.querySelectorAll(".dp-verdict").forEach((c, i) => { c.style.animationDelay = i * 140 + "ms"; replay(c, "dp-stamp-in"); });
    if (k === "flap") { const s = st.querySelector(".dp-flap > span"); s.style.animation = "none"; void s.offsetWidth; s.style.animation = ""; }
  });
  const r = $("burnRange"), em = $("ember");
  if (r && em) r.oninput = () => { em.style.setProperty("--burn", r.value); $("burnVal").textContent = r.value + "×"; em.dataset.tier = +r.value < 1 ? "none" : ""; };

  const incCard = $("incCard"), rb = $("replayBox");
  if (incCard) dpReplayWatermark(incCard, "20261203");
  if (rb) dpReplayWatermark(rb, "20261203");
  const rs = $("reseedBtn");
  if (rs && rb) rs.onclick = () => { const s = String(Math.floor(Math.random() * 9e7) + 1e7); dpReplayWatermark(rb, s); toast("seed " + s); };
})();
