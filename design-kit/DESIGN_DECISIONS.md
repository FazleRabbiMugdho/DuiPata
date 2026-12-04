# DuiPata design decisions

Picks: **F6 Public Record** (fonts) and **P1 Night Estate** (palette), on the v3 estate kit in `duipata-design/`.

## What was analysed
`duipata-design/` is a second, richer kit: 109 line icons + 8 duotone stage glyphs, 21 frame sprites, 16 watermarks plus stamps, estate cards (weighment slip, tea-chest label, gate pass, muster roll), two-voice text, per-route grounds.
It used IBM Plex and Newsreader, and its own `--dp-*` tokens.

## Decisions
| Topic | Decision | Why |
|---|---|---|
| Fonts | F6 only: Public Sans (UI and verdicts), Noto Sans Bengali, JetBrains Mono (data). Newsreader and Plex removed from tokens, JS stamps, generators and the fonts page. | Your pick. Public Sans at 600-700 with tabular figures replaces the serif for verdicts and big numbers. |
| Palette | P1 tokens are the single source (`09-tokens.css`). The kit's `--dp-*` names are an alias layer re-declared in every `[data-theme]` scope, so a theme wrapper re-resolves them. | One palette; theming flows through; no second set of hex values to drift. |
| Two voices | Green = machine, amber = human, red = refusal, hatched = unknown. Used for headlines and sentences (`TwoVoice`, `Voice`) and the wordmark (Dui green, Pata amber). | Colour says who spoke. It is never decoration, so no single-accented-word headlines. |
| Amber | Amber now means "a human act or human-owned element". Only Approve and Kill switch are filled amber. `--src-human` follows the human voice (amber), not green. | Resolves the clash between "amber reserved for two actions" and "amber is the human". |
| Multicolour | Severity, state, evidence label and decision source each keep their own token family (both themes, AA). Decision source also differs by outline style and glyph, never colour alone. | A readable multi-colour system with meaning per family. |
| Icons | The v3 domain icon sprite is used (`KitIcon name="dp-court"`), not the older I1-I32. | Domain-specific, 109 icons, duotone stage glyphs. lucide is for chrome only. |
| shadcn "accent" | Maps to `--surface-2` (a hover surface). Amber is exposed as `human`. | shadcn's accent would otherwise flood menus with amber. |

## Kit issues found and fixed in the app
- `dl > div > i/span` in the weighment slip fails axe `definition-list`: the app renders it as a list with classed spans.
- Alias tokens declared only on `:root` stayed on the dark values inside a light-theme wrapper (stale `var()`); re-declared per `[data-theme]`.
- Hub copy still said CHA-BAGAN OPS AI; fonts page said "0.07%" where the statement figure is 0.7%.
- `duipata-design/assets/` and `preview/` are generated builds of the same pages (25 MB). `assets/` is stale (still shows Plex). Safe to delete; rebuild previews with `PYTHONUTF8=1 python tools/build2.py .`.

## Not decided here
Bangla copy is optional (fonts and `:lang(bn)` are ready). Sprites are available but only used on `/design` in Wave 0.
