"""DuiPata kit v3: estate sprites (project-specific) + per-page ground watermarks."""
import math, pathlib, sys, json
root = pathlib.Path(sys.argv[1]); G = "#6FBF8E"
ease = lambda t: 1 - (1 - t) ** 3
import re
def dedupe(t):
    def fix(m):
        tag = m.group(0)
        for a in ("stroke-width", "stroke-opacity"):
            xs = re.findall(a + r'="[^"]*"', tag)
            if len(xs) > 1: tag = tag.replace(xs[0] + " ", "", 1)
        return tag
    return re.sub(r"<[^>]*>", fix, t)
def strip(name, n, frames, note):
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{48*n}" height="48" viewBox="0 0 {48*n} 48" fill="{G}">', f'<!-- {name}: {n} frames x 48px - {note} - CSS mask, see css/sprites.css -->']
    out.append("<defs>" + "".join(f'<clipPath id="c{i}"><rect x="{i*48}" y="0" width="48" height="48"/></clipPath>' for i in range(n)) + "</defs>")
    for i, b in enumerate(frames): out.append(f'<g clip-path="url(#c{i})"><g transform="translate({i*48} 0)">{b}</g></g>')
    out.append("</svg>"); (root/f"sprites/{name}.svg").write_text(dedupe("\n".join(out))+"\n")
S = f'fill="none" stroke="{G}" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"'
# logo parts, 24-space
L24 = "M11.4 21.2C6.3 20.4 3.4 15.6 4.6 8.6c4.5 1.2 7.4 5.4 6.8 12.6Z"; R24 = "M12.6 21.2c5.1-.8 8-5.6 6.8-12.6-4.5 1.2-7.4 5.4-6.8 12.6Z"; B24 = "M12 2.4c2.1 2 2.6 5 0 7.6-2.6-2.6-2.1-5.6 0-7.6Z"
# 1 sardar-wake: the logo wakes. leaves open, bud lights
fr = []
for i in range(8):
    t = i / 7; e = ease(t); rot = 62 * (1 - e); bs = .15 + .85 * min(1, t * 1.5) + (.16 if i == 6 else 0)
    fr.append(f'<g transform="scale(2)"><path transform="rotate({rot:.1f} 12 21.2)" d="{L24}"/><path transform="rotate({-rot:.1f} 12 21.2)" d="{R24}"/><path transform="translate(12 10) scale({bs:.3f}) translate(-12 -10)" d="{B24}"/></g>')
strip("sardar-wake", 8, fr, "the DuiPata mark wakes: leaves open, bud lights. top 42% is the bud")
# 2 basket-fill: collect
fr = []
for i in range(8):
    leaves = ""
    for k in range(i + 1):
        x = 13 + (k * 7) % 23; y = 25 - (k // 3) * 4.2 - (k % 2) * 1.5; r = -40 + (k * 37) % 80
        leaves += f'<path transform="translate({x} {y}) rotate({r})" d="M0 -4C3 -2 3 2 0 4-3 2-3-2 0-4Z"/>'
    fr.append(f'<path {S} d="M7 26H41L36 43H12Z"/><path {S} stroke-width="1.8" d="M10 32H38M12 38H36M18 27l1.5 15M24 27v16M30 27l-1.5 15"/>' + leaves)
strip("basket-fill", 8, fr, "Collect: a plucker's basket fills as evidence arrives")
# 3 scale-weigh: court
fr = []
for a in (0, -3, -9, -14, -10, -13, -12, -12.5):
    r = math.radians(a); c, s = math.cos(r), math.sin(r); L = 17
    lx, ly = 24 - L*c, 14 - L*s; rx, ry = 24 + L*c, 14 + L*s
    pan = lambda x, y: f'<path {S} stroke-width="1.7" d="M{x:.1f} {y:.1f}L{x-6:.1f} {y+10:.1f}M{x:.1f} {y:.1f}L{x+6:.1f} {y+10:.1f}"/><path d="M{x-8:.1f} {y+10:.1f}H{x+8:.1f}a8 4.5 0 0 1-16 0Z"/>'
    fr.append(f'<path {S} d="M24 14V41M17 42H31"/><path {S} d="M{lx:.1f} {ly:.1f}L{rx:.1f} {ry:.1f}"/><circle cx="24" cy="14" r="2.6"/>' + pan(lx, ly) + pan(rx, ry))
strip("scale-weigh", 8, fr, "hypothesis court: evidence weighs a claim; once")
# 4 hands-pass: agent bowl -> human cup
fr = []
for i in range(8):
    t = i / 7; x = 12 + 24 * ease(t); y = 31 - 22 * 4 * t * (1 - t) * 1.0
    tok = f'<path transform="translate({x:.1f} {y:.1f}) scale(.62) rotate({-45 + 45*t:.0f})" d="M0 -8C4 -4 5 2 0 8-5 2-4-4 0-8Z"/>'
    fr.append(f'<path {S} d="M3 31a8 8 0 0 0 16 0"/><path {S} d="M29 31a8 8 0 0 0 16 0M45 31v-4M29 31v-4"/>' + tok)
strip("hands-pass", 8, fr, "handoff: a bud moves from the agent's bowl to a person's cupped hand; once")
# 5 shears-snip
fr = []
for i, a in enumerate((30, 24, 17, 10, 4, 0, 0, 0)):
    blade = lambda sg: f'<g transform="rotate({sg*a} 24 28)"><path d="M24 28L20.6 4 27.4 4Z"/><path {S} stroke-width="2.2" d="M24 28V36"/><circle {S} stroke-width="2.2" cx="24" cy="40" r="4"/></g>'
    top = f'<path {S} stroke-width="2.4" d="M24 2V12"/>' if i < 5 else f'<g transform="translate({(i-4)*2.2} {-(i-4)*1.2}) rotate({(i-4)*14} 24 8)"><path {S} stroke-width="2.4" d="M24 2V10"/></g><path {S} stroke-width="2.4" d="M24 14V16"/>'
    fr.append(blade(1) + blade(-1) + top)
strip("shears-snip", 8, fr, "Remediate: pruning shears close on the stem; once")
# 6 daybook-write
fr = []
for i in range(8):
    ln = ""
    for k in range(i):
        x0, x1 = (12, 21) if k < 4 else (27, 36); y = 14 + (k % 4) * 7
        ln += f'<path {S} stroke-width="2" d="M{x0} {y}H{x1 if k != i-1 or i == 8 else x0 + (x1-x0)*.7}"/>'
    fr.append(f'<path {S} d="M6 7H42V42H6Z"/><path {S} d="M24 7V42"/>' + ln)
strip("daybook-write", 8, fr, "audit: entries are written line by line into the day-book; once")
# 7 hold-dial
fr = []
for i in range(8):
    f = (i + 1) / 8; a = -math.pi/2 + 2*math.pi*f; x = 24 + 15*math.cos(a); y = 28 + 15*math.sin(a); big = 1 if f > .5 else 0
    arc = f'<path {S} stroke-width="4" d="M24 13A15 15 0 {big} 1 {x:.2f} {y:.2f}"/>' if f < 1 else f'<circle {S} stroke-width="4" cx="24" cy="28" r="15"/>'
    bud = f'<path transform="translate(24 6) scale({.4 + .6*(i/7):.2f}) translate(-12 -6)" d="{B24}"/>'
    fr.append(f'<circle {S} stroke-width="1.4" stroke-opacity=".5" cx="24" cy="28" r="15"/>' + arc + bud)
strip("hold-dial", 8, fr, "30-minute human hold fills; the bud grows at the top; once")
# 8 bell-ring
fr = []
for i, a in enumerate((0, 14, -14, 10, -10, 6, -6, 0)):
    arcs = f'<path {S} stroke-width="1.8" d="M5 20q-3 6 0 12M43 20q3 6 0 12"/>' if i in (1, 2, 3) else ""
    fr.append(f'<g transform="rotate({a} 24 6)"><path d="M24 8C15 8 15 18 14 28L10 34H38L34 28C33 18 33 8 24 8Z"/><circle cx="{24 + a*.18:.1f}" cy="40" r="3.2"/></g>' + arcs)
strip("bell-ring", 8, fr, "alert fired; loop")
# 9 kill-lever: cover lifts, button pressed
fr = []
for i, (cv, dy) in enumerate(((0, 0), (25, 0), (55, 0), (90, 0), (115, 0), (115, 0), (115, 2.2), (115, 2.2))):
    cover = f'<g transform="rotate({-cv} 9 26)"><rect x="9" y="23" width="30" height="5" rx="2"/></g>'
    btn = f'<circle cx="24" cy="{33+dy}" r="7.6"/>' if i >= 4 else f'<circle {S} stroke-width="2" cx="24" cy="{33+dy}" r="7.6"/>'
    fr.append(f'<path {S} d="M6 42H42M10 42V36M38 42V36"/>' + btn + cover + (f'<path {S} stroke-width="1.8" d="M24 6V12M12 10l3 4M36 10l-3 4"/>' if i >= 6 else ""))
strip("kill-lever", 8, fr, "the covered kill switch: lift, press; once")
js = json.loads((root/"sprites/sprites.json").read_text()); have = {s["name"] for s in js["sprites"]}
for n, f, p in [("sardar-wake",8,"once"),("basket-fill",8,"once"),("scale-weigh",8,"once"),("hands-pass",8,"once"),("shears-snip",8,"once"),("daybook-write",8,"once"),("hold-dial",8,"once"),("bell-ring",8,"loop"),("kill-lever",8,"once")]:
    if n not in have: js["sprites"].append({"name": n, "frames": f, "play": p, "set": "estate"})
(root/"sprites/sprites.json").write_text(json.dumps(js, indent=1))
# ---------------- ground watermarks (one per page type) ----------------
def tile(name, w, h, body, note):
    (root/f"watermarks/{name}.svg").write_text(f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" fill="none" stroke="{G}" stroke-width="1"><!-- ground: {note} -->{body}</svg>\n')
# type specimen: ascender / cap / x-height / baseline / descender guides, with registration crosses
b = ""; 
for k, (y, dash) in enumerate(((20, "2 5"), (44, "1 0"), (70, "2 5"), (106, "1 0"), (130, "2 5"))): b += f'<path d="M0 {y}H260" stroke-dasharray="{dash}" stroke-opacity="{1 if k==3 else .6}"/>'
b += '<path d="M8 0V150M252 0V150" stroke-opacity=".35"/><path d="M130 100v12M124 106h12" stroke-opacity=".8"/>'
tile("ground-type", 260, 150, b, "fonts: ascender, cap, x-height, baseline, descender guides")
# timing ruler with easing curve
b = "".join(f'<path d="M{x} 0v{14 if x % 100 == 0 else 7}"/>' for x in range(0, 400, 20)) + '<path d="M0 84C60 84 90 14 150 14S250 14 400 14" stroke-opacity=".7" stroke-dasharray="1 0"/><path d="M0 84H400M0 14H400" stroke-opacity=".25" stroke-dasharray="2 6"/>'
b += "".join(f'<circle cx="{x}" cy="{y}" r="2.4" fill="{G}" stroke="none"/>' for x, y in ((0, 84), (150, 14), (400, 14)))
tile("ground-timing", 400, 100, b, "motion: millisecond ruler and an easing curve")
# icon construction keylines
b = "".join(f'<path d="M{x} 0V96M0 {x}H96" stroke-opacity=".35"/>' for x in range(0, 97, 12)) + '<circle cx="48" cy="48" r="36" stroke-opacity=".9"/><rect x="18" y="18" width="60" height="60" stroke-opacity=".9"/><rect x="12" y="12" width="72" height="72" stroke-dasharray="3 3"/><path d="M0 0L96 96M96 0L0 96" stroke-opacity=".4"/>'
tile("ground-keyline", 96, 96, b, "icons: construction keyline grid, 24px at 4x")
# print registration marks
b = ''.join(f'<g transform="translate({x} {y})"><circle r="9"/><circle r="3" fill="{G}" stroke="none"/><path d="M-16 0H-5M5 0H16M0 -16V-5M0 5V16"/></g>' for x, y in ((0, 0), (220, 0), (0, 220), (220, 220), (110, 110)))
b += '<path d="M110 0v14M110 206v14M0 110h14M206 110h14" stroke-opacity=".6"/>'
tile("ground-register", 220, 220, b, "watermarks: print registration marks")
# film frames
b = "".join(f'<rect x="{x+4}" y="14" width="40" height="40" rx="3" stroke-opacity=".8"/><path d="M{x} 0v72" stroke-dasharray="2 4" stroke-opacity=".5"/>' for x in range(0, 288, 48)) + "".join(f'<rect x="{x+18}" y="3" width="12" height="5" rx="1.5" fill="{G}" stroke="none"/><rect x="{x+18}" y="64" width="12" height="5" rx="1.5" fill="{G}" stroke="none"/>' for x in range(0, 288, 48))
tile("ground-frames", 288, 72, b, "sprites: film strip, one 48px frame per cell")
# estate chit: perforations and chest stencil corners
b = '<path d="M0 40H160M0 120H160M40 0V160M120 0V160" stroke-dasharray="1 6" stroke-linecap="round" stroke-width="2.4"/>' + f'<path d="M80 62C86 70 86 82 80 90 74 82 74 70 80 62Z" fill="{G}" stroke="none" opacity=".8"/><path d="M0 0l12 0M0 0l0 12M160 160l-12 0M160 160l0 -12" stroke-width="2"/>'
tile("ground-chit", 160, 160, b, "estate cards: perforation lines and a single leaf, like a chest chit")
print("ok")
