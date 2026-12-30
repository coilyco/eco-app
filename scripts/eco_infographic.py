"""Render the Sirens Eco player-hours infographic: portrait US Letter as PDF and a 300 dpi PNG.

    just eco-infographic --website ../website --out /tmp/eco-sheet

Reads the series in data/eco_player_hours_baseline.json, so every number on the sheet is computed
and none is typed. The house style is the website repo's seed infographic, whose fonts and mark are
copied from --website. Chrome does the rendering. docs/eco-infographic.md.
"""

# ruff: noqa: E501, N806, E731  (one render script: the page is a single HTML and CSS template, its names mirror the CSS)
from __future__ import annotations

import argparse
import html
import json
import re
import shutil
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SERIES = REPO / "data" / "eco_player_hours_baseline.json"
FONTS = ("roboto-latin-400-normal", "roboto-latin-700-normal", "chakra-petch-latin-700-normal")
XMAX = 40  # past about day 40 the band is a winding-down server, so the chart stops there


def mix(hexc: str, amt: float) -> str:
    h = hexc.lstrip("#")
    r, g, b = (int(h[i : i + 2], 16) for i in (0, 2, 4))
    r, g, b = (round(c * amt + 255 * (1 - amt)) for c in (r, g, b))
    return f"#{r:02x}{g:02x}{b:02x}"


def _pick(text: str, word: str) -> str:
    """The number after `word` in the cause_pick string, failing loudly if the finding changes shape."""
    m = re.search(rf"{word} ([\d.]+)", text)
    if m is None:
        raise SystemExit(f"cause_pick has no '{word} <number>': {text!r}")
    return m.group(1)


def render(data: dict) -> tuple[str, str]:
    """Return the PNG page (2550 by 3300 px) and the PDF page (Letter), both from one body."""
    VIOLET = "#643de9"
    TEAL, GREEN, PERI, NAVY, DEEP, DEEPER, DEEPEST = (
        "#72cad0",
        "#66dd8a",
        "#829ae9",
        "#1e2953",
        "#180848",
        "#0e0738",
        "#0b0528",
    )
    G16, P14, N10, D8 = mix(GREEN, 0.16), mix(PERI, 0.14), mix(NAVY, 0.10), mix(DEEP, 0.08)
    FIND = data["day9_day23_finding"]
    c16 = data["cycle16"]
    gaps = [
        (i + 1, a - b)
        for i, (a, b) in enumerate(
            zip(
                c16["server_log_player_hours_by_day"],
                c16["discord_player_hours_by_day"],
                strict=False,
            )
        )
        if a - b >= 5
    ]
    DISCORD_GAP = (
        "Discord reads "
        + " and ".join(f"{g:.1f} h" for _, g in gaps)
        + " low on day"
        + ("s " if len(gaps) > 1 else " ")
        + " and ".join(str(i) for i, _ in gaps)
        + "."
        if gaps
        else "Discord and the server log agree within 5 h on every day."
    )
    START_ON = c16["start_utc"][:10]
    READ_ON = "read " + re.search(r"read (\d{4}-\d{2}-\d{2})", data["source"]).group(1)  # type: ignore[union-attr]
    SUNMON = list(range(3, 41, 7))
    PICK_WEEK = _pick(FIND["cause_pick"], "week")
    PICK_CONF = _pick(FIND["cause_pick"], "confidence")
    LOG = data["cycle16"]["server_log_player_hours_by_day"]
    BAND = {r["day"]: r for r in data["past_mean_band"]}
    CYC = data["past_cycles"]

    # ---- numbers, all derived ----
    n = len(LOG)
    total = sum(LOG)
    avg16 = total / n
    past_avg = sum(BAND[i]["mean"] for i in range(1, n + 1)) / n
    below = [i + 1 for i, v in enumerate(LOG) if v < BAND[i + 1]["min"]]
    inside = [i + 1 for i, v in enumerate(LOG) if BAND[i + 1]["min"] <= v <= BAND[i + 1]["max"]]
    above = [i + 1 for i, v in enumerate(LOG) if v > BAND[i + 1]["max"]]
    below_mean = [i + 1 for i, v in enumerate(LOG) if v < BAND[i + 1]["mean"]]
    lens = data["headlines"]["past_cycle_lengths_days"]

    def pct(a, b):
        return round((b - a) / a * 100)

    drops = []
    for day in (9, 23):
        m0, m1 = BAND[day]["mean"], BAND[day + 1]["mean"]
        per = [(c["player_hours_by_day"][day - 1], c["player_hours_by_day"][day]) for c in CYC]
        drops.append(
            dict(day=day, m0=m0, m1=m1, per=per, c16=(LOG[day - 1], LOG[day]) if day < n else None)
        )
    assert isinstance(FIND, dict), "finding has not landed"

    def sentence(t):
        # the house voice has no semicolons: split on them and start each part as its own sentence
        parts = [p.strip() for p in t.split(";")]
        return (
            " ".join(
                (p[0].upper() + p[1:]) if i else p if p.endswith(".") else p + "."
                for i, p in enumerate(parts)
            )
            if len(parts) > 1
            else t
        )

    fmt = lambda v: f"{v:,.0f}"
    f1 = lambda v: f"{v:,.1f}"

    # ---- chart ----
    W, H = 1720, 740
    L, R, T, B = 150, 40, 56, 120
    PL, PR = L + 24, W - R - 24
    PT, PB = T, H - B
    YMAX = 320
    x = lambda d: PL + (d - 1) / (XMAX - 1) * (PR - PL)
    y = lambda v: PB - v / YMAX * (PB - PT)
    s = []
    for t in range(0, 301, 50):
        s.append(
            f'<line x1="{L}" x2="{W - R}" y1="{y(t):.1f}" y2="{y(t):.1f}" stroke="{NAVY}" stroke-opacity="{0.55 if t == 0 else 0.22}" stroke-width="{5 if t == 0 else 3}"/>'
        )
        s.append(f'<text x="{L - 18}" y="{y(t) + 12:.1f}" text-anchor="end" class="tk">{t}</text>')
    for d in range(1, XMAX + 1):
        if d == 1 or d % 5 == 0:
            s.append(
                f'<line x1="{x(d):.1f}" x2="{x(d):.1f}" y1="{PB}" y2="{PB + 16}" stroke="{NAVY}" stroke-width="5"/>'
            )
            s.append(
                f'<text x="{x(d):.1f}" y="{PB + 62}" text-anchor="middle" class="tk">{d}</text>'
            )
        else:
            s.append(
                f'<line x1="{x(d):.1f}" x2="{x(d):.1f}" y1="{PB}" y2="{PB + 9}" stroke="{NAVY}" stroke-width="3"/>'
            )
    s.append(
        f'<text x="{(PL + PR) / 2:.0f}" y="{H - 8}" text-anchor="middle" class="ax">Day of cycle</text>'
    )
    s.append(
        f'<text transform="translate(34 {(PT + PB) / 2:.0f}) rotate(-90)" text-anchor="middle" class="ax">Player-hours per day</text>'
    )
    # Sunday afternoon into Monday (Pacific) days: every cycle starts on a Friday, so day 3 + 7k (finding in series.json)
    SUNMON = [d for d in range(3, XMAX + 1, 7)]
    half = (PR - PL) / (XMAX - 1) / 2
    for d in SUNMON:
        s.append(
            f'<rect x="{x(d) - half:.1f}" y="{PT}" width="{half * 2:.1f}" height="{PB - PT}" fill="{VIOLET}" fill-opacity=".14"/>'
        )
    for letter, day in (("A", 10), ("B", 24)):
        gx = x(day)
        s.append(
            f'<line x1="{gx:.1f}" x2="{gx:.1f}" y1="{PT + 34}" y2="{PB}" stroke="{DEEPEST}" stroke-width="4" stroke-dasharray="3 12" stroke-linecap="round"/>'
        )
        s.append(
            f'<circle cx="{gx:.1f}" cy="{PT + 6}" r="26" fill="{DEEPEST}"/><text x="{gx:.1f}" y="{PT + 19}" text-anchor="middle" class="bd">{letter}</text>'
        )
    band_top = " ".join(f"{x(d):.1f},{y(BAND[d]['max']):.1f}" for d in range(1, XMAX + 1))
    band_bot = " ".join(f"{x(d):.1f},{y(BAND[d]['min']):.1f}" for d in range(XMAX, 0, -1))
    s.append(
        f'<polygon points="{band_top} {band_bot}" fill="{PERI}" fill-opacity=".34" stroke="{NAVY}" stroke-width="4" stroke-dasharray="2 9" stroke-linecap="round" stroke-linejoin="round"/>'
    )
    mean_pts = " ".join(f"{x(d):.1f},{y(BAND[d]['mean']):.1f}" for d in range(1, XMAX + 1))
    s.append(
        f'<polyline points="{mean_pts}" fill="none" stroke="{NAVY}" stroke-width="10" stroke-dasharray="30 16" stroke-linejoin="round"/>'
    )
    pts = " ".join(f"{x(i + 1):.1f},{y(v):.1f}" for i, v in enumerate(LOG))
    s.append(
        f'<polyline points="{pts}" fill="none" stroke="#fff" stroke-width="26" stroke-linejoin="round" stroke-linecap="round"/>'
    )
    s.append(
        f'<polyline points="{pts}" fill="none" stroke="{DEEPEST}" stroke-width="15" stroke-linejoin="round" stroke-linecap="round"/>'
    )
    for i, v in enumerate(LOG):
        s.append(
            f'<circle cx="{x(i + 1):.1f}" cy="{y(v):.1f}" r="11" fill="#fff" stroke="{DEEPEST}" stroke-width="6"/>'
        )
    CHART = f'<svg class="chart" viewBox="0 0 {W} {H}" role="img" aria-label="Player-hours per cycle day, cycle 16 against the past cycles, days 1 to {XMAX}">{"".join(s)}</svg>'

    def key(kind):
        if kind == "c16":
            return f'<svg viewBox="0 0 150 40"><line x1="12" x2="138" y1="20" y2="20" stroke="#fff" stroke-width="22" stroke-linecap="round"/><line x1="12" x2="138" y1="20" y2="20" stroke="{DEEPEST}" stroke-width="14" stroke-linecap="round"/><circle cx="75" cy="20" r="10" fill="#fff" stroke="{DEEPEST}" stroke-width="6"/></svg>'
        if kind == "mean":
            return f'<svg viewBox="0 0 150 40"><line x1="6" x2="144" y1="20" y2="20" stroke="{NAVY}" stroke-width="10" stroke-dasharray="30 16"/></svg>'
        if kind == "sun":
            return f'<svg viewBox="0 0 150 40"><rect x="50" y="2" width="50" height="36" fill="{VIOLET}" fill-opacity=".14" stroke="{NAVY}" stroke-opacity=".4" stroke-width="2"/></svg>'
        return f'<svg viewBox="0 0 150 40"><rect x="6" y="4" width="138" height="32" fill="{PERI}" fill-opacity=".34" stroke="{NAVY}" stroke-width="4" stroke-dasharray="2 9" stroke-linecap="round"/></svg>'

    css = f"""
    @font-face{{font-family:"Chakra Petch";font-weight:700;src:url(fonts/chakra-petch-latin-700-normal.woff2) format("woff2")}}
    @font-face{{font-family:"Roboto";font-weight:400;src:url(fonts/roboto-latin-400-normal.woff2) format("woff2")}}
    @font-face{{font-family:"Roboto";font-weight:700;src:url(fonts/roboto-latin-700-normal.woff2) format("woff2")}}
    @page{{size:8.5in 11in;margin:0}}
    *{{box-sizing:border-box}}
    html,body{{margin:0;background:#fff}}
    .sheet{{width:2000px;height:2588px;transform-origin:0 0;overflow:hidden;position:relative}}
    .ig{{--seed-accent:{PERI};--seed-green:{GREEN};position:relative;display:flex;flex-direction:column;height:100%;font-family:"Roboto",sans-serif;color:{DEEPEST};
     background:radial-gradient(circle at 7% 82%,rgba(114,202,208,.16) 0 90px,transparent 92px),radial-gradient(circle at 93% 70%,rgba(100,61,233,.1) 0 120px,transparent 122px),radial-gradient(circle at 50% 96%,rgba(114,202,208,.14) 0 70px,transparent 72px),linear-gradient(180deg,{mix(GREEN, 0.12)} 0%,{mix(PERI, 0.16)} 100%);padding-bottom:40px}}
    .ig>*{{flex:none}}.ig p{{margin:0}}
    .ig__head{{display:grid;grid-template-columns:540px 1fr 460px;align-items:center;gap:24px;min-height:190px;padding:26px 56px;color:#fff;background:radial-gradient(circle at 12% 30%,rgba(114,202,208,.24),transparent 40%),linear-gradient(100deg,{DEEPER} 0%,{DEEP} 55%,{DEEP} 100%);border-bottom:8px solid {TEAL}}}
    .ig__brand{{display:flex;align-items:center;gap:22px}}.ig__mark{{width:160px;height:auto;flex:none}}
    .ig__word{{margin:0;font:700 56px/1 "Chakra Petch",sans-serif;color:{PERI};white-space:nowrap}}.ig__word span{{color:{GREEN}}}
    .ig__tag{{margin:8px 0 0;font:700 21px/1.2 "Chakra Petch",sans-serif;letter-spacing:.22em;text-transform:uppercase;color:{TEAL}}}
    .ig__sign{{text-align:center;padding:18px 28px;border:4px solid rgba(114,202,208,.7);border-radius:28px;background:rgba(11,5,40,.35)}}
    .ig__title{{margin:0;font:700 62px/1.05 "Chakra Petch",sans-serif;color:#fff}}
    .ig__sub{{margin:10px 0 0;font:700 21px/1.25 "Chakra Petch",sans-serif;letter-spacing:.07em;text-transform:uppercase;color:{TEAL}}}
    .ig__note{{margin:0;font:700 26px/1.25 "Chakra Petch",sans-serif;color:{PERI}}}
    .hero{{margin:34px 56px 0;padding:26px 34px 22px;border:5px solid {GREEN};border-radius:44px;background:{G16};display:flex;flex-direction:column;align-items:center;gap:12px}}
    .hero h3{{margin:0;font:700 62px/1.05 "Chakra Petch",sans-serif;text-align:center}}
    .pill{{margin:0;padding:8px 26px;border-radius:999px;background:var(--c);font:700 28px/1.1 "Chakra Petch",sans-serif;letter-spacing:.06em;text-transform:uppercase;color:var(--ink);text-align:center}}
    .hero .pill{{--c:{GREEN};--ink:{DEEPEST}}}
    .legend{{display:flex;gap:18px 34px;justify-content:center;flex-wrap:wrap;font:700 30px/1.1 "Roboto",sans-serif}}
    .legend span{{display:flex;align-items:center;gap:14px}}.legend svg{{width:120px;height:34px}}
    .chart{{width:100%;height:auto;display:block}}
    .chart .tk{{font:700 34px "Roboto",sans-serif;fill:{DEEPEST}}}.chart .ax{{font:700 36px "Chakra Petch",sans-serif;fill:{DEEPEST}}}
    .chart .bd{{font:700 30px "Chakra Petch",sans-serif;fill:#fff}}.chart .lb{{font:700 44px "Chakra Petch",sans-serif;fill:{DEEPEST}}}.chart .lb2{{font:700 34px "Roboto",sans-serif;fill:{DEEPEST}}}
    .cards{{display:grid;grid-template-columns:repeat(4,1fr);gap:30px;margin:70px 56px 0;padding:0;list-style:none}}
    .card{{position:relative;display:grid;align-content:start;justify-items:center;gap:12px;padding:70px 22px 24px;border:5px solid var(--c);border-radius:40px;background:var(--t);min-width:0}}
    .medal{{position:absolute;top:-44px;left:50%;width:96px;height:96px;padding:14px;margin-left:-48px;border:6px solid var(--c);border-radius:50%;background:{DEEPEST};box-shadow:0 6px 0 rgba(11,5,40,.14)}}
    .card .big{{margin:0;font:700 86px/1 "Chakra Petch",sans-serif;color:{DEEPEST};text-align:center;white-space:nowrap}}
    .card .big small{{font-size:40px}}
    .card .pill{{font-size:22px;padding:7px 18px}}
    .card ul{{display:grid;gap:8px;margin:4px 0 0;padding:0;list-style:none;font:400 27px/1.25 "Roboto",sans-serif;text-align:center}}
    .c1{{--c:{GREEN};--t:{G16};--ink:{DEEPEST}}}.c2{{--c:{PERI};--t:{P14};--ink:{DEEPEST}}}.c3{{--c:{NAVY};--t:{N10};--ink:#fff}}.c4{{--c:{DEEP};--t:{D8};--ink:#fff}}
    .find{{margin:36px 56px 0;padding:22px 34px 24px;border:5px solid {PERI};border-radius:40px;background:{P14};display:grid;grid-template-columns:1fr 1fr;gap:10px 36px;align-items:start}}
    .find h3{{margin:0;font:700 50px/1.05 "Chakra Petch",sans-serif;grid-column:1/-1;display:flex;gap:22px;align-items:center}}
    .find .pill{{--c:{PERI};--ink:{DEEPEST};font-size:24px}}
    .dr{{display:grid;gap:10px;font:400 29px/1.28 "Roboto",sans-serif}}.dr b{{font-weight:700}}
    .dr .tag{{display:inline-grid;place-items:center;width:46px;height:46px;border-radius:50%;background:{DEEPEST};color:#fff;font:700 28px/1 "Chakra Petch",sans-serif;margin-right:12px}}
    .dr .h{{font:700 36px/1.1 "Chakra Petch",sans-serif;display:flex;align-items:center}}
    .pk{{font-weight:700}}
    .pend{{grid-column:1/-1;margin:2px 0 0;padding:14px 22px;border:3px dashed {NAVY};border-radius:26px;background:rgba(255,255,255,.7);font:700 29px/1.25 "Chakra Petch",sans-serif;color:{DEEP}}}
    .find .spacer{{display:none}}
    .ig__foot{{display:grid;grid-template-columns:130px 1fr auto;align-items:center;gap:30px;margin:auto 56px 0;padding:22px 34px;border-radius:34px;background:linear-gradient(100deg,{DEEPER},{DEEP});color:#fff}}
    .ig__foot-mark{{width:130px;height:auto}}
    .rem-h{{margin:0 0 6px;font:700 32px/1 "Chakra Petch",sans-serif;color:{TEAL}}}
    .rem ul{{display:grid;gap:4px;margin:0;padding:0;list-style:none;font:400 25px/1.28 "Roboto",sans-serif}}
    .rem li::before{{content:"\\25CB";margin-right:.5em;color:{TEAL}}}
    .stamp{{margin:12px 0 0;font:400 22px/1 "Roboto",sans-serif;letter-spacing:.04em;color:{PERI}}}
    .slogan{{margin:0;max-width:470px;text-align:right;font:700 32px/1.15 "Chakra Petch",sans-serif;color:{PERI}}}
    """

    body = f"""<div class="sheet"><article class="ig" aria-label="Eco player-hours by cycle day">
    <header class="ig__head"><div class="ig__brand"><img class="ig__mark" src="seed-mark-dark.svg" alt="" width="160" height="81"><div><p class="ig__word">Sirens <span>Eco</span></p><p class="ig__tag">Player-hours baseline</p></div></div>
    <div class="ig__sign"><h2 class="ig__title">Eco Player-Hours by Cycle Day</h2><p class="ig__sub">Cycle 16 against three past cycles</p></div>
    <p class="ig__note">One person online all day is 24 player-hours.</p></header>

    <section class="hero"><h3>Player-Hours Per Day</h3><p class="pill">Days 1 to {XMAX} of the cycle</p>
    <div class="legend"><span>{key("c16")}Cycle 16, days 1 to {n}</span><span>{key("mean")}Mean of {BAND[1]["n_cycles"]} past cycles</span><span>{key("band")}Lowest to highest past cycle</span><span>{key("sun")}Sunday afternoon into Monday</span></div>
    {CHART}</section>

    <ul class="cards">
    <li class="card c1"><img class="medal" src="seed-mark-dark.svg" alt=""><p class="big">{fmt(total)}<small> h</small></p><p class="pill">Cycle 16 total</p><ul><li>Days 1 to {n}, server log</li><li>{avg16:.0f} h a day on average</li></ul></li>
    <li class="card c2"><img class="medal" src="seed-mark-dark.svg" alt=""><p class="big">{avg16:.0f} <small>vs</small> {past_avg:.0f}</p><p class="pill">Hours a day, days 1 to {n}</p><ul><li>Cycle 16, then the past cycles' mean</li><li>Cycle 16 is under that mean on {len(below_mean)} of {n} days</li></ul></li>
    <li class="card c3"><img class="medal" src="seed-mark-dark.svg" alt=""><p class="big">{len(below)} <small>of</small> {n}</p><p class="pill">Days below past range</p><ul><li>{len(inside)} days inside, {len(above)} above</li><li>Range is the lowest to highest of {BAND[1]["n_cycles"]} past cycles</li></ul></li>
    <li class="card c4"><img class="medal" src="seed-mark-dark.svg" alt=""><p class="big" style="font-size:70px;padding-top:8px">{lens[0]}, {lens[1]}, {lens[2]}</p><p class="pill">Past cycle lengths, days</p><ul><li>Cycles 13, 14 and 15, in order</li><li>Cycles 13 and 14 are numbered by counting back</li></ul></li>
    </ul>

    <section class="find"><h3>Drops Land on Days 10 and 24 <span class="pill">Finding</span></h3>
    <div class="dr"><p class="h"><span class="tag">A</span><span class="tag">B</span>What the series shows</p>
    {"".join(f"<p>{html.escape(sentence(t))}</p>" for t in FIND["numbers"])}
    <p>Mean of {BAND[1]["n_cycles"]} past cycles: <b>{f1(drops[0]["m0"])} h to {f1(drops[0]["m1"])} h</b> from day 9 to 10, <b>{f1(drops[1]["m0"])} h to {f1(drops[1]["m1"])} h</b> from day 23 to 24.</p></div>
    <div class="dr"><p class="h">The cause</p>
    <p><b>The week.</b> Every cycle starts on a Friday, so days {", ".join(map(str, SUNMON[:-1]))} and {SUNMON[-1]} run Sunday afternoon into Monday (Pacific).</p>
    <p>Ruled out: {html.escape(", ".join(FIND["ruled_against"]))}.</p>
    <p class="pk">Cause pick, {html.escape(FIND["cause_pick"].split(":")[0])}: week {PICK_WEEK}, confidence {PICK_CONF}.</p></div></section>

    <footer class="ig__foot"><img class="ig__foot-mark" src="seed-mark-dark.svg" alt="" width="130" height="66">
    <div class="rem"><p class="rem-h">Reminders</p><ul>
    <li>Cycle 16 is the server log. {DISCORD_GAP}</li>
    <li>Past-cycle day boundaries can be a few hours off. The band stops at day {XMAX}, where a winding-down server starts.</li></ul>
    <p class="stamp">Source Discord #eco-players and the server log // {READ_ON} // cycle 16 started {START_ON}</p></div>
    <p class="slogan">Cycle 16 has run below the past mean on {len(below_mean)} of {n} days.</p></footer>
    </article></div>"""

    def page(zoom):
        return f'<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Sirens Eco player-hours</title><style>{css}.sheet{{zoom:{zoom}}}</style></head><body>{body}</body></html>'

    return page(1.275), page(0.408)


def build(series: Path, website: Path, out: Path, chrome: str) -> None:
    png_page, pdf_page = render(json.loads(series.read_text()))
    out = out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    (out / "fonts").mkdir(exist_ok=True)
    for name in FONTS:
        shutil.copy(website / "packages/kit/vendor/fonts" / f"{name}.woff2", out / "fonts")
    shutil.copy(website / "src/seed-app/brand/seed-mark-dark.svg", out)
    (out / "eco.png.html").write_text(png_page)
    (out / "eco.pdf.html").write_text(pdf_page)
    common = [chrome, "--headless=new", "--no-sandbox", "--disable-gpu"]
    subprocess.run(
        [
            *common,
            "--hide-scrollbars",
            "--force-device-scale-factor=1",
            "--window-size=2550,3300",
            f"--screenshot={out / 'eco-letter-300dpi.png'}",
            (out / "eco.png.html").as_uri(),
        ],
        check=True,
    )
    subprocess.run(
        [
            *common,
            "--no-pdf-header-footer",
            f"--print-to-pdf={out / 'eco-letter.pdf'}",
            (out / "eco.pdf.html").as_uri(),
        ],
        check=True,
    )


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument(
        "--website",
        type=Path,
        required=True,
        help="a coilyco/website checkout, for the house fonts and mark",
    )
    p.add_argument("--out", type=Path, required=True, help="directory for the HTML, PDF and PNG")
    p.add_argument("--series", type=Path, default=SERIES)
    p.add_argument("--chrome", default="google-chrome")
    a = p.parse_args()
    build(a.series, a.website, a.out, a.chrome)


if __name__ == "__main__":
    main()
