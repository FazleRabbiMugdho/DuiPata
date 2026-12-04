"""DuiPata kit v2 asset generator: icons-more, duotone glyphs, sprites, watermarks."""
import math, pathlib, sys, random
import numpy as np

root = pathlib.Path(sys.argv[1])
for d in ("icons", "sprites", "watermarks"):
    (root / d).mkdir(exist_ok=True)
G = "#6FBF8E"
f1 = lambda v: f"{v:.1f}".rstrip("0").rstrip(".")

# =====================================================================
# 1. MORE ICONS  (24px grid, 1.6 stroke)
# =====================================================================
I = {}
# services
I["svc-payments"] = '<rect x="3" y="6" width="18" height="12" rx="2.2"/><path d="M3 10h18M6.5 14.5H10"/>'
I["svc-ledger"] = '<path d="M5.5 4.5h11.5a1.5 1.5 0 0 1 1.5 1.5v13.5H7A1.5 1.5 0 0 1 5.5 18Z"/><path d="M5.5 18A1.5 1.5 0 0 1 7 16.5h11.5M10 8.5h5M10 11.5h5"/>'
I["svc-kyc"] = '<rect x="3" y="5.5" width="18" height="13" rx="2.2"/><circle cx="8.6" cy="11" r="1.9"/><path d="M5.8 16c.5-1.7 1.6-2.4 2.8-2.4s2.3.7 2.8 2.4M14 10h4M14 13.5h3"/>'
I["svc-settlement"] = '<path d="m12 3.8 8.5 4.4-8.5 4.4-8.5-4.4Z"/><path d="m3.5 12.2 8.5 4.4 8.5-4.4M3.5 16.2l8.5 4.4 8.5-4.4"/>'
I["svc-notify"] = '<path d="M6 16.5V11a6 6 0 0 1 12 0v5.5l1.5 1.5h-15Z"/><path d="M10 20.5a2 2 0 0 0 4 0"/>'
I["svc-fx"] = '<path d="M4 8h15M15.5 4.5 19 8l-3.5 3.5M20 16H5M8.5 12.5 5 16l3.5 3.5"/>'
I["svc-edge"] = '<path d="M4 20.5V11a8 8 0 0 1 16 0v9.5M3 20.5h18"/><path d="M9 20.5v-5a3 3 0 0 1 6 0v5"/>'
I["svc-cache"] = '<ellipse cx="12" cy="6.5" rx="7" ry="2.5"/><path d="M5 6.5v11c0 1.4 3.1 2.5 7 2.5s7-1.1 7-2.5v-11M5 12c0 1.4 3.1 2.5 7 2.5s7-1.1 7-2.5"/>'
# mesh
I["sidecar"] = '<rect x="3.5" y="6" width="17" height="12" rx="3"/><rect x="13" y="9" width="5" height="6" rx="1.5"/><path d="M6.5 12H10"/>'
I["virtual-service"] = '<path d="M12 3.5v17M12 6h7l1.5 2.2-1.5 2.3h-7M12 13H5l-1.5 2.2L5 17.5h7"/>'
I["ejection"] = '<path d="M4.5 14.5h15v5.5h-15Z"/><path d="M12 11.5V4M8.5 7.5 12 4l3.5 3.5M8 17.2h.01M12 17.2h.01"/>'
I["deadline"] = '<circle cx="12" cy="13.5" r="7.2"/><path d="M12 13.5V9.5M9.5 3.5h5M18.2 6l1.4-1.4"/>'
I["circuit-breaker"] = '<circle cx="5" cy="12" r="1.5"/><circle cx="19" cy="12" r="1.5"/><path d="M6.5 12H9M15 12h2.5M9 12l5.5-5"/>'
I["connection"] = '<path d="M9 3.5v4M15 3.5v4M6.5 7.5h11V11a5.5 5.5 0 0 1-11 0Z"/><path d="M12 16.5v4"/>'
I["queue-overflow"] = '<path d="M3.5 8h10v8h-10ZM6.8 8v8M10.2 8v8"/><path d="M13.5 12H20.5M18 9.2l2.8 2.8-2.8 2.8"/>'
I["sampling"] = '<path d="M5 19.5v-5M9.5 19.5v-13M14 19.5v-8M3.5 19.5h17"/><path d="M18.5 19.5V9" stroke-dasharray="1.6 2.4"/>'
# gitops / change
I["merge"] = '<circle cx="6" cy="5.5" r="2.2"/><circle cx="6" cy="18.5" r="2.2"/><circle cx="18" cy="13.5" r="2.2"/><path d="M6 7.7v8.6M6 12c0 1.5 1 1.5 3 1.5h6.8"/>'
I["revert"] = '<path d="M8.5 5 4.5 9l4 4"/><path d="M4.5 9H15a5 5 0 0 1 0 10h-4"/>'
I["bot"] = '<rect x="4.5" y="8.5" width="15" height="11" rx="3"/><circle cx="12" cy="4.3" r="1.2"/><path d="M12 5.5v3M9.2 14h.01M14.8 14h.01M2.5 13v3M21.5 13v3"/>'
I["signed"] = '<path d="M12 3.5 5 6v5.5c0 4.2 3 7.4 7 9 4-1.6 7-4.8 7-9V6Z"/><path d="m8.8 12 2.3 2.3 4.2-4.6"/>'
I["feature-flag"] = '<path d="M6 21V4M6 4.5h11.5l-2.3 3.6 2.3 3.6H6"/>'
I["configmap"] = '<path d="M4 8h9M17 8h3M4 16h3M11 16h9"/><circle cx="15" cy="8" r="2"/><circle cx="9" cy="16" r="2"/>'
I["audit-log"] = '<path d="M8.5 4.5h7v3h-7Z"/><path d="M6.5 6h-1v14.5h13V6h-1"/><path d="m9 14 2.2 2.2 4-4.4"/>'
I["sync-window"] = '<rect x="4" y="5.5" width="16" height="15" rx="2"/><path d="M4 10h16M8.5 3.5v4M15.5 3.5v4M9.5 13.5l5 4.5M14.5 13.5l-5 4.5"/>'
I["interval"] = '<path d="M8.5 20.5h7L14 4.5h-4Z"/><path d="M12 17.5 15.2 8M9.8 13h4.4"/>'
# telemetry
I["counter-reset"] = '<path d="M3.5 18.5 9 6.5v12l5.5-12v12L20 6.5"/>'
I["histogram"] = '<path d="M3.5 20.5h17"/><path d="M6.5 20.5v-5M10.5 20.5V8.5M14.5 20.5V5M18.5 20.5v-9" stroke-width="2.6"/>'
I["trace-tree"] = '<circle cx="5.5" cy="6" r="1.7"/><circle cx="12" cy="12" r="1.7"/><circle cx="18.5" cy="18" r="1.7"/><circle cx="18.5" cy="6" r="1.7"/><path d="m7 7.3 3.6 3.4M13.4 13.3l3.7 3.4M7.2 6h9.6"/>'
I["exemplar"] = '<path d="m12 3.5 5 5-5 5-5-5Z"/><path d="M12 13.5V21M8.5 21h7"/>'
I["collector"] = '<path d="M3.5 7h5M3.5 12h5M3.5 17h5M8.5 7c3.5 0 3.5 5 7 5M8.5 17c3.5 0 3.5-5 7-5M15.5 12h5M18 9.5l2.5 2.5-2.5 2.5"/>'
I["query"] = '<rect x="3.5" y="5" width="17" height="14" rx="2"/><path d="m7 10 3 2-3 2M12.5 15H17"/>'
I["dead-man"] = '<path d="M12 20s-7.5-4.6-7.5-10.2a4.1 4.1 0 0 1 7.5-2.3 4.1 4.1 0 0 1 7.5 2.3C19.5 15.4 12 20 12 20Z"/><path d="M7.5 12h2.2l1.2-2.4 2 4.2 1.2-1.8h2.4"/>'
I["latency"] = '<path d="M4 18a8 8 0 0 1 16 0M12 18l4.2-6M4 18h2.5M17.5 18H20"/>'
I["no-data"] = '<circle cx="12" cy="12" r="7.5" stroke-dasharray="2.4 2.4"/><path d="M7 17 17 7"/>'
# people
I["role-sre"] = '<circle cx="10" cy="8.5" r="3.2"/><path d="M3.5 20c0-3.6 2.8-5.8 6.5-5.8s6.5 2.2 6.5 5.8M18.5 5a3.6 3.6 0 0 1 0 5M21 2.8a6.8 6.8 0 0 1 0 9.4"/>'
I["role-platform"] = '<circle cx="9.5" cy="8.5" r="3.2"/><path d="M3 20c0-3.6 2.7-5.8 6.5-5.8"/><circle cx="17" cy="16.5" r="2.2"/><path d="M17 11.8V13M17 20v1.2M12.3 16.5h1.2M20.5 16.5h1.2M13.7 13.2l.9.9M19.4 18.9l.9.9M20.3 13.2l-.9.9M14.6 18.9l-.9.9"/>'
I["role-owner"] = '<circle cx="9.5" cy="8.5" r="3.2"/><path d="M3 20c0-3.6 2.7-5.8 6.5-5.8s6.5 2.2 6.5 5.8M19 12V4.5M19 5h3l-1 1.7 1 1.7h-3"/>'
I["role-manager"] = '<circle cx="9.5" cy="8.5" r="3.2"/><path d="M3 20c0-3.6 2.7-5.8 6.5-5.8M14.5 20v-3M17.5 20v-6M20.5 20v-9"/>'
I["authorship"] = '<circle cx="6" cy="6" r="2.2"/><circle cx="18" cy="6" r="2.2"/><circle cx="12" cy="18" r="2.2"/><path d="m7.4 7.8 3.2 8.2M16.6 7.8l-3.2 8.2"/>'
I["approval-timeout"] = '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5v5M12 15.8h.01" stroke-width="2.2"/>'
# agent
I["tool-call"] = '<path d="M14.5 6.5a4 4 0 0 0-5.2 5.2L4 17v3h3l5.3-5.3a4 4 0 0 0 5.2-5.2l-2.5 2.5-2.3-.4-.4-2.3Z"/>'
I["trajectory"] = '<path d="M4 17c4 0 4-10 8-10s4 10 8 10"/><circle cx="4" cy="17" r="1.3" fill="currentColor"/><circle cx="12" cy="7" r="1.3" fill="currentColor"/><circle cx="20" cy="17" r="1.3" fill="currentColor"/>'
I["step-budget"] = '<rect x="3" y="7.5" width="16" height="9" rx="2"/><path d="M21.5 10.5v3M6 10.5v3M9.5 10.5v3M13 10.5v3"/>'
I["loop-stop"] = '<path d="M8 8.2a3.8 3.8 0 1 0 0 7.6c3.8 0 4.2-7.6 8-7.6a3.8 3.8 0 1 1 0 7.6c-3.8 0-4.2-7.6-8-7.6Z"/><path d="M4.5 19.5 19.5 4.5"/>'
I["correction"] = '<path d="M7 3.5h10v17l-5-3.5-5 3.5Z"/><path d="M12 12c-2 0-3.2-1.2-3.2-3.2 2 0 3.2 1.2 3.2 3.2ZM12 12c0-2.2 1.2-3.4 3.2-3.4 0 2.2-1.2 3.4-3.2 3.4Z"/>'
I["quarantine"] = '<rect x="3.5" y="3.5" width="17" height="17" rx="2.5" stroke-dasharray="3 2.6"/><rect x="8.3" y="11" width="7.4" height="5.5" rx="1.2"/><path d="M9.7 11V9.5a2.3 2.3 0 0 1 4.6 0V11"/>'
I["schema-check"] = '<path d="M8.5 4.5C6.5 4.5 6 5.5 6 7v2c0 1.2-.7 2-2 3 1.3 1 2 1.8 2 3v2c0 1.5.5 2.5 2.5 2.5M15.5 4.5c2 0 2.5 1 2.5 2.5v2c0 1.2.7 2 2 3-1.3 1-2 1.8-2 3v2c0 1.5-.5 2.5-2.5 2.5"/><path d="m10 12 1.6 1.6 3-3.4"/>'
I["allowlist"] = '<path d="m4 6.5 1.5 1.5L8 5M11 6.5h9M4 12.5 5.5 14 8 11M11 12.5h9M4 18.5 5.5 20 8 17M11 18.5h9"/>'
I["propose"] = '<path d="M9.5 17.5h5M10.5 20.5h3M12 3.5a5.5 5.5 0 0 0-3 10.1v1.9h6v-1.9A5.5 5.5 0 0 0 12 3.5Z"/>'
I["scales"] = '<path d="M12 4v16M7.5 20.5h9M5 7.5h14"/><path d="M5 7.5 2.8 13a2.6 2.6 0 0 0 4.4 0ZM19 7.5 16.8 13a2.6 2.6 0 0 0 4.4 0Z"/>'
I["abstain"] = '<circle cx="12" cy="12" r="8.5"/><path d="M10 9v6M14 9v6"/>'
I["precision"] = '<circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="3.8"/><path d="M12 12h.01M12 1.8v3M12 19.2v3M1.8 12h3M19.2 12h3"/>'
I["saga"] = '<rect x="3.5" y="4.5" width="6" height="6" rx="1"/><rect x="14.5" y="13.5" width="6" height="6" rx="1"/><path d="M9.5 7.5H13a2 2 0 0 1 2 2v4M13.2 11.4l1.8 2 1.8-2"/>'
I["outbox"] = '<path d="M4 13.5h5l1.5 2.5h3l1.5-2.5h5v6H4Z"/><path d="M12 11V3.5M8.7 6.8 12 3.5l3.3 3.3"/>'
I["event-stream"] = '<path d="M3.5 17h17M17.5 14l3 3-3 3M6.5 17V9M11 17V5.5M15.5 17v-5"/>'
I["load-balancer"] = '<circle cx="12" cy="4.8" r="1.8"/><circle cx="5" cy="19.2" r="1.8"/><circle cx="12" cy="19.2" r="1.8"/><circle cx="19" cy="19.2" r="1.8"/><path d="M12 6.6v4M12 10.6c-4 0-7 1.4-7 6.8M12 10.6v6.8M12 10.6c4 0 7 1.4 7 6.8"/>'
I["blast-radius"] = '<circle cx="12" cy="12" r="1.8" fill="currentColor"/><circle cx="12" cy="12" r="5.5" stroke-dasharray="2.2 2.2"/><circle cx="12" cy="12" r="9" stroke-dasharray="1.2 3.2"/>'
I["onset"] = '<path d="M3.5 18h7l1.5-12 1.5 12h7"/>'
I["hold-30"] = '<circle cx="12" cy="12" r="8.5"/><path d="M12 12V3.5a8.5 8.5 0 0 1 8.5 8.5Z" fill="currentColor" fill-opacity=".28"/>'

sym = "".join(
    f'<symbol id="dp-{k}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">{v}</symbol>\n'
    for k, v in I.items())
(root / "icons/icons-more.svg").write_text(
    '<svg xmlns="http://www.w3.org/2000/svg" style="display:none">\n'
    '<!-- DuiPata icon sprite 2 · services, mesh, gitops, telemetry, people, agent · same grid and stroke as icons.svg -->\n' + sym + '</svg>\n')
print("icons-more:", len(I))

# =====================================================================
# 2. DUOTONE STAGE GLYPHS (48px; --dp-icon-2 = the human/accent leaf)
# =====================================================================
P = 'stroke="currentColor"'
S = 'stroke="var(--dp-icon-2,#E3A44A)"'
FW = 'fill="var(--dp-icon-fill,none)"'
def glyph(name, prim, sec, fill_prim=""):
    return (f'<symbol id="dg-{name}" viewBox="0 0 48 48" fill="none" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">'
            f'<g transform="scale(2)" stroke-width="1" ><g {P} {fill_prim}>{prim}</g><g {S}>{sec}</g></g></symbol>\n')
G48 = ""
G48 += glyph("collect", '<path d="M8.5 8C8.5 4.6 15.5 4.6 15.5 8"/><path d="M4.5 8h15l-2.2 12.5H6.7Z" fill="var(--dp-icon-fill,none)"/>', '<path d="M5.6 12.5h12.8M6.3 16.5h11.4"/><path d="M12 1.5c1.3 1.1 1.5 2.4 0 3.2-1.5-.8-1.3-2.1 0-3.2Z"/>')
G48 += glyph("observe", '<path d="M2.5 12C6.5 5.5 17.5 5.5 21.5 12 17.5 18.5 6.5 18.5 2.5 12Z" fill="var(--dp-icon-fill,none)"/>', '<circle cx="12" cy="12" r="3"/><path d="M12 9v6"/><path d="M12 2.5v2M5 5l1.2 1.2M19 5l-1.2 1.2"/>')
G48 += glyph("correlate", '<circle cx="4" cy="6" r="1.6"/><circle cx="4" cy="18" r="1.6"/><circle cx="20" cy="12" r="1.6"/>', '<path d="M5.6 6C10 6 9.5 12 13 12h5.4"/><path d="M5.6 18c4.4 0 3.9-6 7.4-6"/>')
G48 += glyph("attribute", '<path d="M3.5 5.5h8M5.5 9.5h5M5.5 13.5h6M3.5 17.5h7"/>', '<path d="M17 20.5s4-4.3 4-7.7a4 4 0 0 0-8 0c0 3.4 4 7.7 4 7.7Z" fill="var(--dp-icon-fill,none)"/><circle cx="17" cy="12.8" r="1.3"/>')
G48 += glyph("decide", '<path d="M12 21v-7.5"/><path d="M6 9V5.5h3.5M18 9V5.5h-3.5"/>', '<path d="M12 13.5 6 5.5M12 13.5l6-8"/>')
G48 += glyph("remediate", '<circle cx="6.5" cy="17.5" r="2.7"/><circle cx="17.5" cy="17.5" r="2.7"/>', '<path d="M8.4 15.6 17 3.5M15.6 15.6 7 3.5"/>')
G48 += glyph("verify", '<path d="M4.5 19.5C4.5 10 10 4.5 19.5 4.5 19.5 14 14 19.5 4.5 19.5Z" fill="var(--dp-icon-fill,none)"/>', '<path d="m8.8 12.6 2.3 2.3 4.4-4.9"/>')
G48 += glyph("learn", '<path d="M12 21v-8.5"/>', '<path d="M12 14.5c-4 0-6.5-2.6-6.5-6.5 4 0 6.5 2.6 6.5 6.5Z"/><path d="M12 12.5c0-4.4 2.4-7 6.5-7 0 4.4-2.4 7-6.5 7Z"/>')
(root / "icons/glyphs.svg").write_text(
    '<svg xmlns="http://www.w3.org/2000/svg" style="display:none">\n'
    '<!-- DuiPata duotone stage glyphs · 48px · primary = currentColor (machine), secondary = the dp-icon-2 CSS variable (set it to the human colour) -->\n' + G48 + '</svg>\n')

# =====================================================================
# 3. SPRITES  (48px frames; mask-friendly; every frame clipped)
# =====================================================================
Lf = "M22.8 42.4C12.6 40.8 6.8 31.2 9.2 17.2c9 2.4 14.8 10.8 13.6 25.2Z"
Rt = "M25.2 42.4c10.2-1.6 16-11.2 13.6-25.2-9 2.4-14.8 10.8-13.6 25.2Z"
Bd = "M24 4.8c4.2 4 5.2 10 0 15.2-5.2-5.2-4.2-11.2 0-15.2Z"

def strip(name, n, frames, note, extra_defs=""):
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{48*n}" height="48" viewBox="0 0 {48*n} 48" fill="{G}">',
           f'<!-- {name}: {n} frames x 48px · {note} · used as CSS mask, see css/sprites.css -->']
    defs = "".join(f'<clipPath id="c{i}"><rect x="{i*48}" y="0" width="48" height="48"/></clipPath>' for i in range(n))
    out.append(f"<defs>{defs}{extra_defs}</defs>")
    for i, body in enumerate(frames):
        out.append(f'<g clip-path="url(#c{i})"><g transform="translate({i*48} 0)">{body}</g></g>')
    out.append("</svg>")
    (root / f"sprites/{name}.svg").write_text("\n".join(out) + "\n")

ease = lambda t: 1 - (1 - t) ** 3

# 3.1 leaf-unfurl (8) -- rebuilt with clipping
fr = []
for i in range(8):
    t = i / 7; e = ease(t); s = .38 + .62 * e; rot = 32 * (1 - e); bs = .55 + .45 * min(1, t * 1.6)
    fr.append(f'<g transform="translate(24 42) scale({s:.3f}) translate(-24 -42)"><path transform="rotate({rot:.2f} 24 42)" d="{Lf}"/><path transform="rotate({-rot:.2f} 24 42)" d="{Rt}"/></g>'
              f'<g transform="translate(24 20) scale({bs:.3f}) translate(-24 -20)"><path d="{Bd}"/></g>')
strip("leaf-unfurl", 8, fr, "agent working · top 40% is the bud (colour it amber with a gradient)")

# 3.2 steam-cup (8, loop)
fr = []
for i in range(8):
    ph = 2 * math.pi * i / 8
    w = ""
    for k, x0 in enumerate((16.5, 24, 31.5)):
        top = 7 + (k % 2) * 3
        pts = []
        for j in range(15):
            y = 23 - (23 - top) * j / 14
            x = x0 + 2.5 * math.sin((23 - y) / 3.2 + ph + k * 1.9)
            pts.append(f"{x:.1f},{y:.1f}")
        w += f'<polyline points="{" ".join(pts)}" fill="none" stroke="{G}" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" stroke-opacity="{.95 - k*.12:.2f}"/>'
    cup = ('<path d="M9 27h24v4a11 11 0 0 1-11 11h-2A11 11 0 0 1 9 31Z"/>'
           f'<path d="M33 29.5h2.6a4.2 4.2 0 0 1 0 8.4H31.6" fill="none" stroke="{G}" stroke-width="2.6" stroke-linecap="round"/>'
           f'<path d="M6 44.5h31" fill="none" stroke="{G}" stroke-width="2.4" stroke-linecap="round"/>')
    fr.append(w + cup)
strip("steam-cup", 8, fr, "awaiting a human · loop")

# 3.3 ember-flame (6, loop)
outer = "M24 5C28 12 37 18 37 30a13 13 0 0 1-26 0C11 23 15 19 18 14c1 3 2 4 3.5 5C22 14 23 9 24 5Z"
inner = "M24 25c2.5 3 5 5.5 5 9a5 5 0 0 1-10 0c0-3 3-5.5 5-9Z"
fr = []
for sy, k in zip((1, 1.07, .97, 1.05, .94, 1.03), (0, 3.5, -2.5, 4, -3.5, 2)):
    fr.append(f'<g transform="translate(24 43) scale(1 {sy}) skewX({k}) translate(-24 -43)"><path fill-rule="evenodd" d="{outer} {inner}"/></g>')
strip("ember-flame", 6, fr, "burn rate · loop")

# 3.4 gate-close (8, once)
def half(x):
    d = f"M{x:.1f} 9h17v30h-17Z"
    for sx in (3.2, 7.4, 11.6):
        d += f"M{x+sx:.1f} 13h2.2v22h-2.2Z"
    return d
fr = []
for off in (11, 8, 5, 2.5, 1, 0, -.6, 0):
    body = f'<path fill-rule="evenodd" d="{half(6-off)}"/><path fill-rule="evenodd" d="{half(25+off)}"/>'
    fr.append(body)
fr[7] += '<circle cx="24" cy="24" r="4.2"/>'
fr[6] += '<circle cx="24" cy="24" r="2.2"/>'
strip("gate-close", 8, fr, "refusal · once")

# 3.5 tally-draw (5, once)
fr = []
for k in range(1, 5):
    fr.append("".join(f'<path d="M{9+8*j} 10v28" stroke="{G}" stroke-width="3.6" stroke-linecap="round" fill="none"/>' for j in range(k)))
fr.append(fr[3] + f'<path d="M4 33 38 15" stroke="{G}" stroke-width="3.6" stroke-linecap="round" fill="none"/>')
strip("tally-draw", 5, fr, "k of n signals observed · once")

# 3.6 verify-grow (8, once)
leaf = "M4.5 19.5C4.5 10 10 4.5 19.5 4.5 19.5 14 14 19.5 4.5 19.5Z"; chk = "m8.8 12.6 2.3 2.3 4.4-4.9"
fr = []
for i in range(8):
    p = min(1, (i + 1) / 5); c = max(0, (i - 3) / 4)
    fo = .22 if i >= 5 else 0
    fr.append(f'<g transform="scale(1.8) translate(1.5 1.5)" fill="none" stroke="{G}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">'
              f'<path d="{leaf}" pathLength="100" stroke-dasharray="{p*100:.1f} 100" fill="{G}" fill-opacity="{fo}"/>'
              f'<path d="{chk}" pathLength="100" stroke-dasharray="{c*100:.1f} 100" stroke-dashoffset="0"/></g>')
strip("verify-grow", 8, fr, "verified recovery · once")

# 3.7 wither-leaf (8, once)
fr = []
for i in range(8):
    a = i * 8.5; sy = 1 - i * .045; op = max(.3, 1 - i * .09); bs = max(.2, 1 - i * .11)
    fr.append(f'<g opacity="{op:.2f}"><g transform="translate(24 42) scale(1 {sy:.3f}) translate(-24 -42)"><path transform="rotate({-a:.1f} 24 42)" d="{Lf}"/><path transform="rotate({a:.1f} 24 42)" d="{Rt}"/></g>'
              f'<g transform="translate(24 {20+i*1.8:.1f}) scale({bs:.2f}) translate(-24 -20)"><path d="{Bd}"/></g></g>')
strip("wither-leaf", 8, fr, "agent halted · once")

# 3.8 pulse (8, loop)  dead-man heartbeat
pat = [(0, 24), (5, 24), (7, 20), (9.5, 31), (12, 9), (14.5, 36), (17, 24), (24, 24)]
fr = []
for i in range(8):
    sh = i * 3; d = ""
    for k in range(-1, 4):
        for j, (x, y) in enumerate(pat):
            X = x + k * 24 - sh
            d += (f"M{X:.1f} {y}" if (j == 0 and k == -1) else f"L{X:.1f} {y}")
    fr.append(f'<path d="{d}" fill="none" stroke="{G}" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>')
strip("pulse", 8, fr, "dead-man switch · loop")

# 3.9 pluck (8, once)
up = [0, 1, 3, 5.5, 8, 10.5, 12, 13]
fr = []
for i in range(8):
    sp = ""
    if i >= 5:
        sp = "".join(f'<circle cx="{x}" cy="{y}" r="{r}"/>' for x, y, r in ((13, 12 - (i - 5) * 2, 1.6), (35, 10 - (i - 5) * 2, 1.3), (30, 5, 1)))
    fr.append(f'<g transform="translate(24 46) scale(.78) translate(-24 -46)"><path d="{Lf}"/><path d="{Rt}"/>'
              f'<g transform="translate(0 {-up[i]/.78:.1f}) translate(24 20) scale({1-i*.02:.2f}) translate(-24 -20)"><path d="{Bd}"/></g></g>{sp}')
strip("pluck", 8, fr, "human approves · once")

# 3.10 flap (8, loop)
fr = []
for i in range(8):
    sh = i * 3; d = ""
    for k in range(-1, 4):
        x0 = k * 24 - sh
        d += f"M{x0} 34V14H{x0+12}V34H{x0+24}" if k == -1 else f"V14H{x0+12}V34H{x0+24}"
    fr.append(f'<path d="{d}" fill="none" stroke="{G}" stroke-width="3.2" stroke-linejoin="round" stroke-linecap="round"/>')
strip("flap", 8, fr, "two controllers contending · loop")

# 3.11 leaf-spinner (12, loop)
fr = []
for i in range(12):
    g = ""
    for j in range(8):
        a = (i - j) * 30
        g += f'<ellipse cx="24" cy="8" rx="2.5" ry="5.4" opacity="{max(.12,1-j*.125):.2f}" transform="rotate({a} 24 24)"/>'
    fr.append(g)
strip("leaf-spinner", 12, fr, "generic loading · loop")

# 3.12 ripple (8, loop)
fr = []
for i in range(8):
    g = '<circle cx="24" cy="24" r="3.2"/>'
    for off in (0, 4):
        k = (i + off) % 8
        g += f'<circle cx="24" cy="24" r="{4+k*2.6:.1f}" fill="none" stroke="{G}" stroke-width="2.4" stroke-opacity="{1-k/8:.2f}"/>'
    fr.append(g)
strip("ripple", 8, fr, "incident detected · loop")

# sprite meta for the atlas
meta = [("leaf-unfurl", 8, "loop"), ("steam-cup", 8, "loop"), ("ember-flame", 6, "loop"), ("gate-close", 8, "once"),
        ("tally-draw", 5, "once"), ("verify-grow", 8, "once"), ("wither-leaf", 8, "once"), ("pulse", 8, "loop"),
        ("pluck", 8, "once"), ("flap", 8, "loop"), ("leaf-spinner", 12, "loop"), ("ripple", 8, "loop")]
import json
(root / "sprites/sprites.json").write_text(json.dumps({"frame": 48, "sprites": [{"name": n, "frames": f, "play": p} for n, f, p in meta]}, indent=1))

# =====================================================================
# 4. WATERMARK ART
# =====================================================================
# 4.1 venation tile 120x160
def leaf_veins(cx, cy):
    g = f'<g transform="translate({cx} {cy})" fill="none" stroke="#000" stroke-width="1" stroke-linecap="round">'
    g += '<path d="M0 0C22 20 22 66 0 92 -22 66 -22 20 0 0Z"/><path d="M0 0V92" stroke-width="1.3"/>'
    for t in np.linspace(.14, .8, 7):
        y = 92 * t; w = 20 * math.sin(math.pi * min(.95, t * 1.08)) + 3
        g += f'<path d="M0 {y:.1f}Q{w*.55:.1f} {y-5:.1f} {w:.1f} {y-14:.1f}M0 {y:.1f}Q{-w*.55:.1f} {y-5:.1f} {-w:.1f} {y-14:.1f}" stroke-width=".8"/>'
    return g + "</g>"
v = '<svg xmlns="http://www.w3.org/2000/svg" width="120" height="160" viewBox="0 0 120 160">\n<!-- tileable leaf venation · mask-image -->\n'
for cx, cy in ((30, 6), (30, 166), (90, 86), (90, -74)):
    v += leaf_veins(cx, cy)
(root / "watermarks/venation.svg").write_text(v + "</svg>\n")

# 4.2 contour (sum of gaussians, matplotlib marching squares)
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
W, H = 560, 360
xs = np.linspace(0, W, 280); ys = np.linspace(0, H, 180); X, Y = np.meshgrid(xs, ys)
rng = np.random.default_rng(20261203)
Z = np.zeros_like(X)
for cx, cy, s, a in ((170, 150, 90, 1), (400, 210, 120, .85), (300, 70, 70, .5), (480, 60, 60, .55), (90, 290, 70, .45)):
    Z += a * np.exp(-(((X - cx) ** 2) / (2 * s ** 2) + ((Y - cy) ** 2) / (2 * (s * .8) ** 2)))
Z += .03 * np.sin(X / 23) * np.cos(Y / 31)
fig = plt.figure(); cs = plt.contour(X, Y, Z, levels=np.linspace(.08, 1.0, 16)); plt.close(fig)
paths = ""
lv = cs.levels
for li, segs in enumerate(cs.allsegs):
    for seg in segs:
        if len(seg) < 8: continue
        d = "M" + "L".join(f"{p[0]:.1f},{p[1]:.1f}" for p in seg[::2])
        major = li % 4 == 3
        paths += f'<path d="{d}" stroke-width="{1.5 if major else .8}" stroke-opacity="{.95 if major else .6}"/>'
(root / "watermarks/contour.svg").write_text(
    f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">\n<!-- topographic contour · blast radius / metastable load · mask-image, fades at the edges -->\n'
    '<defs><radialGradient id="g" cx=".5" cy=".5" r=".62"><stop offset=".55" stop-color="#fff"/><stop offset="1" stop-color="#000"/></radialGradient><mask id="m"><rect width="560" height="360" fill="url(#g)"/></mask></defs>'
    f'<g mask="url(#m)" fill="none" stroke="#000" stroke-linejoin="round">{paths}</g></svg>\n')

# 4.3 guilloche rosette + band
def hypo(R, q, d, n=900):
    r = R / (q + 1); pts = []
    for k in range(n + 1):
        t = 2 * math.pi * k / n
        x = (R - r) * math.cos(t) + d * math.cos((R - r) / r * t)
        y = (R - r) * math.sin(t) - d * math.sin((R - r) / r * t)
        pts.append((x, y))
    return "M" + "L".join(f"{180+x:.1f},{180+y:.1f}" for x, y in pts) + "Z"
ros = ""
for q, d, op in ((6, 26, .9), (6, 44, .8), (8, 38, .8), (8, 62, .7), (10, 30, .8), (10, 56, .65), (12, 40, .7)):
    ros += f'<path d="{hypo(150, q, d)}" stroke-opacity="{op}"/>'
ros += '<circle cx="180" cy="180" r="170" stroke-width="1.2"/><circle cx="180" cy="180" r="164" stroke-width=".6"/><circle cx="180" cy="180" r="22" stroke-width="1"/>'
(root / "watermarks/guilloche-rosette.svg").write_text(
    '<svg xmlns="http://www.w3.org/2000/svg" width="360" height="360" viewBox="0 0 360 360">\n<!-- guilloche rosette · hypotrochoids · closure certificate corner -->\n'
    f'<g fill="none" stroke="#000" stroke-width=".6">{ros}</g></svg>\n')
band = ""
for k in range(7):
    ph = k * math.pi / 3.5
    pts = [f"{x},{22+15*math.sin(2*math.pi*3*x/240+ph):.1f}" for x in range(0, 241, 2)]
    band += f'<path d="M{"L".join(pts)}" stroke-opacity="{.5+.07*k:.2f}"/>'
(root / "watermarks/guilloche-band.svg").write_text(
    '<svg xmlns="http://www.w3.org/2000/svg" width="240" height="44" viewBox="0 0 240 44">\n<!-- guilloche band · seamless horizontally · card edge / certificate rule -->\n'
    f'<g fill="none" stroke="#000" stroke-width=".7">{band}</g></svg>\n')

# 4.4 tea ring stain
(root / "watermarks/tea-ring.svg").write_text('''<svg xmlns="http://www.w3.org/2000/svg" width="260" height="260" viewBox="0 0 260 260">
<!-- cup-ring stain · RESOLVED surfaces · mask-image, irregular on purpose -->
<defs><filter id="f" x="-20%" y="-20%" width="140%" height="140%"><feTurbulence type="fractalNoise" baseFrequency=".03" numOctaves="3" seed="7" result="n"/><feDisplacementMap in="SourceGraphic" in2="n" scale="11"/></filter>
<linearGradient id="a" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#000" stop-opacity=".95"/><stop offset=".55" stop-color="#000" stop-opacity=".55"/><stop offset="1" stop-color="#000" stop-opacity=".9"/></linearGradient></defs>
<g filter="url(#f)" fill="none">
<circle cx="130" cy="130" r="88" stroke="url(#a)" stroke-width="7"/>
<circle cx="130" cy="130" r="81" stroke="#000" stroke-opacity=".25" stroke-width="2.5"/>
<path d="M52 150A82 82 0 0 1 130 46" stroke="#000" stroke-opacity=".5" stroke-width="3.5"/>
<circle cx="130" cy="130" r="93" stroke="#000" stroke-opacity=".3" stroke-width="1.4" stroke-dasharray="40 22 12 30"/>
<circle cx="130" cy="130" r="86" fill="#000" fill-opacity=".05" stroke="none"/>
</g>
<g fill="#000" filter="url(#f)"><circle cx="228" cy="62" r="3.2" fill-opacity=".7"/><circle cx="236" cy="75" r="1.7" fill-opacity=".6"/><circle cx="26" cy="196" r="2.4" fill-opacity=".6"/><circle cx="104" cy="236" r="1.5" fill-opacity=".6"/></g>
</svg>
''')

# 4.5 paper grain
(root / "watermarks/grain.svg").write_text('''<svg xmlns="http://www.w3.org/2000/svg" width="180" height="180" viewBox="0 0 180 180">
<!-- paper grain · overlay with blend mode · seamless -->
<filter id="n" x="0" y="0" width="100%" height="100%"><feTurbulence type="fractalNoise" baseFrequency=".85" numOctaves="2" seed="3" stitchTiles="stitch"/><feColorMatrix type="matrix" values="0 0 0 0 0  0 0 0 0 0  0 0 0 0 0  0 0 0 1.6 -.55"/></filter>
<rect width="180" height="180" filter="url(#n)"/></svg>
''')

# 4.6 flatline (dead-man) tile
(root / "watermarks/flatline.svg").write_text('''<svg xmlns="http://www.w3.org/2000/svg" width="240" height="64" viewBox="0 0 240 64">
<!-- flatline · no pulse · monitored service down -->
<g fill="none" stroke="#000" stroke-width="1.6" stroke-linecap="round"><path d="M0 32H240" stroke-dasharray="14 7"/><path d="M118 26l8 12M126 26l-8 12" stroke-width="1.8"/></g></svg>
''')

# 4.7 more stencil stamps
labels = {
    "revert-pr": ("REVERT PR", G, "git-native · needs approval"),
    "human-hold": ("HUMAN HOLD", "#E3A44A", "changed under 30 min ago"),
    "injection": ("INJECTION FLAGGED", "#E5806E", "treated as data only"),
    "halted": ("AGENT HALTED", "#E3A44A", "all incidents at L0"),
    "dry-run": ("DRY RUN", "#A9BAB1", "no side effect"),
    "replay": ("FIXTURE REPLAY", G, "seed-driven · not live"),
}
for key, (word, col, sub) in labels.items():
    w = int(max(64 + len(word) * 17, len(sub) * 7 + 56))
    bars = "".join(f'<rect x="{x}" y="0" width="2" height="80" fill="#000"/>' for x in range(40, w - 20, 34))
    (root / f"watermarks/stamp-{key}.svg").write_text(f'''<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="80" viewBox="0 0 {w} 80">
<!-- DuiPata tea-chest stencil · {word} -->
<defs><mask id="m"><rect width="{w}" height="80" fill="#fff"/>{bars}</mask></defs>
<g fill="none" stroke="{col}" transform="rotate(-4 {w/2} 40)">
 <rect x="6" y="10" width="{w-12}" height="60" rx="2" stroke-width="2.4"/>
 <rect x="11" y="15" width="{w-22}" height="50" rx="1" stroke-width="1" stroke-dasharray="3 3"/>
 <g mask="url(#m)" fill="{col}" stroke="none" font-family="'JetBrains Mono',ui-monospace,monospace"><text x="{w/2}" y="48" text-anchor="middle" font-size="24" font-weight="600" letter-spacing="3">{word}</text></g>
 <text x="{w/2}" y="61" text-anchor="middle" fill="{col}" stroke="none" font-family="'JetBrains Mono',monospace" font-size="9" letter-spacing="1.5">{sub.upper()}</text>
 <text x="20" y="25" fill="{col}" stroke="none" font-family="'JetBrains Mono',monospace" font-size="8" letter-spacing="1">DUIPATA ESTATE</text>
 <text x="{w-20}" y="25" text-anchor="end" fill="{col}" stroke="none" font-family="'JetBrains Mono',monospace" font-size="8" letter-spacing="1">§14D</text>
</g></svg>
''')
print("assets ok")
