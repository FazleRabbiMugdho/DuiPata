/* DuiPata — tiny behaviour layer (no framework, HTMX-friendly). */
(() => {
  /* Hold-to-approve: the human must hold for --dp-dur-hold. Releasing early cancels.
     Works with pointer and with Space/Enter held. On completion it fires
     `dp:approved` on the button; wire hx-trigger="dp:approved" to POST. */
  const HOLD_MS = 1200;
  function bindHold(btn) {
    let t = null;
    const start = (e) => {
      if (btn.hasAttribute("data-done") || t) return;
      if (e.type === "keydown" && e.key !== " " && e.key !== "Enter") return;
      e.preventDefault();
      btn.setAttribute("data-holding", "");
      t = setTimeout(() => {
        btn.removeAttribute("data-holding"); btn.setAttribute("data-done", "");
        const label = btn.querySelector("[data-label]"); if (label) label.textContent = btn.dataset.doneText || "Approved";
        btn.dispatchEvent(new CustomEvent("dp:approved", { bubbles: true }));
        t = null;
      }, HOLD_MS);
    };
    const stop = () => { if (!t) return; clearTimeout(t); t = null; btn.removeAttribute("data-holding"); };
    btn.addEventListener("pointerdown", start);
    btn.addEventListener("keydown", (e) => { if (!e.repeat) start(e); });
    ["pointerup", "pointerleave", "pointercancel", "keyup", "blur"].forEach((ev) => btn.addEventListener(ev, stop));
  }

  /* Kill switch: first click lifts the cover, second click presses. Cover drops after 4 s. */
  function bindKill(k) {
    const cover = k.querySelector(".dp-kill__cover"), btn = k.querySelector(".dp-kill__btn");
    let drop;
    cover.addEventListener("click", () => {
      k.setAttribute("data-armed", ""); btn.focus();
      clearTimeout(drop); drop = setTimeout(() => k.removeAttribute("data-armed"), 4000);
    });
    btn.addEventListener("click", () => {
      if (!k.hasAttribute("data-armed")) return;
      const root = document.documentElement;
      const halted = root.getAttribute("data-agent") === "halted";
      root.setAttribute("data-agent", halted ? "live" : "halted");
      k.querySelector(".dp-kill__label b").textContent = halted ? "KILL SWITCH" : "AGENT HALTED";
      k.dispatchEvent(new CustomEvent("dp:kill", { bubbles: true, detail: { halted: !halted } }));
      k.removeAttribute("data-armed");
    });
  }

  /* Replay watermark with the live seed: dpReplayWatermark(el, "20261203") */
  window.dpReplayWatermark = (el, seed, line2 = "NOT LIVE TRAFFIC · BST +06:00") => {
    const svg = `<svg xmlns='http://www.w3.org/2000/svg' width='360' height='160'><g transform='rotate(-18 180 80)' font-family='monospace' font-size='12' letter-spacing='2'><text x='10' y='60'>FIXTURE REPLAY · SEED ${seed}</text><text x='-80' y='130'>${line2}</text></g></svg>`;
    el.style.setProperty("--dp-replay-url", `url("data:image/svg+xml,${encodeURIComponent(svg)}")`);
  };

  /* Tally marks for "k of n signals observed" — never a percentage. */
  window.dpTally = (k) => {
    let out = "", x = 2;
    for (let g = 0; g < Math.ceil(k / 5); g++) {
      const n = Math.min(5, k - g * 5);
      for (let i = 0; i < Math.min(n, 4); i++) out += `<path d="M${x + i * 4} 2v12"/>`;
      if (n === 5) out += `<path d="M${x - 2} 12L${x + 14} 4"/>`;
      x += 22;
    }
    return `<svg viewBox="0 0 ${x} 16" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" aria-hidden="true">${out}</svg>`;
  };

  const init = (root = document) => {
    root.querySelectorAll(".dp-btn--hold:not([data-bound])").forEach((b) => { b.dataset.bound = ""; bindHold(b); });
    root.querySelectorAll(".dp-kill:not([data-bound])").forEach((k) => { k.dataset.bound = ""; bindKill(k); });
    root.querySelectorAll("[data-tally]").forEach((el) => { el.innerHTML = dpTally(+el.dataset.tally) + el.innerHTML; el.removeAttribute("data-tally"); });
  };
  document.addEventListener("DOMContentLoaded", () => init());
  document.addEventListener("htmx:afterSwap", (e) => init(e.target));
})();
