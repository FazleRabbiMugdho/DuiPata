# DuiPata design kit v2
Open `index.html` (hub) or `preview/index.html`. Each of 7 pages has a dark and a `-light` version.
- css/: tokens, motion, motion-extra, components, components-extra, sprites, watermarks, showcase
- js/: dp.js (hold-to-approve, kill switch, replay watermark), dp-extra.js (dpSigil, dpSeal, dpTextWatermark, dpOdometer, dpFlapWord, dpCup, dpLeafFall, dpInk)
- icons/: icons.svg (50), icons-more.svg (59), glyphs.svg (8 duotone)
- sprites/: 12 frame strips (48px frames) + sprites.json; use `.dp-sp.dp-sp--name`
- watermarks/: 16 SVG designs + stamps. Tier ink budgets: ground 7%, surface 9%, state 14%, record 20%, label 100%. Host needs `position:relative; isolation:isolate`.
- Fonts load from Google Fonts; self-host before the demo. `--dp-speed` slows all motion. tools/ not included.
- Rebuild previews: `python3 tools/build2.py .` (needs pages/ fragments).

## v3 additions
- Two-voice text: `.dp-w-m` (machine, green), `.dp-w-h` (human, amber), `.dp-w-d` (refusal), `.dp-w-u` (unknown, hatch), `.dp-wordmark` with `<i>Dui</i><i>Pata</i>` (Dui green, Pata amber; Bangla দুই / পাতা likewise).
- One ground per route via `<body data-ground="terrace|ledger|venation|keyline|timing|type|register|frames|chit">` (css/estate.css has the route table). Component-level watermarks layer on top; max three tiers per surface.
- Estate sprites: `.dp-sp--sardar|basket|scales|handoff|shears|daybook|hold|bell|lever`.
- Estate cards (css/estate.css): `.dp-slip` weighment slip, `.dp-chest` tea-chest label, `.dp-pass` gate pass, `.dp-muster` muster roll, `.dp-blocks`/`.dp-hex` garden blocks.
- Regenerate assets: `python3 tools/gen_assets3.py .`
