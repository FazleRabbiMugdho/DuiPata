import math, pathlib, sys
root = pathlib.Path(sys.argv[1])
(root/"sprites").mkdir(exist_ok=True); (root/"watermarks").mkdir(exist_ok=True)

# ---------- leaf-unfurl frame sprite: 8 frames x 48px ----------
L = "M22.8 42.4C12.6 40.8 6.8 31.2 9.2 17.2c9 2.4 14.8 10.8 13.6 25.2Z"
R = "M25.2 42.4c10.2-1.6 16-11.2 13.6-25.2-9 2.4-14.8 10.8-13.6 25.2Z"
B = "M24 4.8c4.2 4 5.2 10 0 15.2-5.2-5.2-4.2-11.2 0-15.2Z"
frames = []
for i in range(8):
    t = i/7
    e = 1-(1-t)**3                      # ease-out
    s = 0.38 + 0.62*e                   # leaf scale
    rot = 32*(1-e)                      # folded toward centre -> open
    bs = 0.55 + 0.45*min(1, t*1.6)      # bud grows first
    g = f'<g transform="translate({i*48} 0)">' \
        f'<g transform="translate(24 42) scale({s:.3f}) translate(-24 -42)">' \
        f'<path transform="rotate({rot:.2f} 24 42)" d="{L}"/>' \
        f'<path transform="rotate({-rot:.2f} 24 42)" d="{R}"/></g>' \
        f'<g transform="translate(24 20) scale({bs:.3f}) translate(-24 -20)"><path d="{B}"/></g></g>'
    frames.append(g)
(root/"sprites/leaf-unfurl.svg").write_text(
  '<svg xmlns="http://www.w3.org/2000/svg" width="384" height="48" viewBox="0 0 384 48" fill="#6FBF8E">\n'
  '<!-- 8-frame strip, 48x48 each. Used as a CSS mask so it takes any colour: see motion.css .dp-sprite-unfurl -->\n'
  + "\n".join(frames) + "\n</svg>\n")

# ---------- terrace watermark: Sylhet tea-garden hill rows as contours ----------
W, H, N = 480, 240, 8
paths, dots = [], []
for i in range(N):
    base = 15 + i*30
    ph = 0.9*math.sin(2*math.pi*i/N)
    pts = []
    for x in range(0, W+1, 8):
        y = base + 7*math.sin(2*math.pi*x/W + ph) + 3*math.sin(2*math.pi*2*x/W + 2*ph)
        pts.append((x, y))
    d = "M" + " L".join(f"{x},{y:.1f}" for x,y in pts)
    paths.append(f'<path d="{d}"/>')
    for x in range(12 + (i%2)*14, W, 28):    # tea bushes sit on the row
        y = base + 7*math.sin(2*math.pi*x/W + ph) + 3*math.sin(2*math.pi*2*x/W + 2*ph) - 3.2
        dots.append(f'<ellipse cx="{x}" cy="{y:.1f}" rx="4.2" ry="2.6"/>')
(root/"watermarks/terrace.svg").write_text(
  f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">\n'
  '<!-- tileable; use as mask-image so it inherits the dp-watermark colour -->\n'
  f'<g fill="none" stroke="#000" stroke-width="1">{"".join(paths)}</g>\n'
  f'<g fill="#000">{"".join(dots)}</g>\n</svg>\n')

# ---------- tea-chest stencil stamps for 14D evidence labels ----------
labels = {
 "implemented": ("IMPLEMENTED", "#6FBF8E", "runs in this build"),
 "simulated":   ("SIMULATED",   "#E3A44A", "demo action · no real cluster"),
 "measured":    ("MEASURED",    "#6FBF8E", "numbers from a recorded run"),
 "proposed":    ("PROPOSED",    "#A9BAB1", "designed · not built"),
 "unattributed":("UNATTRIBUTED","#E5806E", "evidence does not support a cause"),
 "read-only":   ("READ-ONLY",   "#E5806E", "degraded mode · no actions"),
}
for key,(word,col,sub) in labels.items():
    w = int(max(64 + len(word)*17, len(sub)*7 + 56))
    bars = "".join(f'<rect x="{x}" y="0" width="2" height="80" fill="#000"/>' for x in range(40, w-20, 34))
    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="80" viewBox="0 0 {w} 80">
<!-- DuiPata tea-chest stencil · Section 14D evidence label · {word} -->
<defs><mask id="m"><rect width="{w}" height="80" fill="#fff"/>{bars}</mask></defs>
<g fill="none" stroke="{col}" transform="rotate(-4 {w/2} 40)">
 <rect x="6" y="10" width="{w-12}" height="60" rx="2" stroke-width="2.4"/>
 <rect x="11" y="15" width="{w-22}" height="50" rx="1" stroke-width="1" stroke-dasharray="3 3"/>
 <g mask="url(#m)" fill="{col}" stroke="none" font-family="'JetBrains Mono',ui-monospace,monospace">
  <text x="{w/2}" y="48" text-anchor="middle" font-size="24" font-weight="600" letter-spacing="3">{word}</text>
 </g>
 <text x="{w/2}" y="61" text-anchor="middle" fill="{col}" stroke="none" font-family="'JetBrains Mono',monospace" font-size="9" letter-spacing="1.5">{sub.upper()}</text>
 <text x="20" y="25" fill="{col}" stroke="none" font-family="'JetBrains Mono',monospace" font-size="8" letter-spacing="1">DUIPATA ESTATE</text>
 <text x="{w-20}" y="25" text-anchor="end" fill="{col}" stroke="none" font-family="'JetBrains Mono',monospace" font-size="8" letter-spacing="1">§14D</text>
</g></svg>
'''
    (root/f"watermarks/stamp-{key}.svg").write_text(svg)

# ---------- replay ribbon (fixture replay seed) ----------
(root/"watermarks/replay.svg").write_text('''<svg xmlns="http://www.w3.org/2000/svg" width="360" height="160" viewBox="0 0 360 160">
<!-- tile; JS helper dpReplayWatermark() rebuilds it with the live seed -->
<g transform="rotate(-18 180 80)" font-family="'JetBrains Mono',monospace" font-size="12" letter-spacing="2" fill="#000">
 <text x="10" y="60">FIXTURE REPLAY · SEED 20261203</text>
 <text x="-80" y="130">NOT LIVE TRAFFIC · BST +06:00</text>
</g></svg>
''')
print("ok")
