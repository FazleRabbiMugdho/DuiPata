import pathlib, re, urllib.parse, base64, sys
r = pathlib.Path(sys.argv[1])
def raw(p): return r.joinpath(p).read_text()
def uri(p): return 'url("data:image/svg+xml,' + urllib.parse.quote(raw(p).replace('"',"'")) + '")'
def b64(p): return "data:image/svg+xml;base64," + base64.b64encode(r.joinpath(p).read_bytes()).decode()
css = "\n".join(raw(f"css/{f}.css") for f in ["tokens","motion","motion-extra","components","components-extra","sprites","watermarks","estate","showcase"])
css = re.sub(r'url\("\.\./((?:sprites|watermarks)/[\w.-]+\.svg)"\)', lambda m: uri(m.group(1)), css)
css += f"\n:root{{--unfurl:{uri('sprites/leaf-unfurl.svg')};--terrace:{uri('watermarks/terrace.svg')};}}\n"
sprite = "".join(raw(f) for f in ["icons/icons.svg","icons/icons-more.svg","icons/glyphs.svg"])
sprite = re.sub(r'<\?xml.*?\?>','',sprite)
js = "\n".join(raw(f"js/{f}.js") for f in ["dp","dp-extra","showcase"])
pages = [("01-fonts","Fonts"),("02-motion","Motion"),("03-icons","Icons"),("04-cards","Cards"),("05-cards-more","Cards 2"),("06-watermarks","Watermarks"),("07-sprites","Sprites"),("08-estate-cards","Estate")]
src = raw("showcase.src.html")
header = re.search(r'<header class="sc-top">.*?</header>', src, re.S).group(0)
header = header.replace('<b>DuiPata</b><span lang="bn">দুই পাতা</span>', '<b class="dp-wordmark"><i>Dui</i><i>Pata</i></b><span class="dp-wordmark" lang="bn" style="font-size:15px"><i>দুই</i> <i>পাতা</i></span>')
GROUND = {"00-hub":("terrace","estate terrace"),"01-fonts":("type","type-specimen guides"),"02-motion":("timing","millisecond ruler + easing"),"03-icons":("keyline","icon keyline grid"),"04-cards":("ledger","ledger paper"),"05-cards-more":("venation","leaf venation"),"06-watermarks":("register","print registration marks"),"07-sprites":("frames","film-strip frames"),"08-estate-cards":("chit","perforated chit")}
out = r/"preview"; out.mkdir(exist_ok=True)
for f in out.glob("*.html"): f.unlink()
def page(fn, title, theme):
    body = raw(f"pages/{fn}.html")
    body = re.sub(r'src="\.\./((?:watermarks|sprites)/[\w.-]+\.svg)"', lambda m: f'src="{b64(m.group(1))}"', body)
    scripts = re.findall(r'<script>(.*?)</script>', body, re.S); body = re.sub(r'<script>.*?</script>', '', body, flags=re.S)
    suffix = "-light" if theme=="light" else ""
    nav = f'<nav class="sc-nav"><a href="index{suffix}.html">Hub</a>' + "".join(f'<a href="{f}{suffix}.html"{" aria-current=page" if f==fn else ""}>{t}</a>' for f,t in pages) + \
          f'<a class="sc-nav__theme" href="{"index" if fn=="00-hub" else fn}{"" if theme=="light" else "-light"}.html">{"Dark" if theme=="light" else "Light"} version</a></nav>'
    return f'''<!doctype html>
<html lang="en" data-theme="{theme}" data-agent="live"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>DuiPata · {title}</title><style>{css}</style></head>
<body data-ground="{GROUND[fn][0]}">
{sprite}
<div class="dp-wm-halt" aria-hidden="true"></div>
{header}
<main class="sc-wrap">{nav}
{body}
<footer class="dp-folio"><span class="dp-wordmark"><i>Dui</i><i>Pata</i></span><span>{title}</span><span>ground · <b>{GROUND[fn][1]}</b></span><span>tier GROUND · ≤ 7% ink</span><span>{"light" if theme=="light" else "dark"}</span></footer></main>
<div class="sc-toast" id="toast"></div>
<script>
{js}
</script><script>
{chr(10).join(scripts)}
</script></body></html>'''
for th in ("dark","light"):
    (out/f"index{'-light' if th=='light' else ''}.html").write_text(page("00-hub","Hub",th).replace('<nav class="sc-nav">','<nav class="sc-nav" hidden>',1) if False else page("00-hub","Hub",th))
for fn,t in pages:
    for th in ("dark","light"):
        (out/f"{fn}{'-light' if th=='light' else ''}.html").write_text(page(fn,t,th))
print("built", len(list(out.glob('*.html'))))
