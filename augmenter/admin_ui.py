"""Веб-морда аугментера: одна страница без данных и без токена внутри.

Токен (ADMIN_TOKEN) вводится на ней, живёт только в браузере (sessionStorage или,
с «запомнить», localStorage) и уходит в /admin/* заголовком Authorization. Всё
выводится через textContent (никакого innerHTML с данными), внешних скриптов,
шрифтов и картинок нет — CSP страницы (app.py) их и не пустит.
"""

import os
import re
import urllib.parse

# Название в шапке, на входе и во вкладке. Меняется BRAND_NAME в .env (буквы, цифры,
# пробел, точка, дефис — чтобы не ломать HTML и JS страницы).
BRAND = os.getenv("BRAND_NAME", "").strip()
if not re.fullmatch(r"[\w .-]{1,40}", BRAND):
    BRAND = "Supwave"

# Логотип — снежный барс (свой рисунок, 128×128). Градиент меха — два цвета stop-color.
_LOGO = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128" aria-hidden="true" focusable="false">
<defs>
<linearGradient id="fur" gradientUnits="userSpaceOnUse" x1="0" y1="16" x2="0" y2="112">
<stop offset="0" stop-color="#1b57c9"/>
<stop offset="1" stop-color="#46c4ef"/>
</linearGradient>
</defs>
<path fill="url(#fur)" d="M19 54 Q14 26 26 19 Q34 15 54 33 Z"/>
<path fill="url(#fur)" d="M109 54 Q114 26 102 19 Q94 15 74 33 Z"/>
<path fill="#0e3a82" fill-opacity=".3" d="M24 46 Q22 30 29 26 Q34 24 44 34 Z"/>
<path fill="#0e3a82" fill-opacity=".3" d="M104 46 Q106 30 99 26 Q94 24 84 34 Z"/>
<path fill="url(#fur)" d="M64 28 C86 28 101 36 105 52 C108 63 111 71 115.5 79.5 C112 82 110.5 85 109 89 C101 104 83 110 64 110 C45 110 27 104 19 89 C17.5 85 16 82 12.5 79.5 C17 71 20 63 23 52 C27 36 42 28 64 28 Z"/>
<g fill="#0e3a82" fill-opacity=".32">
<circle cx="64" cy="38" r="3"/><circle cx="56" cy="43.5" r="2.4"/><circle cx="72" cy="43.5" r="2.4"/>
<circle cx="64" cy="48" r="1.9"/><circle cx="49" cy="37" r="1.8"/><circle cx="79" cy="37" r="1.8"/>
</g>
<g fill="none" stroke="#0e3a82" stroke-opacity=".32" stroke-width="2.3" stroke-linecap="round">
<circle cx="26" cy="74" r="4.4" stroke-dasharray="20 8"/>
<circle cx="102" cy="74" r="4.4" stroke-dasharray="20 8" transform="rotate(180 102 74)"/>
<circle cx="32" cy="90" r="3" stroke-dasharray="13 6"/>
<circle cx="96" cy="90" r="3" stroke-dasharray="13 6" transform="rotate(180 96 90)"/>
</g>
<ellipse cx="45" cy="63" rx="12.5" ry="10.5" fill="#fff" transform="rotate(16 45 63)"/>
<ellipse cx="83" cy="63" rx="12.5" ry="10.5" fill="#fff" transform="rotate(-16 83 63)"/>
<ellipse cx="46" cy="63.5" rx="4.8" ry="7.6" fill="#0b2e6b"/>
<ellipse cx="82" cy="63.5" rx="4.8" ry="7.6" fill="#0b2e6b"/>
<circle cx="44.6" cy="60" r="1.7" fill="#fff"/><circle cx="80.6" cy="60" r="1.7" fill="#fff"/>
<circle cx="57" cy="90" r="8.6" fill="#eaf8ff"/>
<circle cx="71" cy="90" r="8.6" fill="#eaf8ff"/>
<path fill="#0b2e6b" d="M58 82 C60.5 80.4 67.5 80.4 70 82 C69 85.4 66.4 87.8 64 88.2 C61.6 87.8 59 85.4 58 82 Z"/>
<path fill="none" stroke="#0b2e6b" stroke-width="1.6" stroke-linecap="round" d="M64 88.2 V91 M64 91 Q61.2 94 58.4 92.2 M64 91 Q66.8 94 69.6 92.2"/>
<g fill="#0b2e6b" fill-opacity=".45">
<circle cx="52.5" cy="89" r="1"/><circle cx="55" cy="93.2" r="1"/><circle cx="51.2" cy="93.6" r="1"/>
<circle cx="75.5" cy="89" r="1"/><circle cx="73" cy="93.2" r="1"/><circle cx="76.8" cy="93.6" r="1"/>
</g>
</svg>"""


def logo(uid: str) -> str:
    """Свой id градиента у каждой копии: Chrome не рисует градиент, объявленный в
    скрытой (display:none) копии, а экран входа после входа как раз скрыт."""
    return _LOGO.replace('"fur"', f'"sw-{uid}"').replace("#fur)", f"#sw-{uid})")

_PAGE = r"""<!doctype html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow">
<link rel="icon" href="data:image/svg+xml,{{FAVICON}}">
<title>{{BRAND}}</title>
<style>
:root {
  color-scheme: light;
  --page: #f9f9f7; --surface: #fcfcfb; --ink: #0b0b0b; --ink-2: #52514e; --muted: #898781;
  --hair: #e1e0d9; --border: rgba(11,11,11,0.10); --accent: #2a78d6; --on-accent: #ffffff;
  --good: #0ca30c; --warning: #fab219; --serious: #ec835a; --critical: #d03b3b;
  --wash: rgba(11,11,11,0.04);
  /* цвета столбцов (у каждого свой; зелёный, жёлтый, красный — только у статусов) */
  --c1: #2a78d6; --c2: #6250d6; --c3: #0f9fc4; --c4: #d55181; --c5: #eb6834; --c6: #607089; --c7: #9a6b3f; --c8: #4b5bdc;
  /* статусы online / processing / offline */
  --on: #12b886; --proc: #e9a400; --off: #e5484d;
  --brand-a: #2a6fdc; --brand-b: #3fb8ea;
  --glass: rgba(252,252,251,0.82);
}
@media (prefers-color-scheme: dark) {
  :root:where(:not([data-theme="light"])) {
    color-scheme: dark;
    --page: #0d0d0d; --surface: #1a1a19; --ink: #f0efec; --ink-2: #c3c2b7; --muted: #898781;
    --hair: #2c2c2a; --border: rgba(255,255,255,0.10); --accent: #3987e5; --wash: rgba(255,255,255,0.05);
    --c1: #3987e5; --c2: #9085e9; --c3: #3ab7dd; --c4: #e87ba4; --c5: #f08a5d; --c6: #94a3b8; --c7: #c4935f; --c8: #8b96f2;
    --on: #2fd39b; --proc: #f5c044; --off: #ff6b6b; --brand-a: #4b8ff0; --brand-b: #5fd3f3;
    --glass: rgba(26,26,25,0.78);
  }
}
:root[data-theme="dark"] {
  color-scheme: dark;
  --page: #0d0d0d; --surface: #1a1a19; --ink: #f0efec; --ink-2: #c3c2b7; --muted: #898781;
  --hair: #2c2c2a; --border: rgba(255,255,255,0.10); --accent: #3987e5; --wash: rgba(255,255,255,0.05);
  --c1: #3987e5; --c2: #9085e9; --c3: #3ab7dd; --c4: #e87ba4; --c5: #f08a5d; --c6: #94a3b8; --c7: #c4935f; --c8: #8b96f2;
  --on: #2fd39b; --proc: #f5c044; --off: #ff6b6b; --brand-a: #4b8ff0; --brand-b: #5fd3f3;
  --glass: rgba(26,26,25,0.78);
}
* { box-sizing: border-box; }
html, body { margin: 0; }
body { color: var(--ink); font: 14px/1.45 system-ui, -apple-system, "Segoe UI", sans-serif; min-height: 100vh;
  /* «северное сияние» в цветах барса + россыпь снежинок-точек */
  background-color: var(--page);
  background-image:
    radial-gradient(1100px 560px at 6% -16%, color-mix(in srgb, var(--brand-a) 22%, transparent), transparent 66%),
    radial-gradient(900px 520px at 104% -10%, color-mix(in srgb, var(--brand-b) 20%, transparent), transparent 62%),
    radial-gradient(1000px 640px at 50% 122%, color-mix(in srgb, var(--c2) 10%, transparent), transparent 62%),
    radial-gradient(color-mix(in srgb, var(--ink) 9%, transparent) 1px, transparent 1.3px);
  background-size: auto, auto, auto, 26px 26px;
  background-attachment: fixed; }
[hidden] { display: none !important; }
.wrap { max-width: 1400px; margin: 0 auto; padding: 20px 16px 48px; }
h1 { font-size: 20px; font-weight: 700; letter-spacing: -.01em; margin: 0; }
.b1 { background: linear-gradient(180deg, var(--brand-a), var(--brand-b)); -webkit-background-clip: text; background-clip: text; color: transparent; }
h2 { font-size: 16px; font-weight: 600; margin: 0; }
.mono { font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 12.5px; }
.muted { color: var(--muted); }
.ink2 { color: var(--ink-2); }
.num { font-variant-numeric: tabular-nums; }
a { color: var(--accent); }

/* шапка */
.top { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; justify-content: space-between; }
.top .meta { flex-basis: 100%; display: flex; flex-wrap: wrap; gap: 6px; }
.chip { display: inline-flex; align-items: center; padding: 2px 10px; border-radius: 999px; font-size: 12px; line-height: 18px; color: var(--ink-2);
  background: color-mix(in srgb, var(--muted) 10%, transparent); border: 1px solid color-mix(in srgb, var(--muted) 38%, transparent); overflow-wrap: anywhere; }
.brand { display: flex; align-items: center; gap: 12px; min-width: 0; }
.brand > svg { flex: none; width: 40px; height: 40px; }
.brand.big { flex-direction: column; align-items: flex-start; gap: 10px; margin-bottom: 4px; }
.brand.big > svg { width: 60px; height: 60px; }
.top .acts { display: flex; align-items: center; gap: 14px; margin-left: auto; }
/* канал проекта; красная точка — вышла версия новее */
.tg { position: relative; display: block; border-radius: 50%; }
.tg svg { display: block; width: 32px; height: 32px; }
.tg:hover svg { filter: brightness(1.08); }
.tg.new::after { content: ""; position: absolute; top: -3px; right: -3px; width: 10px; height: 10px; border-radius: 50%;
  background: #ff3b30; border: 2px solid var(--page); }
.tiles { display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 12px; margin: 16px 0 8px; }
.tile { background: var(--surface); border: 1px solid var(--border); border-radius: 12px; padding: 12px 14px; min-width: 0; }
.tile .label { color: var(--ink-2); font-size: 12.5px; }
.tile .value { font-size: 22px; font-weight: 600; margin: 2px 0 4px; }
.tile .sub { color: var(--ink-2); font-size: 12.5px; display: flex; flex-wrap: wrap; gap: 4px 10px; align-items: center; }
.tile .btn { margin-top: 8px; }
.meter { height: 8px; border-radius: 4px; background: color-mix(in srgb, var(--accent) 16%, transparent); overflow: hidden; margin: 6px 0 4px; }
.meter > span { display: block; height: 100%; border-radius: 4px; background: var(--accent); }
.meter.warn > span { background: var(--warning); }
.meter.crit > span { background: var(--critical); }

/* вкладки */
.tabs { display: flex; gap: 4px; border-bottom: 1px solid var(--hair); margin: 18px 0 14px; overflow-x: auto; }
.tabs button { appearance: none; border: 0; background: none; color: var(--ink-2); font: inherit; padding: 8px 12px; cursor: pointer; border-bottom: 2px solid transparent; white-space: nowrap; }
.tabs button[aria-selected="true"] { color: var(--ink); border-bottom-color: var(--accent); font-weight: 600; }
.tabs button:hover { color: var(--ink); }
.bar { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; margin-bottom: 10px; }
.bar .grow { flex: 1; }
.hint { color: var(--ink-2); font-size: 12.5px; margin: 8px 0 12px; max-width: 80ch; }
.empty { color: var(--ink-2); background: var(--surface); border: 1px dashed var(--hair); border-radius: 12px; padding: 20px; text-align: center; }

/* таблицы */
.tablewrap { overflow-x: auto; background: var(--surface); border: 1px solid var(--border); border-radius: 12px; }
table { border-collapse: collapse; width: 100%; }
th, td { text-align: left; padding: 9px 12px; border-bottom: 1px solid var(--hair); vertical-align: middle; white-space: nowrap; }
th { color: var(--ink-2); font-weight: 500; font-size: 12.5px; }
tbody tr:last-child td { border-bottom: 0; }
tbody tr:hover { background: var(--wash); }
td.actions { text-align: right; }
.acts { display: inline-flex; gap: 6px; justify-content: flex-end; }
td .small { display: block; color: var(--muted); font-size: 12px; }

/* статус: цвет только у значка, подпись — обычным текстом */
.st { display: inline-flex; align-items: center; gap: 6px; white-space: nowrap; }
/* овальчики: у каждого столбца свой цвет (--h), текст — подкрашенный тон того же цвета */
.pill { --h: var(--c6); display: inline-flex; align-items: center; gap: 6px; padding: 2px 10px; border-radius: 999px; font-size: 12px; line-height: 18px;
  white-space: nowrap; background: color-mix(in srgb, var(--h) 13%, transparent); border: 1px solid color-mix(in srgb, var(--h) 34%, transparent);
  color: color-mix(in srgb, var(--h) 50%, var(--ink)); }
.pill.mono { font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 11.5px; }
.pill.c1 { --h: var(--c1); } .pill.c2 { --h: var(--c2); } .pill.c3 { --h: var(--c3); } .pill.c4 { --h: var(--c4); }
.pill.c5 { --h: var(--c5); } .pill.c6 { --h: var(--c6); } .pill.c7 { --h: var(--c7); } .pill.c8 { --h: var(--c8); }
.pill.muted { --h: var(--muted); color: var(--ink-2); }
/* online / processing / offline */
.pill.s3 { font-weight: 600; letter-spacing: .01em; }
.pill.s3::before { content: ""; width: 7px; height: 7px; border-radius: 50%; background: var(--h); }
.pill.on { --h: var(--on); background: color-mix(in srgb, var(--on) 17%, transparent); border-color: color-mix(in srgb, var(--on) 45%, transparent); }
.pill.proc { --h: var(--proc); background: color-mix(in srgb, var(--proc) 17%, transparent); border-color: color-mix(in srgb, var(--proc) 50%, transparent); }
.pill.off { --h: var(--off); background: color-mix(in srgb, var(--off) 15%, transparent); border-color: color-mix(in srgb, var(--off) 45%, transparent); }
.pill.proc::before { animation: blink 1.4s ease-in-out infinite; }
@keyframes blink { 50% { opacity: .3; } }
@media (prefers-reduced-motion: reduce) { .pill.proc::before { animation: none; } }
.cellrow { display: inline-flex; align-items: center; gap: 8px; }
.cellrow .small { display: inline; }
.st-i { font-size: 11px; line-height: 1; }
.st-good .st-i { color: var(--good); }
.st-warning .st-i { color: var(--warning); }
.st-serious .st-i { color: var(--serious); }
.st-critical .st-i { color: var(--critical); }
.st-muted { color: var(--ink-2); }
.st-muted .st-i { color: var(--muted); }

/* кнопки и поля */
.btn { appearance: none; font: inherit; font-size: 13px; border: 1px solid var(--border); background: var(--surface); color: var(--ink); border-radius: 8px; padding: 6px 12px; cursor: pointer; }
.btn:hover { background: var(--wash); }
.btn.primary { background: var(--accent); color: var(--on-accent); border-color: transparent; }
.btn.primary:hover { filter: brightness(1.06); }
.btn.danger { color: var(--critical); }
.btn:disabled { opacity: .45; cursor: not-allowed; }
.btn.small { padding: 3px 8px; font-size: 12px; }
:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
label.f { display: block; margin: 0 0 12px; }
label.f > span { display: block; color: var(--ink-2); font-size: 12.5px; margin-bottom: 4px; }
input[type=text], input[type=password], input[type=number], input[type=search], textarea {
  width: 100%; font: inherit; color: var(--ink); background: var(--page); border: 1px solid var(--border); border-radius: 8px; padding: 8px 10px; }
textarea { font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 12px; min-height: 160px; resize: vertical; }
input[type=search] { width: auto; min-width: 200px; padding: 6px 10px; }
.check { display: flex; gap: 8px; align-items: center; color: var(--ink-2); margin: 0 0 14px; }
select { font: inherit; font-size: 13px; color: var(--ink); background: var(--page); border: 1px solid var(--border); border-radius: 8px; padding: 6px 8px; max-width: 220px; }
.who { display: grid; gap: 3px; justify-items: start; }
.who b { font-weight: 600; }

/* вход */
.login { min-height: 100vh; display: grid; place-items: center; padding: 16px; }
.card { background: var(--surface); border: 1px solid var(--border); border-radius: 14px; padding: 22px; width: min(400px, 100%); }
.card h1 { margin-bottom: 4px; }
.card p { color: var(--ink-2); margin: 0 0 16px; font-size: 13px; }
.err { color: var(--ink); background: color-mix(in srgb, var(--critical) 12%, transparent); border-radius: 8px; padding: 8px 10px; margin: 0 0 12px; font-size: 13px; }

/* журнал */
.log { background: var(--surface); border: 1px solid var(--border); border-radius: 12px; padding: 10px 12px; margin: 0;
  max-height: 64vh; overflow: auto; white-space: pre-wrap; overflow-wrap: anywhere; font-size: 12px; line-height: 1.55; }
.log .t { color: var(--muted); user-select: none; }

/* настройки */
.set { background: var(--glass); -webkit-backdrop-filter: blur(12px); backdrop-filter: blur(12px); border: 1px solid var(--border);
  border-radius: 12px; padding: 14px 16px; margin: 0 0 14px; max-width: 880px; }
.set h3 { font-size: 15px; font-weight: 600; margin: 0 0 4px; }
.set .check { margin: 6px 0; color: var(--ink); }
.set .bar { margin: 10px 0 0; }
.set input[type=text] { max-width: 440px; }
.set input[type=number] { width: 96px; }
.knobs { margin: 6px 0 0; }
.knobrow { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; padding: 4px 0; }
.knobrow > span:first-child { min-width: 290px; }
.knobrow .small { color: var(--muted); font-size: 12px; }
.sqlist { display: grid; gap: 2px; margin: 2px 0 8px 26px; }
.sqlist.dim { opacity: .4; pointer-events: none; }
.sq { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; padding: 4px 0; cursor: pointer; }
/* полупрозрачные карточки поверх фона */
.tile, .tablewrap, .card, .log, .empty { background: var(--glass); -webkit-backdrop-filter: blur(12px); backdrop-filter: blur(12px); }
/* окна */
dialog { border: 1px solid var(--border); border-radius: 14px; background: var(--surface); color: var(--ink); padding: 0; width: min(760px, calc(100vw - 32px)); max-height: calc(100vh - 32px); }
dialog::backdrop { background: rgba(0,0,0,.4); }
.dlg-h { display: flex; align-items: center; justify-content: space-between; gap: 10px; padding: 14px 18px; border-bottom: 1px solid var(--hair); }
.dlg-b { padding: 16px 18px; overflow-y: auto; max-height: calc(100vh - 160px); }
.dlg-f { display: flex; justify-content: flex-end; gap: 8px; padding: 12px 18px; border-top: 1px solid var(--hair); }
.steps { margin: 0; padding: 0; list-style: none; counter-reset: s; }
.steps > li { counter-increment: s; position: relative; padding-left: 30px; margin: 0 0 14px; }
.steps > li::before { content: counter(s); position: absolute; left: 0; top: 0; width: 20px; height: 20px; border-radius: 50%;
  background: var(--wash); border: 1px solid var(--border); font-size: 12px; display: grid; place-items: center; color: var(--ink-2); }
.cmd { display: flex; gap: 8px; align-items: flex-start; margin-top: 6px; }
.cmd code { flex: 1; min-width: 0; background: var(--page); border: 1px solid var(--border); border-radius: 8px; padding: 6px 10px; overflow-wrap: anywhere; }
.note { background: var(--wash); border-radius: 8px; padding: 8px 10px; font-size: 12.5px; color: var(--ink-2); margin: 10px 0 0; }

/* ползунки носителей */
.swlist { display: grid; gap: 2px; margin: 4px 0 6px; }
.sw { position: relative; display: flex; align-items: flex-start; gap: 12px; padding: 7px 0; cursor: pointer; }
.sw input { position: absolute; opacity: 0; width: 1px; height: 1px; margin: 0; }
.sw .knob { flex: none; position: relative; width: 36px; height: 20px; margin-top: 1px; border-radius: 999px;
  background: color-mix(in srgb, var(--ink-2) 28%, transparent); transition: background .15s; }
.sw .knob::after { content: ""; position: absolute; top: 3px; left: 3px; width: 14px; height: 14px; border-radius: 50%;
  background: #fff; box-shadow: 0 1px 2px rgba(0,0,0,.3); transition: transform .15s; }
.sw input:checked + .knob { background: var(--accent); }
.sw input:checked + .knob::after { transform: translateX(16px); }
.sw input:focus-visible + .knob { outline: 2px solid var(--accent); outline-offset: 2px; }
.sw.dis { cursor: not-allowed; opacity: .5; }
.sw .what { display: grid; gap: 1px; }
.sw .what b { font-weight: 600; }
.sw .what small { color: var(--ink-2); font-size: 12px; }
@media (prefers-reduced-motion: reduce) { .sw .knob, .sw .knob::after { transition: none; } }
button.pill { font: inherit; font-size: 12px; cursor: pointer; }
button.pill:hover { background: color-mix(in srgb, var(--h) 22%, transparent); }

/* всплывашка */
#toast { position: fixed; left: 50%; bottom: 20px; transform: translateX(-50%); background: var(--ink); color: var(--page);
  padding: 9px 14px; border-radius: 10px; font-size: 13px; max-width: calc(100vw - 32px); box-shadow: 0 4px 16px rgba(0,0,0,.2); z-index: 10; }
#toast .st-i { margin-right: 6px; }

@media (max-width: 640px) {
  .tiles { grid-template-columns: 1fr 1fr; gap: 8px; }
  .tile { padding: 10px 12px; }
  .tile .value { font-size: 20px; }
  input[type=search] { min-width: 0; flex: 1; }
}
</style>
</head>
<body>

<div id="login" class="login" hidden>
  <form id="login-form" class="card" autocomplete="off">
    <div class="brand big">{{LOGO_LOGIN}}<h1>{{BRAND_HTML}}</h1></div>
    <p>Вход по ADMIN_TOKEN — он в .env на панели.</p>
    <div id="login-err" class="err" role="alert" hidden></div>
    <label class="f"><span>Токен</span><input id="login-token" type="password" required spellcheck="false"></label>
    <label class="check"><input id="login-remember" type="checkbox"> Запомнить на этом устройстве</label>
    <button class="btn primary" type="submit">Войти</button>
  </form>
</div>

<div id="app" class="wrap" hidden>
  <div class="top">
    <div class="brand">{{LOGO_TOP}}<h1>{{BRAND_HTML}}</h1></div>
    <div class="acts">
      <a id="tg" class="tg" href="https://t.me/AVACApod" target="_blank" rel="noopener noreferrer"><svg viewBox="0 0 24 24" aria-hidden="true" focusable="false"><circle cx="12" cy="12" r="11.5" fill="#fff"/><path fill="#2aabee" d="M11.944 0A12 12 0 0 0 0 12a12 12 0 0 0 12 12 12 12 0 0 0 12-12A12 12 0 0 0 12 0a12 12 0 0 0-.056 0zm4.962 7.224c.1-.002.321.023.465.14a.506.506 0 0 1 .171.325c.016.093.036.306.02.472-.18 1.898-.962 6.502-1.36 8.627-.168.9-.499 1.201-.82 1.23-.696.065-1.225-.46-1.9-.902-1.056-.693-1.653-1.124-2.678-1.8-1.185-.78-.417-1.21.258-1.91.177-.184 3.247-2.977 3.307-3.23.007-.032.014-.15-.056-.212s-.174-.041-.249-.024c-.106.024-1.793 1.14-5.061 3.345-.48.33-.913.49-1.302.48-.428-.008-1.252-.241-1.865-.44-.752-.245-1.349-.374-1.297-.789.027-.216.325-.437.893-.663 3.498-1.524 5.83-2.529 6.998-3.014 3.332-1.386 4.025-1.627 4.476-1.635z"/></svg></a>
      <button id="logout" class="btn" type="button">Выйти</button>
    </div>
    <div id="meta" class="meta"></div>
  </div>
  <div id="tiles" class="tiles" aria-live="polite"></div>
  <div class="tabs" role="tablist">
    <button role="tab" data-tab="nodes">Ноды</button>
    <button role="tab" data-tab="channels">Каналы</button>
    <button role="tab" data-tab="pool">Пул аккаунтов</button>
    <button role="tab" data-tab="log">Журнал</button>
    <button role="tab" data-tab="settings">Настройки</button>
  </div>
  <section id="tab-nodes" role="tabpanel"></section>
  <section id="tab-channels" role="tabpanel" hidden></section>
  <section id="tab-pool" role="tabpanel" hidden></section>
  <section id="tab-log" role="tabpanel" hidden></section>
  <section id="tab-settings" role="tabpanel" hidden></section>
</div>

<dialog id="dlg"></dialog>
<div id="toast" role="status" aria-live="polite" hidden></div>

<script>
'use strict';
const KEY = 'augmenter.token';
// API — под тем же префиксом, что и страница (/admin/ или ADMIN_PREFIX на домене панели).
const BASE = location.pathname.replace(/\/+$/, '');
const S = { token: '', summary: null, nodes: null, channels: null, accounts: null, log: [], logFilter: '', tab: 'nodes', busy: new Set(),
  redo: null, chf: { q: '', status: '', node: '', account: '', carrier: '', board: '' } };
const NAMES = { boards: 'доска', telemost: 'телемост', vyandex: 'волга', cupsonline: 'cups', avito: 'авито', direct: 'direct' };
// Носители, которые можно включать каналу (порядок — как в settings.CARRIERS): подпись — сервис и примерная скорость по замерам.
const CARRIERS = [
  ['boards', 'доска', 'Яндекс Доски · ~380 КБ/с'],
  ['telemost', 'телемост', 'Яндекс Телемост · ~250–350 КБ/с'],
  ['vyandex', 'волга', 'Яндекс Документы · ~4–6 КБ/с'],
  ['cupsonline', 'cups', 'cups.online · ~70 КБ/с'],
  ['avito', 'авито', 'Avito Code · ~24 КБ/с'],
];
// Что у пересозданного канала будет новым, по носителям.
const FRESH = { boards: 'доска', telemost: 'встреча', vyandex: 'документ', cupsonline: 'комнаты cups', avito: 'комнаты Авито' };
// Канала сейчас нет (c.down): почему. Из списка он не пропадает — ему можно выбрать другие носители.
const DOWN = { carriers: 'без носителей', wait: 'ждёт доску', error: 'не завёлся' };
const carrierNames = (list) => (list || []).map((x) => NAMES[x] || x).join(' · ');
const chosen = (c) => c.own_carriers || S.defaultCarriers || [];  // что каналу выбрано (даже если сейчас его нет)
const canRun = (c) => chosen(c).length > 0 || !!(S.summary && S.summary.direct);  // из этого выйдет канал
const $ = (sel) => document.querySelector(sel);

function el(tag, attrs, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k === 'class') e.className = v;
    else if (k.startsWith('on') && typeof v === 'function') e.addEventListener(k.slice(2), v);
    else if (k === 'value') e.value = v;
    else e.setAttribute(k, v === true ? '' : v);
  }
  for (const kid of kids.flat(Infinity)) {
    if (kid == null || kid === false) continue;
    e.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
  }
  return e;
}

// ---- API -------------------------------------------------------------------
class AuthError extends Error {}
async function call(method, path, body, raw) {
  const headers = { Authorization: 'Bearer ' + S.token };
  if (typeof body === 'string') headers['Content-Type'] = 'text/plain; charset=utf-8';
  else if (body !== undefined) { headers['Content-Type'] = 'application/json'; body = JSON.stringify(body); }
  let r;
  try { r = await fetch(path, { method, headers, body, cache: 'no-store' }); }
  catch (e) { throw new Error('{{BRAND}} не отвечает'); }
  const text = await r.text();
  let data = null;
  try { data = text ? JSON.parse(text) : null; } catch (e) { data = null; }
  // Без верного токена /admin/* отвечает пустым 404 — как будто их нет.
  if (r.status === 404 && !text) throw new AuthError('токен не подходит');
  if (!r.ok) throw new Error((data && (data.detail || data.error)) || ('ошибка ' + r.status));
  return raw ? text : data;
}

// ---- мелочи ----------------------------------------------------------------
function status(kind, label, title) {
  const icon = { good: '●', warning: '◆', serious: '▲', critical: '✕', muted: '○' }[kind] || '○';
  return el('span', { class: 'st st-' + kind, title: title || null }, el('span', { class: 'st-i', 'aria-hidden': 'true' }, icon), label);
}
function pill(text, cls, title) {
  return el('span', { class: 'pill ' + (cls || ''), title: title || null }, text);
}
const S3 = { online: 'on', processing: 'proc', offline: 'off', paused: 'muted' };
// online / processing / offline / paused; label — своя подпись (вход: «ок», «нужен вход»)
function s3(status, title, label) {
  return el('span', { class: 'pill s3 ' + (S3[status] || 'off'), title: title || null }, label || status || 'offline');
}
function bytes(n) {
  if (!n) return '0 Б';
  const u = ['Б', 'КБ', 'МБ', 'ГБ', 'ТБ'];
  let i = 0, v = n;
  while (v >= 1024 && i < u.length - 1) { v /= 1024; i++; }
  return (i === 0 || v >= 100 ? Math.round(v) : v.toFixed(1)) + ' ' + u[i];
}
function ago(ts) {
  if (!ts) return 'никогда';
  const s = Math.max(0, Date.now() / 1000 - ts);
  if (s < 45) return 'только что';
  if (s < 3600) return Math.round(s / 60) + ' мин назад';
  if (s < 86400) return Math.round(s / 3600) + ' ч назад';
  return new Date(ts * 1000).toLocaleString('ru-RU', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });
}
function hhmmss(ts) { return new Date(ts * 1000).toLocaleTimeString('ru-RU', { hour12: false }); }
// «15:22» — сегодня, «9 дек. 15:22» — раньше
function at(ts) {
  const d = new Date(ts * 1000);
  const t = d.toLocaleTimeString('ru-RU', { hour: '2-digit', minute: '2-digit' });
  return d.toDateString() === new Date().toDateString() ? t : d.toLocaleDateString('ru-RU', { day: 'numeric', month: 'short' }) + ' ' + t;
}
// длительность: «40 с», «11 мин», «3 ч 5 мин», «2 сут 4 ч»
function dur(s) {
  s = Math.max(0, Math.round(s));
  if (s < 90) return s + ' с';
  if (s < 7200) return Math.round(s / 60) + ' мин';
  if (s < 172800) return Math.floor(s / 3600) + ' ч ' + Math.floor(s % 3600 / 60) + ' мин';
  return Math.floor(s / 86400) + ' сут ' + Math.floor(s % 86400 / 3600) + ' ч';
}
let toastTimer = 0;
function toast(msg, kind) {
  const t = $('#toast');
  t.replaceChildren(kind ? el('span', { class: 'st-' + kind }, el('span', { class: 'st-i', 'aria-hidden': 'true' }, kind === 'critical' ? '✕' : '●')) : '', msg);
  t.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { t.hidden = true; }, kind === 'critical' ? 7000 : 3500);
}
function fail(e) {
  if (e instanceof AuthError) { logout('Токен больше не подходит — войди заново.'); return; }
  toast(e.message || String(e), 'critical');
}
async function copy(text, btn) {
  try { await navigator.clipboard.writeText(text); }
  catch (e) {
    const ta = el('textarea', { style: 'position:fixed;opacity:0' }); ta.value = text; document.body.append(ta);
    ta.select(); document.execCommand('copy'); ta.remove();
  }
  if (btn) { const was = btn.textContent; btn.textContent = 'Скопировано'; setTimeout(() => { btn.textContent = was; }, 1500); }
}

// ---- окна --------------------------------------------------------------------
function openDialog(title, body, footer) {
  const d = $('#dlg');
  const close = el('button', { class: 'btn small', type: 'button', 'aria-label': 'Закрыть', onclick: () => d.close() }, '✕');
  d.replaceChildren(el('div', { class: 'dlg-h' }, el('h2', {}, title), close), el('div', { class: 'dlg-b' }, body),
    footer ? el('div', { class: 'dlg-f' }, footer) : '');
  if (!d.open) d.showModal();
  return d;
}
function confirmBox(title, text, ok, danger) {
  return new Promise((resolve) => {
    const d = $('#dlg');
    let answered = false;
    const done = (v) => { answered = true; d.close(); resolve(v); };
    openDialog(title, [text].flat().map((t, i) => el('p', { class: 'ink2', style: i ? 'margin:10px 0 0' : 'margin:0' }, t)), [
      el('button', { class: 'btn', type: 'button', onclick: () => done(false) }, 'Отмена'),
      el('button', { class: 'btn ' + (danger ? 'danger' : 'primary'), type: 'button', onclick: () => done(true) }, ok),
    ]);
    d.addEventListener('close', () => { if (!answered) resolve(false); }, { once: true });
  });
}
function cmdRow(text) {
  const b = el('button', { class: 'btn small', type: 'button' }, 'Копировать');
  b.addEventListener('click', () => copy(text, b));
  return el('div', { class: 'cmd' }, el('code', { class: 'mono' }, text), b);
}

// ---- загрузка ----------------------------------------------------------------
// Перерисовка — только когда данные поменялись (и раз в минуту, чтобы «N мин назад»
// не застывало): иначе кнопка исчезала бы прямо под курсором и клик терялся.
const drawn = {};
function changed(name, data) {
  const key = JSON.stringify(data) + '|' + Math.floor(Date.now() / 60000);
  if (drawn[name] === key) return false;
  drawn[name] = key;
  return true;
}
function drawTop() { if (changed('top', [S.summary, S.nodes && S.nodes.map((n) => n.status)])) renderTop(); }
async function loadSummary() { S.summary = await call('GET', BASE + '/summary'); drawTop(); }
async function loadNodes() { S.nodes = (await call('GET', BASE + '/nodes')).nodes; drawTop(); if (S.tab === 'nodes' && changed('nodes', S.nodes)) renderNodes(); }
async function loadChannels() {
  const r = await call('GET', BASE + '/channels');
  S.channels = r.channels; S.defaultCarriers = r.default_carriers || []; S.redo = r.redo || null;
  if (S.tab === 'channels' && changed('channels', [S.channels, S.defaultCarriers, [...S.busy], S.redo])) renderChannels();
}
async function loadPool() { S.accounts = (await call('GET', BASE + '/accounts')).accounts; if (S.tab === 'pool' && changed('pool', S.accounts)) renderPool(); }
async function loadLog() { S.log = (await call('GET', BASE + '/log?n=500')).lines; if (S.tab === 'log') renderLog(); }
async function loadSettings() { S.settings = await call('GET', BASE + '/settings'); if (S.tab === 'settings') renderSettings(); }
const LOADERS = { nodes: loadNodes, channels: loadChannels, pool: loadPool, log: loadLog, settings: loadSettings };

async function refresh() {
  try {
    await loadSummary();
    const jobs = [loadNodes()];
    if (S.tab !== 'nodes' && S.tab !== 'settings') jobs.push(LOADERS[S.tab]());  // настройки не перерисовываем под руками
    await Promise.all(jobs);
  } catch (e) { fail(e); }
}

// ---- шапка -------------------------------------------------------------------
function tile(label, value, ...sub) {
  return el('div', { class: 'tile' }, el('div', { class: 'label' }, label), el('div', { class: 'value num' }, value), ...sub);
}
function reconcileSub(r) {
  const parts = [];
  if (r.mode === 'off') parts.push('выключена (RECONCILE_MODE=off)');
  else if (r.running) parts.push('идёт сейчас…');
  else if (r.finished) {
    parts.push(ago(r.finished));
    parts.push('+' + r.added + ' −' + r.removed + (r.paused ? ' · на паузу: ' + r.paused : '') + (r.resumed ? ' · с паузы: ' + r.resumed : '') +
      (r.deferred ? ' · ждут доску: ' + r.deferred : '') +
      (r.failed ? ' · ошибок: ' + r.failed : ''));
  } else parts.push('ещё не было');
  if (r.mode !== 'off') parts.push('каждые ' + Math.round(r.interval / 60) + ' мин');
  return parts;
}
// Пауза между досками на одном аккаунте (ручка режима разработчика Досок в «Настройках»).
function pauseWhy(gap) {
  return 'Между двумя досками на одном аккаунте — пауза' + (gap ? ' ' + dur(gap) : '') +
    ' (меняется в «Настройках»): пачку досок подряд Яндекс принимает за бота';
}
function poolPause(s) {
  const p = s.pool || {};
  if (!s.pool_board_gap || !p.paused) return '';
  const why = pauseWhy(s.pool_board_gap) + '. Каналы с доской ждут свободный аккаунт и заводятся на сверке после паузы, а не без доски';
  return el('div', { class: 'sub' }, p.board_wait
    ? status('warning', 'все на паузе до ' + at(Date.now() / 1000 + p.board_wait), why)
    : status('muted', 'на паузе: ' + p.paused, why));
}
// Доски и документы снятых каналов, которые ещё не удалены с аккаунтов (cleanup.py).
function poolCleanup(c) {
  if (!c || !c.queued) return '';
  return el('div', { class: 'sub' }, !c.on
    ? status('muted', 'лишних досок и документов: ' + c.queued, 'Остались от снятых каналов. Удаление выключено (DOC_CLEANUP=off в .env)')
    : c.stuck ? status('warning', 'не удаляются: ' + c.stuck, 'Доски и документы снятых каналов: ' + c.error + '. {{BRAND}} пробует ещё, подробности — в журнале')
      : status('muted', 'удаляются: ' + c.queued, 'Доски и документы снятых каналов — по одной в минуту с аккаунта'));
}
// Плитка слежения (watch.py): что Доски отвечают гостю про доски каналов.
function watchTile(w) {
  const b = w.boards || {};
  const total = Object.values(b).reduce((x, y) => x + y, 0);
  const btn = el('button', { class: 'btn small', type: 'button', disabled: w.running }, w.running ? 'Проверка идёт…' : 'Проверить сейчас');
  btn.addEventListener('click', watchNow);
  const every = (s) => (s % 3600 === 0 ? s / 3600 + ' ч' : Math.round(s / 60) + ' мин');
  const when = [w.running ? 'идёт сейчас…' : w.finished ? 'проверено ' + ago(w.finished) : 'ещё не проверялись'];
  if (!w.interval) when.push('само не следит (интервал 0 в «Настройках»)');
  else when.push('доски — раз в ' + every(w.interval),
    w.account_interval ? 'аккаунты — раз в ' + every(w.account_interval) : 'аккаунты — кнопкой и когда удалена их доска');
  const bad = [];
  if (b.deleted) bad.push(status('critical', 'удалены: ' + b.deleted, 'Яндекс удалил доски (код 250) — каналы на них не работают, их надо пересоздать'));
  if (b.closed) bad.push(status('warning', 'не пускают гостей: ' + b.closed));
  if (b.unknown) bad.push(status('muted', 'не проверялись: ' + b.unknown, 'доски из ссылок каналов, о которых слежение Доски ещё не спрашивало'));
  if (w.last && w.last.unknown) bad.push(status('warning', 'без ответа: ' + w.last.unknown, 'Доски или ноды не ответили — подробности в журнале'));
  if (total && w.last && w.last.asked != null) when.push(w.last.asked ? 'Яндекс спросили о досках: ' + w.last.asked : 'доски видны с нод — Яндекс не спрашивали');
  return tile('Доски каналов', total ? (b.open || 0) + ' из ' + total : '—',
    el('div', { class: 'sub' }, total ? 'пускают гостей' : 'досок в каналах нет'),
    bad.length ? el('div', { class: 'sub' }, bad) : '',
    el('div', { class: 'sub' }, when.map((p) => el('span', {}, p))),
    w.error ? el('div', { class: 'sub' }, status('critical', w.error)) : '',
    btn);
}
async function watchNow() {
  try {
    const r = await call('POST', BASE + '/watch/run');
    toast(r.busy ? 'Проверка уже идёт' : 'Проверяю доски и аккаунты — смены пишутся в журнал', 'good');
    for (let i = 0; i < 100; i++) {
      await new Promise((res) => setTimeout(res, 3000));
      await loadSummary();
      if (!(S.summary.watch || {}).running) break;
    }
    await refresh();
  } catch (e) { fail(e); }
}
function renderTop() {
  const s = S.summary;
  if (!s) return;
  const prios = Object.entries(s.priorities || {}).filter(([k]) => k !== 'error').sort((a, b) => b[1] - a[1])
    .map(([k, v]) => (NAMES[k] || k) + ' ' + v).join(' → ');
  const v = s.version, tg = $('#tg');
  tg.classList.toggle('new', !!v.new);
  tg.title = v.new ? 'Вышла версия ' + v.new + ', у тебя ' + v.current + '. Что нового и что обновлять — в Telegram-канале'
    : 'Telegram-канал проекта: новости и обновления';
  tg.setAttribute('aria-label', tg.title);
  const chips = ['версия ' + v.current + (v.new ? ' · вышла ' + v.new : ''), 'режим ' + s.node_mode, s.direct ? 'с direct' : 'без direct'];
  if (prios) chips.push(prios);
  const sq = s.squads || {};
  chips.push('openflux → ' + (sq.mode === 'all' ? 'всем активным' : (sq.names && sq.names.length ? sq.names.join(', ') : 'никому')));
  chips.push('ядро ' + (s.core || '—'), 'образ нод ' + s.node_image);
  if (s.provision_mode === 'stub') chips.push('провижн-заглушка');
  $('#meta').replaceChildren(...chips.map((c) => el('span', { class: 'chip' }, c)));
  const nodes = S.nodes || [];
  const byStatus = {};
  nodes.forEach((n) => { byStatus[n.status] = (byStatus[n.status] || 0) + 1; });
  const seats = s.pool.total * s.pool_max_docs;
  const used = s.pool.active_docs;
  const pct = seats ? Math.min(100, Math.round(used * 100 / seats)) : 0;
  const refused = s.pool.refused;
  const r = s.reconcile;
  const rbtn = el('button', { class: 'btn small', type: 'button', disabled: r.mode === 'off' || r.running }, r.running ? 'Сверка идёт…' : 'Сверить сейчас');
  rbtn.addEventListener('click', reconcileNow);
  $('#tiles').replaceChildren(
    tile('Ноды online', S.nodes ? (byStatus.online || 0) + ' из ' + nodes.length : '…',
      el('div', { class: 'sub' }, !S.nodes ? '' : !nodes.length ? 'нод нет'
        : ['online', 'processing', 'offline'].filter((k) => byStatus[k]).map((k) => s3(k, null, byStatus[k] + ' ' + k)))),
    tile('Каналы', String(s.channels), el('div', { class: 'sub' }, s.channels ? 'по одному на юзера' : 'заведутся на сверке'),
      el('div', { class: 'sub' }, Object.keys(DOWN).filter((k) => (s.channels_down || {})[k])
        .map((k) => status('warning', DOWN[k] + ': ' + s.channels_down[k], 'Каналы, которых сейчас нет, — причина во вкладке «Каналы», кнопка «почему»')),
        s.channels_paused ? status('muted', 'на паузе: ' + s.channels_paused, 'Подписка кончилась или юзер отключён. Канал вернётся сам, с той же ссылкой') : '')),
    tile('Пул аккаунтов', s.pool.usable + ' из ' + s.pool.total,
      el('div', { class: 'meter' + (pct >= 90 ? ' crit' : pct >= 70 ? ' warn' : ''), role: 'meter', 'aria-label': 'Занято мест под каналы',
        'aria-valuemin': '0', 'aria-valuemax': String(seats), 'aria-valuenow': String(used) }, el('span', { style: 'width:' + pct + '%' })),
      el('div', { class: 'sub' }, 'каналов на аккаунтах: ' + used + ' из ' + seats),
      refused || s.pool.signed_out ? el('div', { class: 'sub' },
        refused ? status('critical', 'Доски отказывают: ' + refused, 'HTTP 403, код 210 — так выглядит бан; под новые доски такие аккаунты не берутся') : '',
        s.pool.signed_out ? status('warning', 'нет входа: ' + s.pool.signed_out, 'код 201 — перезалей куки') : '') : '',
      poolPause(s), poolCleanup(s.cleanup)),
    watchTile(s.watch || {}),
    tile('Сверка', r.mode === 'off' ? 'выключена' : r.mode === 'dryrun' ? 'проба' : 'включена',
      el('div', { class: 'sub' }, reconcileSub(r).map((p) => el('span', {}, p))),
      r.error ? el('div', { class: 'sub' }, status('critical', r.error)) : r.note ? el('div', { class: 'sub' }, status('warning', r.note)) : '',
      rbtn),
  );
}
async function reconcileNow() {
  try {
    const r = await call('POST', BASE + '/reconcile');
    toast(r.busy ? 'Сверка уже идёт' : 'Сверка запущена', 'good');
    for (let i = 0; i < 60; i++) {
      await new Promise((res) => setTimeout(res, 3000));
      await loadSummary();
      if (!S.summary.reconcile.running) break;
    }
    await refresh();
  } catch (e) { fail(e); }
}

// ---- ноды --------------------------------------------------------------------
function coreCell(n) {
  if (!n.connected) return pill('—', 'muted');
  return el('span', { class: 'cellrow' },
    pill(n.core || '?', 'c5 mono', n.core_current ? 'ядро актуальное' : 'обновится на сверке; ядро {{BRAND}}: ' + (S.summary ? S.summary.core : '?')),
    el('span', { class: 'small' }, (n.core_current ? 'актуальное' : 'обновится') + ' · ' + (n.core_from === 'pushed' ? 'залито {{BRAND}}' : 'из образа')));
}
function nodeTitle(n) {
  if (n.status === 'processing') return n.connected ? 'ядро обновится на ближайшей сверке' : 'ждём первого подключения: на ноде docker compose up -d';
  return n.connected ? 'агент отвечает' : (n.error || 'не отвечает');
}
function renderNodes() {
  const box = $('#tab-nodes');
  const add = el('button', { class: 'btn primary', type: 'button', onclick: addNodeForm }, '+ Добавить ноду');
  const head = el('div', { class: 'bar' }, el('h2', {}, 'Ноды'), el('span', { class: 'grow' }), add);
  if (!S.nodes) { box.replaceChildren(head, el('p', { class: 'muted' }, 'Загружаю…')); return; }
  const body = !S.nodes.length
    ? el('div', { class: 'empty' }, 'Нод пока нет. «Добавить ноду» выдаст готовый docker-compose.yml — на ноде останется docker compose up -d.')
    : el('div', { class: 'tablewrap' }, el('table', {},
        el('thead', {}, el('tr', {}, ['Нода', 'Адрес', 'Связь', 'Агент', 'Ядро', 'Каналов', ''].map((t) => el('th', { scope: 'col' }, t)))),
        el('tbody', {}, S.nodes.map((n) => {
          const comp = el('button', { class: 'btn small', type: 'button', onclick: () => showCompose(n) }, 'compose');
          const del = el('button', { class: 'btn small danger', type: 'button',
            title: 'Убрать ноду из {{BRAND}}' + (n.channels ? ' — её каналы переедут на другие' : ''), onclick: () => deleteNode(n) }, 'удалить');
          const onNode = n.connected && n.channels_on_node !== n.channels
            ? pill('на ноде ' + n.channels_on_node, 'muted', 'каналов на самой ноде — не столько, сколько у {{BRAND}}') : '';
          return el('tr', {},
            el('td', {}, pill(n.name, 'c1')),
            el('td', {}, pill(n.address + ':' + n.port, 'c3 mono')),
            el('td', {}, s3(n.status, nodeTitle(n))),
            el('td', {}, n.agent ? pill(n.agent, 'c2 mono') : pill('—', 'muted')),
            el('td', {}, coreCell(n)),
            el('td', {}, el('span', { class: 'cellrow' }, pill(String(n.channels), 'c4'), onNode)),
            el('td', { class: 'actions' }, el('div', { class: 'acts' }, comp, del)));
        }))));
  box.replaceChildren(head, body,
    el('p', { class: 'hint' }, 'Ядро на ноды {{BRAND}} заливает сам на каждой сверке. Агента на ноде обновить: docker compose pull && docker compose up -d.'));
}
function addNodeForm() {
  const name = el('input', { type: 'text', required: true, placeholder: 'nl-2', maxlength: '40', spellcheck: 'false' });
  const addr = el('input', { type: 'text', required: true, placeholder: 'IP или имя хоста ноды', spellcheck: 'false' });
  const port = el('input', { type: 'number', required: true, min: '1', max: '65535', value: '2223' });
  const err = el('div', { class: 'err', role: 'alert', hidden: true });
  const form = el('form', { id: 'node-form' },
    err,
    el('label', { class: 'f' }, el('span', {}, 'Имя (для себя)'), name),
    el('label', { class: 'f' }, el('span', {}, 'Адрес ноды — по нему {{BRAND}} будет ходить к агенту'), addr),
    el('label', { class: 'f' }, el('span', {}, 'Порт API агента (открыть только для IP панели)'), port));
  form.addEventListener('submit', async (ev) => {
    ev.preventDefault();
    err.hidden = true;
    try {
      const q = new URLSearchParams({ name: name.value.trim(), address: addr.value.trim(), port: port.value });
      const r = await call('POST', BASE + '/nodes?' + q);
      composeDialog({ id: r.id, name: r.name, address: r.address, port: r.port }, r.compose);
      loadNodes().catch(fail);
    } catch (e) {
      if (e instanceof AuthError) return fail(e);
      err.textContent = e.message; err.hidden = false;
    }
  });
  openDialog('Добавить ноду', form, [
    el('button', { class: 'btn', type: 'button', onclick: () => $('#dlg').close() }, 'Отмена'),
    el('button', { class: 'btn primary', type: 'submit', form: 'node-form' }, 'Получить compose'),
  ]);
  setTimeout(() => name.focus(), 0);
}
async function showCompose(n) {
  try { composeDialog(n, await call('GET', BASE + '/nodes/' + n.id + '/compose', undefined, true)); }
  catch (e) { fail(e); }
}
function composeDialog(n, compose) {
  const s = S.summary || {};
  const panel = s.panel_ip || '<IP панели>';
  const ta = el('textarea', { readonly: true, rows: '14', spellcheck: 'false' }); ta.value = compose;
  const cbtn = el('button', { class: 'btn primary', type: 'button' }, 'Скопировать compose');
  cbtn.addEventListener('click', () => copy(compose, cbtn));
  const notes = [];
  if (!s.panel_ip) notes.push(el('p', { class: 'note' }, 'IP панели не задан: впиши его в команду сам или задай PANEL_IP в .env на панели — тогда подставится.'));
  if (s.node_image && !s.node_image.includes('/')) notes.push(el('p', { class: 'note' }, 'Образ нод «' + s.node_image + '» локальный — из реестра он не скачается. Задай OPENFLUX_NODE_IMAGE (Docker Hub) в .env на панели.'));
  openDialog('Нода «' + n.name + '»', [
    el('ol', { class: 'steps' },
      el('li', {}, 'На ноде поставь Docker, если его нет', cmdRow('curl -fsSL https://get.docker.com | sh')),
      el('li', {}, 'Открой API агента только для панели — других портов нода не открывает', cmdRow('ufw allow from ' + panel + ' to any port ' + n.port + ' proto tcp')),
      el('li', {}, 'Сохрани compose ниже как /opt/openflux-node/docker-compose.yml', cmdRow('mkdir -p /opt/openflux-node && nano /opt/openflux-node/docker-compose.yml')),
      el('li', {}, 'Запусти — нода подключится сама, ядро зальёт {{BRAND}}', cmdRow('cd /opt/openflux-node && docker compose up -d'))),
    el('div', { class: 'bar' }, el('b', {}, 'docker-compose.yml'), el('span', { class: 'grow' }), cbtn),
    ta,
    el('p', { class: 'note' }, 'В compose — SECRET_KEY этой ноды (её токен и сертификат). Не пересылай его в открытых чатах.'),
    notes,
  ], [el('button', { class: 'btn', type: 'button', onclick: () => $('#dlg').close() }, 'Готово')]);
}
// Молчащая нода может быть жива, а её каналы — работать: на двух нодах сразу канал не живёт.
const twice = (n) => 'Нода «' + n.name + '» не отвечает. Если сам сервер работает, погаси на нём контейнер: docker compose down. ' +
  'Иначе канал окажется сразу на двух нодах, и связь будет рваться.';
const linkStays = () => (S.summary && S.summary.direct ? 'В ссылке есть адрес ноды, поэтому у юзера она сменится со следующим обновлением подписки.' : 'Ссылка у юзера останется прежней.');
async function deleteNode(n) {
  const other = S.nodes.some((x) => x.id !== n.id && x.connected);
  const text = !n.channels ? ['{{BRAND}} забудет ноду. Контейнер на ней самой останется — погаси его руками: docker compose down.']
    : ['Её каналы (' + n.channels + ') ' + (other ? 'переедут на другие ноды' : 'подождут: других нод на связи нет. Появится новая — переедут на неё') +
        ' вместе с досками, документами и ключами. ' + linkStays(),
      n.connected ? 'Контейнер на самой ноде останется. Погаси его, когда каналы переедут: docker compose down.' : twice(n)];
  if (!(await confirmBox('Убрать ноду «' + n.name + '»?', text, 'Убрать', true))) return;
  try {
    const r = await call('DELETE', BASE + '/nodes/' + n.id);
    toast('Нода «' + n.name + '» убрана' + (r.channels ? '. Каналов без ноды: ' + r.channels + (other ? ' — переезжают' : ' — ждут новую') : ''), 'good');
    await refresh();
  } catch (e) { fail(e); }
}

// ---- каналы ------------------------------------------------------------------
function stateCell(c) {
  if (c.busy || S.busy.has(c.short_uuid)) return s3('processing', 'пересоздаётся');
  if (c.down) return el('span', { class: 'cellrow' }, s3(c.status, c.down.why, DOWN[c.down.kind]), el('span', { class: 'small' }, 'с ' + at(c.down.since)));
  if (c.paused) {
    return el('span', { class: 'cellrow' }, s3('paused', 'на паузе с ' + at(c.paused.since), 'на паузе'),
      c.paused.error ? status('critical', c.paused.why ? 'ещё на ноде' : 'не вернулся', c.paused.error) : el('span', { class: 'small' }, c.paused.why || 'возвращается'));
  }
  const why = {
    running: c.restarts ? 'работает; перезапусков: ' + c.restarts : 'работает',
    restarting: 'перезапускается (' + c.restarts + ')' + (c.last_exit ? ': ' + c.last_exit : ''),
    stopped: 'остановлен', missing: 'канал есть в складе, но не на ноде — пересоздай',
    unknown: 'нода не ответила — подожди её или перенеси канал на другую: нажми на ноду',
    moving: 'Его ноду убрали. {{BRAND}} поставит канал на другую сам — сейчас или на ближайшей сверке, как только хоть одна ответит. ' + linkStays(),
  }[c.state] || 'не на ноде-агенте';
  return s3(c.status, why, c.state === 'moving' ? 'ждёт ноду' : '');
}
const OLD_AGENT = 'агент ноды без статистики — обнови образ ноды: docker compose pull && docker compose up -d';
function carriersTitle(st) {
  return (st.carriers || []).map((x) => (NAMES[x.name] || x.name) + ': ' + (!x.up ? 'не поднят' : x.resting ? 'поднят, телефон вернётся, когда будет что качать' : 'поднят') +
    ', ↓ ' + bytes(x.total_sent) + ' ↑ ' + bytes(x.total_recv) + (x.reconnects ? ', переподключений ' + x.reconnects : '')).join('\n');
}
function carrierCell(c) {
  const st = c.stats;
  if (!st) return pill('—', 'muted', c.state === 'running' ? OLD_AGENT : null);
  if (st.active) return pill(NAMES[st.active] || st.active, 'c5', carriersTitle(st));
  const up = (st.carriers || []).filter((x) => x.up).map((x) => NAMES[x.name] || x.name);
  return pill(up.length ? up.join(' · ') : 'нет', 'muted', (up.length ? 'подняты, клиента нет\n' : 'ни один носитель не поднят\n') + carriersTitle(st));
}
function trafficCell(c) {
  const st = c.stats;
  if (!st) return pill('—', 'muted');
  return pill('↓ ' + bytes(st.total_sent) + '  ↑ ' + bytes(st.total_recv), 'c8',
    '↓ — ушло юзеру, ↑ — пришло от него; за всё время канала\n' + carriersTitle(st));
}
function clientCell(c) {
  const st = c.stats;
  if (!st) return pill('—', 'muted');
  if (!st.heard) return pill('не было', 'muted', 'клиент ещё не подключался');
  const now = Date.now() / 1000 - st.heard < 90;
  return pill(now ? 'сейчас' : ago(st.heard), now ? 'c7' : 'muted', st.client ? 'клиент подключён' : 'последний раз слышали ' + ago(st.heard));
}
function signinCell(c) {
  const bad = c.signin || [];
  if (!c.stats && !bad.length) return pill('—', 'muted');
  const login = bad.find((x) => x.state === 'login');
  if (login) return s3('offline', 'Яндекс просит вход с ' + ago(login.since) + ' — свежие куки в пул и пересоздать канал\n' + login.doc, 'нужен вход');
  const down = bad.find((x) => x.state === 'down');
  if (down) return s3('processing', 'не на связи с ' + ago(down.since) + '\n' + down.doc, 'нет связи');
  return s3('online', 'вход оператора в Яндекс жив', 'ок');
}
function coreUseCell(c) {
  if (!c.since) return pill('—', 'muted', c.stats ? null : (c.state === 'running' ? OLD_AGENT : null));
  if (!c.rss) return pill('запущено ' + ago(c.since), 'c6', 'CPU и память не видны (нет /proc)');
  return pill('CPU ' + (c.cpu || 0) + '% · ' + bytes(c.rss), 'c6', 'ядро канала запущено ' + ago(c.since));
}
async function showLog(c) {
  const pre = el('pre', { class: 'log mono', tabindex: '0', 'aria-label': 'Журнал канала' }, el('span', { class: 'muted' }, 'Загружаю…'));
  const load = async () => {
    try {
      const r = await call('GET', BASE + '/channels/' + encodeURIComponent(c.short_uuid) + '/log');
      pre.replaceChildren(...(r.lines.length ? r.lines.map((l) => el('div', {}, l)) : [el('span', { class: 'muted' }, 'Пока пусто.')]));
      pre.scrollTop = pre.scrollHeight;
    } catch (e) {
      if (e instanceof AuthError) return fail(e);
      pre.replaceChildren(el('span', { class: 'muted' }, e.message));
    }
  };
  openDialog('Журнал канала ' + c.channel, [
    el('p', { class: 'hint' }, 'Последние 200 строк ядра канала на ноде ' + (c.node || '?') + ' · юзер ' + c.short_uuid), pre],
    [el('button', { class: 'btn', type: 'button', onclick: load }, 'Обновить'),
     el('button', { class: 'btn', type: 'button', onclick: () => $('#dlg').close() }, 'Закрыть')]);
  load();
}
// Почему канала сейчас нет и что с ним будет дальше.
function showDown(c) {
  const d = c.down;
  const again = !canRun(c) ? 'Все носители канала выключены. Включи хоть один — канал заведётся сразу.'
    : d.kind === 'wait' ? 'Канал заведётся сам, когда освободится аккаунт под доску' + (d.retry ? ', — около ' + at(d.retry) : '') + '. Не хочешь ждать — выбери ему носители без доски.'
    : (d.kind === 'carriers' ? 'Выбери каналу другие носители' + (d.retry ? ' — или {{BRAND}} попробует эти же ещё раз, около ' + at(d.retry) + '. Каждая следующая попытка — вдвое позже, но не реже раза в 6 ч' : '')
      : d.retry ? '{{BRAND}} попробует снова около ' + at(d.retry) : 'Попробуй завести его ещё раз') + '.';
  openDialog('Канал ' + c.channel + ': ' + DOWN[d.kind], [
    el('p', { class: 'hint', style: 'margin-top:0' }, 'Юзер ' + (c.user ? c.user + ' · ' : '') + c.short_uuid + '. Канала нет с ' + at(d.since) +
      (d.at - d.since > 60 ? ', последняя попытка — ' + at(d.at) : '') + '. В подписке у юзера остальные серверы на месте, нет только openflux.'),
    el('pre', { class: 'log mono', tabindex: '0', 'aria-label': 'Почему канала нет' }, d.why),
    el('p', { class: 'note' }, again)],
    [el('button', { class: 'btn', type: 'button', onclick: () => $('#dlg').close() }, 'Закрыть'),
     el('button', { class: 'btn primary', type: 'button', onclick: () => editCarriers(c) }, 'Выбрать носители')]);
}
// Канал на паузе: почему, что с ним сейчас и когда он вернётся или удалится.
function showPaused(c) {
  const p = c.paused;
  const left = [...new Set(['ссылка', ...(c.carriers || []).map((x) => FRESH[x]).filter(Boolean)])].join(', ');
  openDialog('Канал ' + c.channel + ' на паузе', [
    el('p', { class: 'hint', style: 'margin-top:0' }, 'Юзер ' + (c.user ? c.user + ' · ' : '') + c.short_uuid + '. На паузе с ' + at(p.since) +
      (p.why ? ': ' + p.why : ' — канал ему снова положен') + '. В подписке openflux нет, но за каналом остаются: ' + left + '.'),
    p.error ? el('pre', { class: 'log mono', tabindex: '0', 'aria-label': 'Что не вышло' }, (p.why ? 'С ноды ещё не снят: ' : 'Вернуть не вышло: ') + p.error) : '',
    el('p', { class: 'note' }, !p.why ? '{{BRAND}} пробует вернуть его на каждой сверке.'
      : 'Вернётся сам на ближайшей сверке, как только причины не станет, — тот же канал с той же ссылкой. Не вернётся до ' + at(p.delete_at) +
        ' — удалится насовсем (срок — в «Настройках»).')],
    [el('button', { class: 'btn danger', type: 'button', onclick: () => deletePaused(c) }, 'Удалить насовсем'),
     el('button', { class: 'btn', type: 'button', onclick: () => $('#dlg').close() }, 'Закрыть')]);
}
async function deletePaused(c) {
  if (!(await confirmBox('Удалить канал ' + (c.user ? c.user + ' (' + c.short_uuid + ')' : c.short_uuid) + ' насовсем?',
    'Его доска и документ удалятся с аккаунта. Если канал снова будет положен юзеру, заведётся новый — с новой ссылкой.', 'Удалить', true))) return;
  try {
    await call('DELETE', BASE + '/channels/' + encodeURIComponent(c.short_uuid));
    toast('Канал ' + c.short_uuid + ' удалён', 'good');
    await Promise.all([loadChannels(), loadSummary()]);
  } catch (e) { fail(e); }
}
// Постоянные части вкладки (шапка, подсказка, поиск с фильтрами, таблица): перерисовывается
// только их содержимое — поле поиска не теряет фокус, пока список каналов обновляется.
let CH = null;
const CH_EMPTY = { q: '', status: '', node: '', account: '', carrier: '', board: '' };
const STATUS_OPTS = [['', 'состояние: все'], ['online', 'online'], ['processing', 'processing'], ['offline', 'offline'], ['no_carriers', 'без носителей'], ['paused', 'на паузе']];
const BOARD_OPTS = [['', 'доска: все'], ['open', 'жива'], ['down', 'не на связи'], ['closed', 'закрыта'], ['deleted', 'удалена'], ['unchecked', 'не проверялась'], ['none', 'без доски']];
// «не на связи» — ядро канала к доске сейчас не подключено, а слежение ничего плохого о ней не знает.
const boardKey = (c) => (!c.board ? 'none' : c.board.node === 'down' && (!c.board.state || c.board.state === 'open') ? 'down' : c.board.state || 'unchecked');
const distinct = (list) => [...new Set(list.filter(Boolean))].sort((a, b) => a.localeCompare(b, 'ru'));
function channelsUI() {
  if (CH) return CH;
  const search = el('input', { type: 'search', placeholder: 'юзер, shortUuid, канал, нода, аккаунт', value: S.chf.q, 'aria-label': 'Поиск каналов' });
  search.addEventListener('input', () => { S.chf.q = search.value; renderChannels(); });
  const pick = (key, label) => {
    const s = el('select', { 'aria-label': label });
    s.addEventListener('change', () => { S.chf[key] = s.value; renderChannels(); });
    return s;
  };
  const sel = { status: pick('status', 'Состояние'), node: pick('node', 'Нода'), account: pick('account', 'Аккаунт'),
    carrier: pick('carrier', 'Носитель'), board: pick('board', 'Доска') };
  const reset = el('button', { class: 'btn small', type: 'button' }, 'Сбросить');
  reset.addEventListener('click', () => { S.chf = { ...CH_EMPTY }; search.value = ''; renderChannels(); });
  CH = { search, sel, reset, head: el('div', { class: 'bar' }), hint: el('p', { class: 'hint' }),
    bar: el('div', { class: 'bar' }, search, Object.values(sel), reset), body: el('div', {}) };
  $('#tab-channels').replaceChildren(CH.head, CH.hint, CH.bar, CH.body);
  return CH;
}
// Список фильтра: опции меняются, только когда поменялся их набор (иначе открытый список закрылся бы).
function fillSelect(s, opts, key) {
  const sig = JSON.stringify(opts);
  if (s.dataset.sig !== sig) { s.replaceChildren(...opts.map(([v, t]) => el('option', { value: v }, t))); s.dataset.sig = sig; }
  if (!opts.some(([v]) => v === S.chf[key])) S.chf[key] = '';
  s.value = S.chf[key];
}
function channelMatch(c, f) {
  if (f.status && c.status !== f.status) return false;
  if (f.node && c.node !== f.node) return false;
  if (f.account && c.account !== f.account) return false;
  if (f.carrier && !(c.down ? chosen(c) : c.carriers || []).includes(f.carrier)) return false;
  if (f.board && boardKey(c) !== f.board) return false;
  const q = f.q.trim().toLowerCase();
  return !q || [c.user, c.short_uuid, c.channel, c.node, c.account].some((v) => v && String(v).toLowerCase().includes(q));
}
function renderChannels() {
  const ui = channelsUI();
  const all = S.channels || [];
  const f = S.chf;
  ui.hint.textContent = 'Канал заводится сам на сверке каждому юзеру из нужного сквада. Снять доступ — в Remnawave (отключить, дать истечь или убрать из сквада): на ближайшей сверке канал встанет на паузу, а вернёшь доступ — вернётся с той же ссылкой. Поиск — по имени юзера в Remnawave, shortUuid, каналу, ноде и аккаунту.' +
    ' «Доска»: «жива» — ядро канала сидит на ней (или она пускает гостей); «не на связи» — ядро к ней не подключено; «удалена» — Яндекс удалил её: канал на ней не работает, пересоздай его.' +
    ' «Без носителей» — openflux у юзера сейчас нет: причина — кнопка «почему», выбрать другие носители — в столбце «Носители». Перенести канал на другую ноду — в столбце «Нода».';
  fillSelect(ui.sel.status, STATUS_OPTS, 'status');
  fillSelect(ui.sel.node, [['', 'нода: все'], ...distinct(all.map((c) => c.node)).map((n) => [n, n])], 'node');
  fillSelect(ui.sel.account, [['', 'аккаунт: все'], ...distinct(all.map((c) => c.account)).map((a) => [a, a])], 'account');
  fillSelect(ui.sel.carrier, [['', 'носитель: все'], ...CARRIERS.map(([id, name]) => [id, name])], 'carrier');
  fillSelect(ui.sel.board, BOARD_OPTS, 'board');
  const active = !!(f.q.trim() || f.status || f.node || f.account || f.carrier || f.board);
  ui.reset.hidden = !active;
  ui.bar.hidden = !all.length;
  const rows = all.filter((c) => channelMatch(c, f));
  ui.head.replaceChildren(el('h2', {}, 'Каналы'),
    el('span', { class: 'muted' }, !S.channels ? '' : active ? 'показано ' + rows.length + ' из ' + all.length : all.length + ' шт.'),
    el('span', { class: 'grow' }), redoControl(all));
  if (!S.channels) { ui.body.replaceChildren(el('p', { class: 'muted' }, 'Загружаю…')); return; }
  if (!all.length) { ui.body.replaceChildren(el('div', { class: 'empty' }, 'Каналов пока нет.')); return; }
  if (!rows.length) { ui.body.replaceChildren(el('div', { class: 'empty' }, 'Ни один канал не подошёл под поиск и фильтры.')); return; }
  const cols = ['Юзер', 'Канал', 'Нода', 'Аккаунт', 'Носители', 'Доска', 'Состояние', 'Носитель', 'Трафик', 'Клиент', 'Вход', 'Ядро', ''];
  ui.body.replaceChildren(el('div', { class: 'tablewrap' }, el('table', {},
    el('thead', {}, el('tr', {}, cols.map((t) => el('th', { scope: 'col' }, t)))),
    el('tbody', {}, rows.map(channelRow)))));
}
function channelRow(c) {
  const link = el('button', { class: 'btn small', type: 'button', disabled: !!c.down, title: c.down ? 'канала сейчас нет — и ссылки тоже' : null }, 'ссылка');
  link.addEventListener('click', async () => {
    try { copy((await call('GET', BASE + '/channels/' + encodeURIComponent(c.short_uuid) + '/link')).link, link); }
    catch (e) { fail(e); }
  });
  const busy = c.busy || S.busy.has(c.short_uuid);
  const redo = el('button', { class: 'btn small', type: 'button', disabled: busy,
    onclick: () => (c.down && !canRun(c) ? editCarriers(c) : reprovision(c)) }, c.down ? 'завести' : 'пересоздать');
  const log = c.down || c.paused ? el('button', { class: 'btn small', type: 'button', onclick: () => (c.down ? showDown(c) : showPaused(c)) }, 'почему')
    : el('button', { class: 'btn small', type: 'button', disabled: !c.node, onclick: () => showLog(c) }, 'журнал');
  const acts = c.paused ? [log, el('button', { class: 'btn small danger', type: 'button', onclick: () => deletePaused(c) }, 'удалить')] : [log, link, redo];
  return el('tr', {},
    el('td', {}, el('div', { class: 'who' }, c.user ? el('b', {}, c.user) : '', pill(c.short_uuid, 'c1 mono'))),
    el('td', {}, pill(c.channel, 'c2 mono')),
    el('td', {}, nodeCell(c, busy)),
    el('td', {}, c.account ? pill(c.account, 'c4') : pill(c.down || c.paused ? '—' : 'общий из env', 'muted')),
    el('td', {}, carriersCell(c, busy)),
    el('td', {}, boardCell(c)),
    el('td', {}, stateCell(c)),
    el('td', {}, carrierCell(c)),
    el('td', {}, trafficCell(c)),
    el('td', {}, clientCell(c)),
    el('td', {}, signinCell(c)),
    el('td', {}, coreUseCell(c)),
    el('td', { class: 'actions' }, el('div', { class: 'acts' }, acts)));
}
function nodeCell(c, busy) {
  if (!c.node) return pill('—', 'muted');
  if (c.down || c.paused) return pill(c.node, 'c3');
  return el('button', { class: 'pill c3', type: 'button', disabled: busy, title: 'Нажми — перенести канал на другую ноду',
    'aria-label': 'Нода канала ' + c.short_uuid + ': ' + c.node + '. Перенести на другую', onclick: () => moveChannel(c) },
    c.node, el('span', { 'aria-hidden': 'true' }, '✎'));
}
function moveChannel(c) {
  const all = S.nodes || [];
  const from = all.find((n) => n.id === c.node_id);
  const to = all.filter((n) => n.id !== c.node_id).sort((a, b) => b.connected - a.connected || a.channels - b.channels);
  const best = to.find((n) => n.connected);
  const err = el('div', { class: 'err', role: 'alert', hidden: true });
  const go = el('button', { class: 'btn primary', type: 'button', disabled: !best }, 'Перенести');
  const list = el('div', {}, to.map((n) => el('label', { class: 'check', style: 'flex-wrap:wrap' },
    el('input', { type: 'radio', name: 'move-to', value: n.id, checked: n === best, disabled: !n.connected }),
    pill(n.name, 'c3'), s3(n.status, nodeTitle(n)), el('span', { class: 'muted' }, 'каналов: ' + n.channels))));
  go.addEventListener('click', async () => {
    const node = to.find((n) => n.id === Number(list.querySelector('input:checked').value));
    err.hidden = true; go.disabled = true; go.textContent = 'Переношу…';
    try {
      await call('PUT', BASE + '/channels/' + encodeURIComponent(c.short_uuid) + '/node', { node: node.id });
    } catch (e) {
      if (e instanceof AuthError) return fail(e);
      err.textContent = e.message; err.hidden = false; go.disabled = false; go.textContent = 'Перенести';
      return;
    }
    if (go.isConnected) $('#dlg').close();
    toast('Канал ' + (c.user || c.short_uuid) + ' переехал на «' + node.name + '»', 'good');
    await Promise.all([loadChannels(), loadNodes()]).catch(fail);
  });
  openDialog('Перенести канал ' + (c.user || c.short_uuid) + ' на другую ноду', [
    err,
    el('p', { class: 'hint', style: 'margin-top:0' }, 'Сейчас на ноде «' + c.node + '». Доска, документ, комнаты и ключ переедут вместе с каналом' +
      (from && !from.connected ? '. ' : ', связь прервётся на несколько секунд. ') + linkStays()),
    to.length ? list : el('div', { class: 'empty' }, 'Других нод нет. Добавь ноду на вкладке «Ноды».'),
    from && !from.connected && best ? el('p', { class: 'note' }, twice(from)) : ''],
    [el('button', { class: 'btn', type: 'button', onclick: () => $('#dlg').close() }, 'Отмена'), go]);
}
// Пересоздать разом каналы с удалённой доской: очередь идёт на сервере, по одному каналу.
function redoControl(all) {
  const R = S.redo || {};
  if (R.running) {
    const n = R.done + R.failed + R.skipped;
    const what = R.stopping ? 'останавливаю очередь…' : 'пересоздаю каналы с удалённой доской: ' + n + ' из ' + R.total +
      (R.wait_until ? ' · следующий — после паузы, около ' + at(R.wait_until) : R.current ? ' · сейчас ' + R.current : '') +
      (R.failed ? ' · ошибок: ' + R.failed : '');
    return el('span', { class: 'cellrow' },
      status(R.stopping ? 'muted' : 'warning', what, 'Очередь идёт на сервере — страницу можно закрыть. Подробности — в журнале'),
      R.stopping ? '' : el('button', { class: 'btn small', type: 'button', onclick: redoStop }, 'Остановить'));
  }
  const last = R.finished && Date.now() / 1000 - R.finished < 3600
    ? status(R.failed ? 'warning' : 'muted', 'пересоздано ' + R.done + ' из ' + R.total + (R.failed ? ', ошибок: ' + R.failed : '') + ' · ' + ago(R.finished),
      'Последняя очередь пересоздания каналов с удалённой доской; подробности — в журнале')
    : '';
  const dead = all.filter((c) => c.board && c.board.state === 'deleted' && !c.paused && !c.busy && !S.busy.has(c.short_uuid));
  if (!dead.length) return last;
  return el('span', { class: 'cellrow' }, last,
    el('button', { class: 'btn', type: 'button', onclick: () => redoDead(dead) }, 'Пересоздать с удалённой доской: ' + dead.length));
}
async function redoDead(dead) {
  const gap = S.summary ? S.summary.pool_board_gap : 0;
  const who = dead.map((c) => c.user || c.short_uuid);
  const ok = await confirmBox('Пересоздать каналы с удалённой доской: ' + dead.length + '?',
    'По одному, в фоне: канал снимется с ноды и заведётся заново с выбранными ему носителями — новые доска, ' +
    'документ и комнаты, новый ключ; у юзера сменится ссылка со следующим обновлением подписки. ' +
    (gap ? 'Доска на одном аккаунте — не чаще раза в ' + dur(gap) + ': когда все аккаунты на паузе, очередь ждёт, а каналы до своей очереди работают как сейчас. ' : '') +
    'Если под доску годных аккаунтов нет, канал заведётся без неё. ' +
    'Каналы: ' + who.slice(0, 12).join(', ') + (who.length > 12 ? ' и ещё ' + (who.length - 12) : '') + '.', 'Пересоздать');
  if (!ok) return;
  try {
    const r = await call('POST', BASE + '/redo-dead');
    toast(r.busy ? 'Очередь уже идёт' : 'Пересоздаю каналы с удалённой доской: ' + r.total + ' — ход виден здесь и в журнале', 'good');
    await loadChannels();
  } catch (e) { fail(e); }
}
async function redoStop() {
  try { await call('DELETE', BASE + '/redo-dead'); toast('Очередь остановится после текущего канала', 'good'); await loadChannels(); }
  catch (e) { fail(e); }
}
// Доска канала глазами слежения (watch.py): что Доски отвечают гостю про неё.
function boardCell(c) {
  const b = c.board;
  if (!b) return pill('—', 'muted', 'доски в канале нет');
  const h = 'Доска ' + b.hash.slice(0, 8) + '…';
  if (c.paused) return pill('ждёт', 'muted', h + ' остаётся за каналом. {{BRAND}} проверит её, когда канал будет возвращаться: удалена — заведёт новую');
  const made = b.created ? 'создана ' + at(b.created) : 'создана до слежения';
  const seen = b.checked ? 'проверено ' + ago(b.checked) : '';
  if (boardKey(c) === 'down') {
    return el('span', { class: 'cellrow' },
      s3('processing', 'Ядро канала к доске ' + b.hash.slice(0, 8) + '… сейчас не подключено: переподключается — или её удалили. Скажет проверка досок или журнал канала.\n' +
        made + (seen ? ' · ' + seen : ''), 'не на связи'));
  }
  if (!b.state) return pill('не проверялась', 'muted', h + ': слежение ещё не спрашивало о ней Доски');
  if (b.state === 'deleted') {
    return el('span', { class: 'cellrow' },
      s3('offline', h + ' удалена Яндексом (код 250) — обычно вместе с баном аккаунта. Канал на ней не работает: пересоздай его.\n' +
        made + ' · удаление замечено ' + at(b.since), 'удалена'),
      el('span', { class: 'small' }, b.created ? 'прожила не дольше ' + dur(b.since - b.created) : 'замечено ' + at(b.since)));
  }
  if (b.state === 'closed') {
    return el('span', { class: 'cellrow' },
      s3('processing', h + ' есть, но гостей не пускает — ядро в неё не войдёт.\n' + made + (seen ? ' · ' + seen : ''), 'закрыта'),
      el('span', { class: 'small' }, 'с ' + at(b.since)));
  }
  return el('span', { class: 'cellrow' },
    s3('online', b.node === 'up' ? h + ': ядро канала сидит на ней прямо сейчас.\n' + made : h + ' пускает гостей.\n' + made + (seen ? ' · ' + seen : ''), 'жива'),
    el('span', { class: 'small' }, b.created ? 'живёт ' + dur(Date.now() / 1000 - b.created) : seen));
}
async function reprovision(c) {
  const ok = c.down || await confirmBox('Пересоздать канал ' + (c.user ? c.user + ' (' + c.short_uuid + ')' : c.short_uuid) + '?',
    'Канал снимется с ноды и заведётся заново: новые доска, документ и комнаты, новый ключ. У юзера сменится ссылка — подтянется со следующим обновлением подписки. Прежние доска и документ удалятся с аккаунта.', 'Пересоздать');
  if (!ok) return;
  S.busy.add(c.short_uuid); renderChannels();  // если ноды молчат, ответа ждать несколько секунд
  try { await call('POST', BASE + '/channels/' + encodeURIComponent(c.short_uuid) + '/reprovision'); }
  catch (e) { S.busy.delete(c.short_uuid); renderChannels(); return fail(e); }
  toast((c.down ? 'Завожу канал ' : 'Пересоздаю канал ') + c.short_uuid, 'good');
  await watchBusy(c.short_uuid);
}
// Ждём, пока канал заведётся заново (строки нет или она занята — ещё заводится).
async function watchBusy(su) {
  S.busy.add(su); if (S.tab === 'channels') renderChannels();
  try {
    for (let i = 0; i < 80; i++) {
      await new Promise((res) => setTimeout(res, 3000));
      await loadChannels();
      const row = (S.channels || []).find((x) => x.short_uuid === su);
      if (!row || row.busy) continue;
      if (row.down) toast('Канал ' + su + ': ' + DOWN[row.down.kind] + (canRun(row) ? ' — причина по кнопке «почему»' : ''), row.down.kind === 'wait' || !canRun(row) ? 'good' : 'critical');
      break;
    }
  } catch (e) { fail(e); }
  finally { S.busy.delete(su); if (S.tab === 'channels') renderChannels(); loadSummary().catch(() => {}); }
}

// ---- носители канала (ползунки) -------------------------------------------------
function carrierSwitches(selected, onchange) {
  const list = CARRIERS;
  const boxes = {};
  const rows = list.map(([id, name, note]) => {
    const cb = el('input', { type: 'checkbox', role: 'switch', value: id });
    cb.checked = selected.includes(id);
    if (onchange) cb.addEventListener('change', onchange);
    boxes[id] = cb;
    return el('label', { class: 'sw' }, cb, el('span', { class: 'knob', 'aria-hidden': 'true' }),
      el('span', { class: 'what' }, el('b', {}, name), el('small', {}, note)));
  });
  return {
    node: el('div', { class: 'swlist' }, rows),
    picked: () => list.map(([id]) => id).filter((id) => boxes[id].checked),
    set: (ids) => { for (const [id, cb] of Object.entries(boxes)) cb.checked = ids.includes(id); },
    disable: (v) => { for (const cb of Object.values(boxes)) { cb.disabled = v; cb.closest('.sw').classList.toggle('dis', v); } },
  };
}
const sameList = (a, b) => JSON.stringify(a || []) === JSON.stringify(b || []);
function carriersCell(c, busy) {
  if (c.down) {
    const what = canRun(c) ? 'выбрано: ' + (carrierNames(chosen(c)) || 'только direct') : 'все выключены';
    return el('button', { class: 'pill muted', type: 'button', disabled: busy, title: 'Канала сейчас нет; ' + what + (c.own_carriers ? ' (свои)' : ' (по умолчанию)') + '\nНажми — выбрать носители',
      'aria-label': 'Носители канала ' + c.short_uuid + ': канала нет, ' + what, onclick: () => editCarriers(c) },
      'нет · ' + what, el('span', { 'aria-hidden': 'true' }, '✎'));
  }
  if (!c.carriers) return pill('—', 'muted', 'ссылка канала не разобралась');
  if (c.paused) return pill(carrierNames(c.carriers) || 'только direct', 'muted', 'Канал на паузе: вернётся с этими же носителями');
  const want = c.own_carriers || S.defaultCarriers || [];
  const lines = ['В канале: ' + (carrierNames(c.carriers) || 'только direct'),
    c.own_carriers ? 'Свои носители канала: ' + (carrierNames(c.own_carriers) || 'только direct') : 'Носители по умолчанию: ' + (carrierNames(want) || 'только direct')];
  if (!sameList(want, c.carriers)) lines.push('Выбрано не то, что в канале (носитель не создался или поменялся выбор) — применить: пересоздать с выбранными');
  lines.push('Нажми — включить или выключить носители');
  return el('button', { class: 'pill ' + (c.own_carriers ? 'c2' : 'c3'), type: 'button', disabled: busy, title: lines.join('\n'),
    'aria-label': 'Носители канала ' + c.short_uuid + ': ' + (carrierNames(c.carriers) || 'только direct'), onclick: () => editCarriers(c) },
    (carrierNames(c.carriers) || 'только direct') + (sameList(want, c.carriers) ? '' : ' ≠') + (c.own_carriers ? ' · свои' : ''), el('span', { 'aria-hidden': 'true' }, '✎'));
}
function editCarriers(c) {
  const def = S.defaultCarriers || [];
  const cur = c.carriers || [];
  const direct = S.summary ? S.summary.direct : false;
  const useDef = el('input', { type: 'checkbox' });
  useDef.checked = c.own_carriers == null;
  const apply = el('button', { class: 'btn primary', type: 'button' }, 'Пересоздать с ними');
  const note = el('p', { class: 'note' });
  const update = () => {
    if (useDef.checked) sw.set(def);
    sw.disable(useDef.checked);
    const want = useDef.checked ? def : sw.picked();
    const own = useDef.checked ? null : want;
    const nothing = (own == null) === (c.own_carriers == null) && sameList(own, c.own_carriers) && sameList(want, cur);
    const off = !want.length && !direct;  // ни одного носителя: канал снимется, но останется в списке
    apply.disabled = nothing || (off && useDef.checked);
    apply.textContent = off ? 'Выключить все' : c.down ? 'Завести с ними' : 'Пересоздать с ними';
    note.textContent = off && useDef.checked ? 'По умолчанию не выбрано ни одного носителя — выбери их здесь или в «Настройках».'
      : nothing ? (off ? 'Все носители и так выключены.' : 'Канал уже такой.')
      : off ? 'Канал снимется с ноды и останется в списке без носителей: openflux у юзера не будет, пока не включишь хоть один.'
      : (c.down ? 'Канал заведётся с: ' : 'Канал пересоздастся с: ') + (carrierNames(want) || 'только direct') + '. Новое: ' + [...want.map((x) => FRESH[x]).filter(Boolean), 'ключ'].join(', ') + ' — ссылка у юзера сменится со следующим обновлением подписки.' +
        (want.includes('cupsonline') ? ' cups лучше всего работает со свежим ядром на ноде и в приложении.' : '') +
        (want.includes('telemost') ? ' Телемосту нужна Avaca с тем же ядром, что на ноде: старая ' + (want.length > 1 ? 'пойдёт по остальным носителям.' : 'по нему не подключится.') : '') +
        (!want.includes('avito') ? '' : want.length > 1 ? ' Авито сейчас комнат не даёт — канал пойдёт без него.' : ' Авито сейчас комнат не даёт, и канал останется без носителей: выбери ещё что-нибудь.');
  };
  const sw = carrierSwitches(c.own_carriers || def, update);
  useDef.addEventListener('change', update);
  update();
  apply.addEventListener('click', async () => {
    apply.disabled = true;
    const own = useDef.checked ? null : sw.picked();
    try {
      await call('PUT', BASE + '/channels/' + encodeURIComponent(c.short_uuid) + '/carriers', { carriers: own });
    } catch (e) { update(); return fail(e); }
    $('#dlg').close();
    toast((own && !own.length && !direct ? 'Выключаю носители канала ' : c.down ? 'Завожу канал ' : 'Пересоздаю канал ') + c.short_uuid, 'good');
    await watchBusy(c.short_uuid);
  });
  openDialog('Носители канала ' + c.short_uuid, [
    el('p', { class: 'hint', style: 'margin-top:0' }, (c.down ? 'Канала сейчас нет: ' + DOWN[c.down.kind] : 'Сейчас в канале: ' + (carrierNames(cur) || 'только direct')) +
      '. Трафик идёт по живому носителю с наивысшим приоритетом, остальные — запасные.'),
    el('label', { class: 'check' }, useDef, 'Как по умолчанию: ' + (carrierNames(def) || 'только direct') + ' (меняется в «Настройках»)'),
    sw.node, note],
    [el('button', { class: 'btn', type: 'button', onclick: () => $('#dlg').close() }, 'Отмена'), apply]);
}

// ---- пул ---------------------------------------------------------------------
// Что Доски отвечают аккаунту (пишут провижн и слежение): [статус, подпись, пояснение].
const ACC_BOARDS = {
  ok: ['online', 'вход ок', 'Доски пускают аккаунт: под новые доски он берётся'],
  refused: ['offline', 'отказ 403', 'Доски отказывают аккаунту (HTTP 403, код 210) — так выглядит бан. Под новые доски он не берётся, пока проверка не увидит, что его снова пускают'],
  signed_out: ['offline', 'нет входа', 'Доски не видят в куках вход (код 201): сессия протухла. Перезалей куки — удали аккаунт и добавь заново'],
};
function accBoardsCell(a) {
  const v = ACC_BOARDS[a.boards_state];
  // пауза между досками — только у тех, кого без неё взяли бы под доску
  const pause = a.boards_state !== 'refused' && a.boards_state !== 'signed_out' && a.boards_free > Date.now() / 1000
    ? el('span', { class: 'small', title: pauseWhy(S.summary && S.summary.pool_board_gap) + '. Следующую доску на этом аккаунте заведут не раньше' },
      'пауза до ' + at(a.boards_free))
    : '';
  if (!v) {
    const p = pill('не проверялся', 'muted', 'Доски об этом аккаунте ещё не спрашивали — спросит проверка или первая доска на нём');
    return pause ? el('span', { class: 'cellrow' }, p, pause) : p;
  }
  return el('span', { class: 'cellrow' },
    s3(v[0], v[2] + '\nпроверено ' + ago(a.boards_checked), v[1]),
    el('span', { class: 'small' }, 'с ' + at(a.boards_since)), pause);
}
function renderPool() {
  const box = $('#tab-pool');
  const max = S.summary ? S.summary.pool_max_docs : '?';
  const gap = S.summary ? S.summary.pool_board_gap : 0;
  const head = el('div', { class: 'bar' }, el('h2', {}, 'Пул аккаунтов Яндекса'), el('span', { class: 'grow' }),
    el('button', { class: 'btn primary', type: 'button', onclick: addAccountForm }, '+ Добавить аккаунт'));
  const hint = el('p', { class: 'hint' }, 'По кукам оператора для каждого канала создаются своя доска и свой документ' +
    '. До ' + max + ' каналов на аккаунт, новый канал заводится на самом ненагруженном.' +
    ' «Доски» — что Доски отвечают аккаунту при создании доски и при проверке: если отказывают (HTTP 403, код 210 — так выглядит бан) или не видят вход (код 201), под новые доски он не берётся, канал заводится на следующем, а сам аккаунт вернётся, когда Доски снова пустят.' +
    (gap ? ' Между двумя досками на одном аккаунте — пауза ' + dur(gap) + ': если все годные аккаунты на ней, каналы с доской ждут и заводятся на сверке после паузы, а не без доски.' : ''));
  if (!S.accounts) { box.replaceChildren(head, hint, el('p', { class: 'muted' }, 'Загружаю…')); return; }
  const cols = ['Аккаунт', 'Доски', 'Каналов', 'Заведено всего', 'Последний раз', ''];
  const body = !S.accounts.length
    ? el('div', { class: 'empty' }, 'Пул пуст — каналы заводятся на общих доске и документе из env (если они заданы).')
    : el('div', { class: 'tablewrap' }, el('table', {},
        el('thead', {}, el('tr', {}, cols.map((t) => el('th', { scope: 'col' }, t)))),
        el('tbody', {}, S.accounts.map((a) => el('tr', {},
          el('td', {}, el('span', { class: 'cellrow' }, pill(a.label || '#' + a.id, 'c4'), el('span', { class: 'small' }, '#' + a.id))),
          el('td', {}, accBoardsCell(a)),
          el('td', {}, pill(a.active_docs + ' из ' + max, 'c1')),
          el('td', {}, pill(String(a.created_docs), 'c2')),
          el('td', {}, pill(ago(a.last_used), 'c6')),
          el('td', { class: 'actions' }, el('div', { class: 'acts' },
            el('button', { class: 'btn small danger', type: 'button', onclick: () => deleteAccount(a) }, 'удалить'))))))));
  box.replaceChildren(head, hint, body);
}
function addAccountForm() {
  const label = el('input', { type: 'text', placeholder: 'по умолчанию — логин Яндекса из кук', spellcheck: 'false' });
  const ta = el('textarea', { required: true, spellcheck: 'false', placeholder: '# Netscape HTTP Cookie File\n.yandex.ru\tTRUE\t/\tTRUE\t…' });
  const file = el('input', { type: 'file', accept: '.txt,text/plain' });
  file.addEventListener('change', () => {
    const f = file.files && file.files[0];
    if (!f) return;
    const rd = new FileReader();
    rd.onload = () => { ta.value = String(rd.result || ''); };
    rd.readAsText(f);
  });
  const err = el('div', { class: 'err', role: 'alert', hidden: true });
  const form = el('form', { id: 'acc-form' }, err,
    el('label', { class: 'f' }, el('span', {}, 'Метка'), label),
    el('label', { class: 'f' }, el('span', {}, 'cookies.txt из браузера, где выполнен вход в Яндекс (можно полный экспорт — возьмутся только куки yandex.ru)'), ta),
    el('label', { class: 'f' }, el('span', {}, 'или файлом'), file),
    el('p', { class: 'note' }, 'Куки — это вход в аккаунт. Они уходят только в {{BRAND}} по HTTPS и хранятся в его базе.'));
  form.addEventListener('submit', async (ev) => {
    ev.preventDefault();
    err.hidden = true;
    try {
      const r = await call('POST', BASE + '/accounts?' + new URLSearchParams({ label: label.value.trim() }), ta.value);
      ta.value = '';
      $('#dlg').close();
      toast('Аккаунт «' + (r.label || '#' + r.id) + '» добавлен: кук ' + r.cookies + (r.sessionid2 ? '' : ', без sessionid2 — вход может не принять'), r.sessionid2 ? 'good' : 'critical');
      await Promise.all([loadPool(), loadSummary()]);
    } catch (e) {
      if (e instanceof AuthError) return fail(e);
      err.textContent = e.message; err.hidden = false;
    }
  });
  openDialog('Добавить аккаунт в пул', form, [
    el('button', { class: 'btn', type: 'button', onclick: () => $('#dlg').close() }, 'Отмена'),
    el('button', { class: 'btn primary', type: 'submit', form: 'acc-form' }, 'Добавить'),
  ]);
}
async function deleteAccount(a) {
  const extra = a.active_docs ? ' На нём ' + a.active_docs + ' канал(ов): они продолжат работать, но их доски и документы останутся на этом аккаунте.' : '';
  if (!(await confirmBox('Удалить аккаунт «' + (a.label || '#' + a.id) + '»?', 'Куки аккаунта удалятся из пула.' + extra, 'Удалить', true))) return;
  try { await call('DELETE', BASE + '/accounts/' + a.id); toast('Аккаунт удалён', 'good'); await Promise.all([loadPool(), loadSummary()]); }
  catch (e) { fail(e); }
}

// ---- журнал ------------------------------------------------------------------
function renderLog() {
  const box = $('#tab-log');
  let search = box.querySelector('input[type=search]');
  let pre = box.querySelector('pre');
  if (!pre) {
    search = el('input', { type: 'search', placeholder: 'фильтр: nodes, provision, ошибка…', value: S.logFilter, 'aria-label': 'Фильтр журнала' });
    search.addEventListener('input', () => { S.logFilter = search.value; renderLog(); });
    const again = el('button', { class: 'btn', type: 'button', onclick: () => loadLog().catch(fail) }, 'Обновить');
    pre = el('pre', { class: 'log mono', tabindex: '0', 'aria-label': 'Журнал {{BRAND}}' });
    box.replaceChildren(el('div', { class: 'bar' }, el('h2', {}, 'Журнал'), el('span', { class: 'grow' }), search, again),
      el('p', { class: 'hint' }, 'Последние строки {{BRAND}}: сверка, провижн, ядро на нодах, действия из этой страницы. Обновляется каждые 5 секунд.'), pre);
  }
  const f = S.logFilter.trim().toLowerCase();
  const lines = S.log.filter((l) => !f || l.line.toLowerCase().includes(f));
  const stick = pre.scrollTop + pre.clientHeight >= pre.scrollHeight - 30;
  pre.replaceChildren(...(lines.length ? lines.map((l) => el('div', {}, el('span', { class: 't' }, hhmmss(l.t) + '  '), l.line))
    : [el('span', { class: 'muted' }, f ? 'Ничего не нашлось.' : 'Пока пусто: строки появятся с первой сверкой.')]));
  if (stick) pre.scrollTop = pre.scrollHeight;
}

// ---- настройки ---------------------------------------------------------------
function renderSettings() {
  const box = $('#tab-settings');
  const st = S.settings;
  if (!st) { box.replaceChildren(el('div', { class: 'bar' }, el('h2', {}, 'Настройки')), el('p', { class: 'muted' }, 'Загружаю…')); return; }
  box.replaceChildren(el('div', { class: 'bar' }, el('h2', {}, 'Настройки')), squadsBlock(st), carriersBlock(st), boardsBlock(st), pauseBlock(st), nameBlock(st), uaBlock(st));
  if (!S.squads && !S.squadsLoading && !S.squadsError) loadSquads();
}
// Ручки Досок: на сервере секунды, здесь — минуты.
const KNOB_ROWS = [
  ['board_gap', 'Пауза между досками на одном аккаунте', '0 — без паузы', 1],
  ['watch_interval', 'Проверять доски каналов раз в', '0 — только кнопкой «Проверить сейчас»', 1],
  ['watch_account_interval', 'Проверять аккаунты пула раз в', '0 — кнопкой и когда удалена их доска', 5],
];
function boardsBlock(st) {
  const inputs = KNOB_ROWS.map(([key, label, zero, min]) => {
    const k = (st.knobs || {})[key] || { value: 0, env: 0, from: 'env' };
    const input = el('input', { type: 'number', min: '0', max: '1440', step: '1', value: String(Math.round(k.value / 60)), 'aria-label': label + ', минут' });
    const row = el('div', { class: 'knobrow' }, el('span', {}, label), input,
      el('span', { class: 'small' }, 'мин · ' + zero + (min > 1 ? ', иначе от ' + min : '') +
        (k.from === 'env' ? ' · сейчас — из .env' : ' · в .env: ' + (k.env ? dur(k.env) : '0'))));
    return { key, min, input, row };
  });
  const knobs = el('div', { class: 'knobs' }, inputs.map((x) => x.row));
  const err = el('div', { class: 'err', role: 'alert', hidden: true });
  const save = el('button', { class: 'btn primary', type: 'button' }, 'Сохранить');
  save.addEventListener('click', async () => {
    err.hidden = true;
    const body = { knobs: {} };
    for (const { key, min, input } of inputs) {
      const v = Number(input.value);
      if (String(input.value).trim() === '' || !Number.isInteger(v) || v < 0 || v > 1440 || (v && v < min)) {
        err.textContent = 'Минуты — целое число от 0 до 1440' + (min > 1 ? ' (здесь — 0 или от ' + min + ')' : '') + '.';
        err.hidden = false;
        input.focus();
        return;
      }
      body.knobs[key] = v * 60;
    }
    try {
      S.settings = await call('PUT', BASE + '/settings', body);
      toast('Ручки досок сохранены — действуют сразу', 'good');
      renderSettings(); loadSummary().catch(() => {});
    } catch (e) { fail(e); }
  });
  return el('div', { class: 'set' },
    el('h3', {}, 'Доски'),
    el('p', { class: 'hint' }, 'Ручки доски как носителя. Пауза — между двумя досками на одном аккаунте: пачку досок подряд Яндекс принимает за бота. Слежение — как часто узнавать, живы ли доски каналов и пускают ли Доски аккаунты пула. Живую доску панель видит с ноды и Яндекс о ней не спрашивает: к нему она идёт, только когда доска на ноде отвалилась. Действуют сразу, без перезапуска.'),
    knobs, err, el('div', { class: 'bar' }, save));
}
// Сколько хранить канал на паузе: на сервере секунды, здесь — дни.
function pauseBlock(st) {
  const k = (st.knobs || {}).pause_keep || { value: 0, env: 0, from: 'env' };
  const input = el('input', { type: 'number', min: '0', max: '365', step: '1', value: String(Math.round(k.value / 86400)), 'aria-label': 'Хранить канал на паузе, дней' });
  const err = el('div', { class: 'err', role: 'alert', hidden: true });
  const save = el('button', { class: 'btn primary', type: 'button' }, 'Сохранить');
  save.addEventListener('click', async () => {
    const v = Number(input.value);
    err.hidden = String(input.value).trim() !== '' && Number.isInteger(v) && v >= 0 && v <= 365;
    if (!err.hidden) { err.textContent = 'Дни — целое число от 0 до 365.'; input.focus(); return; }
    try {
      S.settings = await call('PUT', BASE + '/settings', { knobs: { pause_keep: v * 86400 } });
      toast('Сохранено — действует со следующей сверки', 'good');
      renderSettings();
    } catch (e) { fail(e); }
  });
  return el('div', { class: 'set' },
    el('h3', {}, 'Канал без подписки'),
    el('p', { class: 'hint' }, 'Кончилась подписка или трафик, юзера отключили или убрали из сквада — канал встаёт на паузу: в подписке и на ноде его нет, но доска, документ и ссылка остаются за ним. Продлили — на ближайшей сверке вернётся тот же канал. Не продлили за этот срок — канал удаляется насовсем, с доской и документом. Канал юзера, удалённого из Remnawave, хранится не дольше суток.'),
    el('div', { class: 'knobs' }, el('div', { class: 'knobrow' }, el('span', {}, 'Хранить канал на паузе'), input,
      el('span', { class: 'small' }, 'дн · 0 — не хранить, удалять сразу' + (k.from === 'env' ? ' · сейчас — из .env' : ' · в .env: ' + Math.round(k.env / 86400))))),
    err, el('div', { class: 'bar' }, save));
}
async function loadSquads() {
  S.squadsLoading = true;
  try { S.squads = (await call('GET', BASE + '/squads')).squads; S.squadsError = null; }
  catch (e) { if (e instanceof AuthError) return fail(e); S.squadsError = e.message; }
  finally { S.squadsLoading = false; if (S.fillSquads) S.fillSquads(); }
}
function squadsBlock(st) {
  const cur = st.squads;
  const some = el('input', { type: 'radio', name: 'sq-mode', value: 'squads' });
  const all = el('input', { type: 'radio', name: 'sq-mode', value: 'all' });
  (cur.mode === 'all' ? all : some).checked = true;
  const list = el('div', { class: 'sqlist' });
  S.fillSquads = () => {
    if (S.squadsError) return list.replaceChildren(el('div', { class: 'err' }, S.squadsError));
    if (!S.squads) return list.replaceChildren(el('span', { class: 'muted' }, 'Загружаю сквады из Remnawave…'));
    if (!S.squads.length) return list.replaceChildren(el('span', { class: 'muted' }, 'В Remnawave нет сквадов.'));
    const sel = new Set(cur.squads);
    list.replaceChildren(...S.squads.map((q) => {
      const cb = el('input', { type: 'checkbox', value: q.uuid, 'data-name': q.name });
      cb.checked = sel.has(q.uuid) || sel.has(q.name);
      return el('label', { class: 'sq' }, cb, pill(q.name, 'c1'), q.members != null ? pill(q.members + ' юз.', 'c6') : '', el('span', { class: 'small mono' }, q.uuid));
    }));
  };
  S.fillSquads();
  const dim = () => list.classList.toggle('dim', all.checked);
  some.addEventListener('change', dim); all.addEventListener('change', dim); dim();
  const save = el('button', { class: 'btn primary', type: 'button' }, 'Сохранить');
  save.addEventListener('click', async () => {
    const mode = all.checked ? 'all' : 'squads';
    const boxes = [...list.querySelectorAll('input[type=checkbox]:checked')];
    if (mode === 'squads' && !boxes.length && !(await confirmBox('Никому не давать openflux?',
      'Ни один сквад не выбран: на ближайшей сверке каналы всех юзеров встанут на паузу.', 'Да, никому', true))) return;
    if (mode === 'all' && cur.mode !== 'all' && !(await confirmBox('Openflux всем активным юзерам?',
      'Канал заведётся каждому активному юзеру панели — на каждого свои доска и документ из пула.', 'Да, всем'))) return;
    try {
      S.settings = await call('PUT', BASE + '/settings', { squads: { mode, squads: boxes.map((b) => b.value), names: boxes.map((b) => b.dataset.name) } });
      toast('Сохранено: применится на ближайшей сверке — или нажми «Сверить сейчас»', 'good');
      renderSettings(); loadSummary().catch(() => {});
    } catch (e) { fail(e); }
  });
  const again = el('button', { class: 'btn', type: 'button' }, 'Обновить список');
  again.addEventListener('click', () => { S.squads = null; S.squadsError = null; S.fillSquads(); loadSquads(); });
  return el('div', { class: 'set' },
    el('h3', {}, 'Кому openflux'),
    el('p', { class: 'hint' }, 'Канал заводится юзеру, если его подписка активна и он хотя бы в одном из выбранных сквадов Remnawave. Сняли сквад — каналы его юзеров встанут на паузу на сверке.'),
    el('label', { class: 'check' }, some, 'Юзерам выбранных сквадов'), list,
    el('label', { class: 'check' }, all, 'Всем активным юзерам панели'),
    cur.from === 'env' ? el('p', { class: 'note' }, 'Сейчас — из .env (TARGET_SQUADS' + (cur.mode === 'all' ? '=* — всем активным' : cur.squads.length ? ': ' + cur.squads.join(', ') : ' пуст — openflux никому, выбери сквады') + '). Сохранишь здесь — дальше будет отсюда.') : '',
    el('div', { class: 'bar' }, save, again));
}
function nameBlock(st) {
  const input = el('input', { type: 'text', maxlength: '64', placeholder: 'пусто — имя канала (u1a2b3c…)', value: st.link_name, spellcheck: 'false' });
  const node = (S.nodes && S.nodes[0] && S.nodes[0].name) || 'nl-1';
  const preview = el('span', {});
  const show = () => { const v = input.value.trim(); preview.replaceChildren(v ? pill(v.split('{node}').join(node), 'c5') : pill('u1a2b3c4d5e6f7a8b', 'muted')); };
  input.addEventListener('input', show); show();
  const save = el('button', { class: 'btn primary', type: 'button' }, 'Сохранить');
  save.addEventListener('click', async () => {
    try {
      S.settings = await call('PUT', BASE + '/settings', { link_name: input.value.trim() });
      toast('Имя сохранено: у юзеров — со следующим обновлением подписки', 'good'); loadSummary().catch(() => {});
    } catch (e) { fail(e); }
  });
  return el('div', { class: 'set' },
    el('h3', {}, 'Имя openflux в подписке'),
    el('p', { class: 'hint' }, 'Так профиль обхода называется в приложении. {node} — имя ноды канала. Меняется сразу у всех: имя переписывается в ссылке при выдаче подписки, каналы не пересоздаются.'),
    el('label', { class: 'f' }, el('span', {}, 'Имя'), input),
    el('div', { class: 'bar' }, el('span', { class: 'muted' }, 'В приложении будет:'), preview), el('div', { class: 'bar' }, save));
}
function carriersBlock(st) {
  const cur = (st.carriers && st.carriers.carriers) || [];
  const save = el('button', { class: 'btn primary', type: 'button' }, 'Сохранить');
  const sw = carrierSwitches(cur, () => { save.disabled = !sw.picked().length && !st.direct; });
  save.addEventListener('click', async () => {
    try {
      S.settings = await call('PUT', BASE + '/settings', { carriers: sw.picked() });
      toast('Носители новых каналов сохранены', 'good'); renderSettings();
    } catch (e) { fail(e); }
  });
  const prios = S.summary && S.summary.priorities ? Object.entries(S.summary.priorities).filter(([k]) => k !== 'error')
    .sort((a, b) => b[1] - a[1]).map(([k]) => NAMES[k] || k).join(' → ') : '';
  return el('div', { class: 'set' },
    el('h3', {}, 'Носители новых каналов'),
    el('p', { class: 'hint' }, 'С какими носителями заводить канал юзеру. Заведённые каналы не меняются — им носители включают в «Каналах» (кнопка в столбце «Носители», канал пересоздастся). ' +
      (prios ? 'Везёт живой носитель с наивысшим приоритетом: ' + prios + '. ' : '') +
      'Паузу между досками и частоту их проверок — в блоке «Доски» ниже. ' +
      (st.carriers && st.carriers.from === 'env' ? 'Сейчас — из .env (OPENFLUX_CARRIERS).' : '')),
    sw.node,
    !cur.length && !st.direct ? el('p', { class: 'note' }, 'Носителей не выбрано, а без direct канал никуда не ведёт: новые каналы не заведутся. Выбери хоть один.') : '',
    el('div', { class: 'bar' }, save));
}
function uaBlock(st) {
  let list = st.ua_markers.slice();
  const pills = el('div', { class: 'bar' });
  const draw = () => pills.replaceChildren(...(list.length ? list.map((m) => {
    const x = el('button', { class: 'btn small', type: 'button', 'aria-label': 'Убрать ' + m, title: 'Убрать' }, '✕');
    x.addEventListener('click', () => { list = list.filter((v) => v !== m); draw(); });
    return el('span', { class: 'cellrow' }, pill(m, 'c2 mono'), x);
  }) : [el('span', { class: 'muted' }, 'никому — openflux не получит ни один клиент')]));
  draw();
  const input = el('input', { type: 'text', maxlength: '64', placeholder: 'метка из User-Agent', spellcheck: 'false' });
  const add = el('button', { class: 'btn', type: 'button' }, 'Добавить');
  add.addEventListener('click', async () => {
    const v = input.value.trim();
    if (v.length < 2 || list.includes(v)) return;
    // метка, которую несёт обычный Happ («Happ», «Android»…), отдала бы openflux всем Happ
    if ('Happ/3.0 (Android) Happ/3.0 (iOS)'.includes(v) && !(await confirmBox('Метка «' + v + '»?',
      'Её содержит User-Agent обычного Happ: openflux получат все Happ, а не только ваш клиент.', 'Всё равно добавить', true))) return;
    list.push(v); input.value = ''; draw();
  });
  const save = el('button', { class: 'btn primary', type: 'button' }, 'Сохранить');
  save.addEventListener('click', async () => {
    try {
      S.settings = await call('PUT', BASE + '/settings', { ua_markers: list });
      toast('Клиенты сохранены — действует сразу', 'good'); renderSettings(); loadSummary().catch(() => {});
    } catch (e) { fail(e); }
  });
  return el('div', { class: 'set' },
    el('h3', {}, 'Клиенты, которым дописывать openflux'),
    el('p', { class: 'hint' }, 'openflux попадает в подписку, только если User-Agent приложения содержит одну из меток (с учётом регистра). Остальные — обычный Happ, v2rayNG, браузер — получают подписку как есть. Avaca шлёт «Avaca/… (Android …) AVACA-Pod», её метка — «AVACA-Pod».'),
    pills, el('div', { class: 'bar' }, input, add), el('div', { class: 'bar' }, save));
}

// ---- вкладки, вход, таймеры -----------------------------------------------------
function showTab(tab) {
  if (!LOADERS[tab]) tab = 'nodes';
  S.tab = tab;
  document.querySelectorAll('.tabs button').forEach((b) => b.setAttribute('aria-selected', String(b.dataset.tab === tab)));
  for (const t of Object.keys(LOADERS)) $('#tab-' + t).hidden = t !== tab;
  delete drawn[tab];
  ({ nodes: renderNodes, channels: renderChannels, pool: renderPool, log: renderLog, settings: renderSettings })[tab]();
  LOADERS[tab]().catch(fail);
  if (location.hash !== '#' + tab) history.replaceState(null, '', '#' + tab);
}
document.querySelectorAll('.tabs button').forEach((b) => b.addEventListener('click', () => showTab(b.dataset.tab)));
window.addEventListener('hashchange', () => { if (S.token && !$('#app').hidden) showTab(location.hash.slice(1)); });

let timers = [];
function startTimers() {
  stopTimers();
  timers.push(setInterval(() => { if (!document.hidden) refresh(); }, 20000));
  timers.push(setInterval(() => { if (!document.hidden && S.tab === 'log') loadLog().catch(fail); }, 5000));
}
function stopTimers() { timers.forEach(clearInterval); timers = []; }

function logout(msg) {
  stopTimers();
  S.token = '';
  try { sessionStorage.removeItem(KEY); localStorage.removeItem(KEY); } catch (e) {}
  $('#app').hidden = true;
  $('#login').hidden = false;
  const err = $('#login-err');
  err.textContent = msg || ''; err.hidden = !msg;
  $('#login-token').value = '';
  $('#login-token').focus();
}
async function enter() {
  await loadSummary();  // заодно проверка токена
  $('#login').hidden = true;
  $('#app').hidden = false;
  showTab((location.hash || '#nodes').slice(1));
  if (S.tab !== 'nodes') loadNodes().catch(fail);
  startTimers();
}
$('#logout').addEventListener('click', () => logout(''));
$('#login-form').addEventListener('submit', async (ev) => {
  ev.preventDefault();
  S.token = $('#login-token').value.trim();
  try {
    await enter();
    const store = $('#login-remember').checked ? localStorage : sessionStorage;
    try { store.setItem(KEY, S.token); } catch (e) {}
  } catch (e) {
    S.token = '';
    const err = $('#login-err');
    err.textContent = e instanceof AuthError ? 'Токен не подошёл.' : e.message;
    err.hidden = false;
  }
});

(async () => {
  try { S.token = sessionStorage.getItem(KEY) || localStorage.getItem(KEY) || ''; } catch (e) { S.token = ''; }
  if (!S.token) return logout('');
  try { await enter(); } catch (e) { logout(e instanceof AuthError ? 'Сохранённый токен больше не подходит.' : e.message); }
})();
</script>
</body>
</html>
"""

PAGE = (_PAGE.replace("{{BRAND_HTML}}", f'<span class="b1">{BRAND[:3]}</span>{BRAND[3:]}')
        .replace("{{BRAND}}", BRAND)
        .replace("{{LOGO_TOP}}", logo("top"))
        .replace("{{LOGO_LOGIN}}", logo("login"))
        .replace("{{FAVICON}}", urllib.parse.quote(logo("ico"))))
