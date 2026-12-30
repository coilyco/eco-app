"""Render the Eco player-activity infographic: portrait US Letter as a PDF and a 300 dpi PNG.

    just eco-infographic --out /tmp/eco-sheet

Reads data/eco_player_hours_baseline.json, so every number on the sheet is computed and none is
typed. The look is eco-app's own (frontend/src/eco-theme.css and its globe icon), and the words are
written for players. Chrome does the rendering. docs/eco-infographic.md.
"""

# ruff: noqa: E501, N806, E731  (one render script: the page is a single HTML and CSS template, its names mirror the CSS)
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SERIES = REPO / "data" / "eco_player_hours_baseline.json"
KIT = REPO / "frontend/src/vendor/coilyco-kit/fonts"
ICON = REPO / "frontend/src/assets/eco-icon.png"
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
    # eco-app's primitives (frontend/src/eco-theme.css): foliage ink and leaf at hue 142, the ocean accent.
    # The meteor amber is left out on purpose, because the site keeps it for the meteor alone.
    INK, FOREST = "#040b04", "#10230e"
    LEAF_D, LEAF, LEAF_L, LEAF_P = "#327f2d", "#60ac59", "#76c06f", "#acd8a8"
    OCEAN, OCEAN_D = "#45aade", "#025f86"
    G16, B14, F10 = mix(LEAF, 0.16), mix(OCEAN, 0.14), mix(FOREST, 0.10)
    FIND = data["day9_day23_finding"]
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

    fmt = lambda v: f"{v:,.0f}"

    # The finding's own numbers are retyped below in plain words, so fail loudly if the file moves on.
    FACTS = " ".join(FIND["numbers"]) + " " + " ".join(FIND["ruled_against"])
    for needle in (
        "largest or second-largest",
        "days 2-34",
        "14 of 15 cases across 4 cycles",
        "median -26%",
        "-8% to +11%",
        "server outages",
        "holidays",
        "meteor timing",
    ):
        if needle not in FACTS:
            raise SystemExit(f"the finding no longer says {needle!r}: rewrite the cause card words")

    # ---- chart ----
    W, H = 1720, 690
    L, R, T, B = 150, 40, 56, 120
    PL, PR = L + 24, W - R - 24
    PT, PB = T, H - B
    YMAX = 320
    x = lambda d: PL + (d - 1) / (XMAX - 1) * (PR - PL)
    y = lambda v: PB - v / YMAX * (PB - PT)
    s = []
    for t in range(0, 301, 50):
        s.append(
            f'<line x1="{L}" x2="{W - R}" y1="{y(t):.1f}" y2="{y(t):.1f}" stroke="{FOREST}" stroke-opacity="{0.6 if t == 0 else 0.22}" stroke-width="{5 if t == 0 else 3}"/>'
        )
        s.append(f'<text x="{L - 18}" y="{y(t) + 12:.1f}" text-anchor="end" class="tk">{t}</text>')
    for d in range(1, XMAX + 1):
        if d == 1 or d % 5 == 0:
            s.append(
                f'<line x1="{x(d):.1f}" x2="{x(d):.1f}" y1="{PB}" y2="{PB + 16}" stroke="{FOREST}" stroke-width="5"/>'
            )
            s.append(
                f'<text x="{x(d):.1f}" y="{PB + 62}" text-anchor="middle" class="tk">{d}</text>'
            )
        else:
            s.append(
                f'<line x1="{x(d):.1f}" x2="{x(d):.1f}" y1="{PB}" y2="{PB + 9}" stroke="{FOREST}" stroke-width="3"/>'
            )
    s.append(
        f'<text x="{(PL + PR) / 2:.0f}" y="{H - 8}" text-anchor="middle" class="ax">Day of the cycle (day 1 is a Friday)</text>'
    )
    s.append(
        f'<text transform="translate(34 {(PT + PB) / 2:.0f}) rotate(-90)" text-anchor="middle" class="ax">Hours played per day</text>'
    )
    half = (PR - PL) / (XMAX - 1) / 2
    for d in SUNMON:
        s.append(
            f'<rect x="{x(d) - half:.1f}" y="{PT}" width="{half * 2:.1f}" height="{PB - PT}" fill="{LEAF}" fill-opacity=".32"/>'
        )
    band_top = " ".join(f"{x(d):.1f},{y(BAND[d]['max']):.1f}" for d in range(1, XMAX + 1))
    band_bot = " ".join(f"{x(d):.1f},{y(BAND[d]['min']):.1f}" for d in range(XMAX, 0, -1))
    s.append(
        f'<polygon points="{band_top} {band_bot}" fill="{OCEAN}" fill-opacity=".30" stroke="{OCEAN_D}" stroke-width="4" stroke-dasharray="2 9" stroke-linecap="round" stroke-linejoin="round"/>'
    )
    mean_pts = " ".join(f"{x(d):.1f},{y(BAND[d]['mean']):.1f}" for d in range(1, XMAX + 1))
    s.append(
        f'<polyline points="{mean_pts}" fill="none" stroke="{OCEAN_D}" stroke-width="10" stroke-dasharray="30 16" stroke-linejoin="round"/>'
    )
    for day in (10, 24):
        gx = x(day)
        s.append(
            f'<line x1="{gx:.1f}" x2="{gx:.1f}" y1="{PT + 20}" y2="{PB}" stroke="{INK}" stroke-width="4" stroke-dasharray="3 12" stroke-linecap="round"/>'
        )
        s.append(
            f'<rect x="{gx - 66:.1f}" y="{PT - 26}" width="132" height="50" rx="25" fill="{INK}"/><text x="{gx:.1f}" y="{PT + 9}" text-anchor="middle" class="bd">Day {day}</text>'
        )
    pts = " ".join(f"{x(i + 1):.1f},{y(v):.1f}" for i, v in enumerate(LOG))
    s.append(
        f'<polyline points="{pts}" fill="none" stroke="#fff" stroke-width="26" stroke-linejoin="round" stroke-linecap="round"/>'
    )
    s.append(
        f'<polyline points="{pts}" fill="none" stroke="{INK}" stroke-width="15" stroke-linejoin="round" stroke-linecap="round"/>'
    )
    for i, v in enumerate(LOG):
        s.append(
            f'<circle cx="{x(i + 1):.1f}" cy="{y(v):.1f}" r="11" fill="#fff" stroke="{INK}" stroke-width="6"/>'
        )
    CHART = f'<svg class="chart" viewBox="0 0 {W} {H}" role="img" aria-label="Hours played per day over the first {XMAX} days of a cycle: cycle 16 so far against the average and range of the three cycles before it. Play dips on days 10 and 24.">{"".join(s)}</svg>'

    def key(kind):
        if kind == "c16":
            return f'<svg viewBox="0 0 150 40"><line x1="12" x2="138" y1="20" y2="20" stroke="#fff" stroke-width="22" stroke-linecap="round"/><line x1="12" x2="138" y1="20" y2="20" stroke="{INK}" stroke-width="14" stroke-linecap="round"/><circle cx="75" cy="20" r="10" fill="#fff" stroke="{INK}" stroke-width="6"/></svg>'
        if kind == "mean":
            return f'<svg viewBox="0 0 150 40"><line x1="6" x2="144" y1="20" y2="20" stroke="{OCEAN_D}" stroke-width="10" stroke-dasharray="30 16"/></svg>'
        if kind == "sun":
            return f'<svg viewBox="0 0 150 40"><rect x="50" y="2" width="50" height="36" fill="{LEAF}" fill-opacity=".32" stroke="{FOREST}" stroke-opacity=".5" stroke-width="2"/></svg>'
        return f'<svg viewBox="0 0 150 40"><rect x="6" y="4" width="138" height="32" fill="{OCEAN}" fill-opacity=".30" stroke="{OCEAN_D}" stroke-width="4" stroke-dasharray="2 9" stroke-linecap="round"/></svg>'

    css = f"""
    @font-face{{font-family:"Chakra Petch";font-weight:700;src:url(fonts/chakra-petch-latin-700-normal.woff2) format("woff2")}}
    @font-face{{font-family:"Roboto";font-weight:400;src:url(fonts/roboto-latin-400-normal.woff2) format("woff2")}}
    @font-face{{font-family:"Roboto";font-weight:700;src:url(fonts/roboto-latin-700-normal.woff2) format("woff2")}}
    @page{{size:8.5in 11in;margin:0}}
    *{{box-sizing:border-box}}
    html,body{{margin:0;background:#fff}}
    .sheet{{width:2000px;height:2588px;transform-origin:0 0;overflow:hidden;position:relative}}
    .ig{{position:relative;display:flex;flex-direction:column;height:100%;font-family:"Roboto",sans-serif;color:{INK};
     background:radial-gradient(circle at 6% 80%,rgba(69,170,222,.16) 0 110px,transparent 112px),radial-gradient(circle at 95% 66%,rgba(96,172,89,.2) 0 140px,transparent 142px),radial-gradient(circle at 50% 97%,rgba(69,170,222,.12) 0 80px,transparent 82px),linear-gradient(180deg,{mix(LEAF, 0.13)} 0%,{mix(OCEAN, 0.15)} 100%);padding-bottom:40px}}
    .ig>*{{flex:none}}.ig p{{margin:0}}
    .ig__head{{display:grid;grid-template-columns:560px 1fr 440px;align-items:center;gap:24px;min-height:190px;padding:26px 56px;color:#fff;background:radial-gradient(circle at 9% 40%,rgba(69,170,222,.30),transparent 26%),radial-gradient(circle at 60% 120%,rgba(96,172,89,.30),transparent 40%),linear-gradient(100deg,{INK} 0%,{FOREST} 100%);border-bottom:8px solid {LEAF}}}
    .ig__brand{{display:flex;align-items:center;gap:24px}}.ig__mark{{width:124px;height:124px;flex:none}}
    .ig__word{{margin:0;font:700 54px/1 "Chakra Petch",sans-serif;color:#fff;white-space:nowrap}}.ig__word span{{color:{LEAF_L}}}
    .ig__tag{{margin:10px 0 0;font:700 21px/1.2 "Chakra Petch",sans-serif;letter-spacing:.22em;text-transform:uppercase;color:{LEAF_P}}}
    .ig__sign{{text-align:center;padding:18px 28px;border:4px solid rgba(118,192,111,.75);border-radius:28px;background:rgba(4,11,4,.45)}}
    .ig__title{{margin:0;font:700 62px/1.05 "Chakra Petch",sans-serif;color:#fff}}
    .ig__sub{{margin:10px 0 0;font:700 21px/1.25 "Chakra Petch",sans-serif;letter-spacing:.07em;text-transform:uppercase;color:{LEAF_P}}}
    .ig__note{{margin:0;font:700 28px/1.25 "Chakra Petch",sans-serif;color:{LEAF_P}}}
    .hero{{margin:34px 56px 0;padding:26px 34px 22px;border:5px solid {LEAF};border-radius:44px;background:#fbfdfa;display:flex;flex-direction:column;align-items:center;gap:12px}}
    .hero h3{{margin:0;font:700 62px/1.05 "Chakra Petch",sans-serif;text-align:center}}
    .pill{{margin:0;padding:8px 26px;border-radius:999px;background:var(--c);font:700 28px/1.1 "Chakra Petch",sans-serif;letter-spacing:.06em;text-transform:uppercase;color:var(--ink);text-align:center}}
    .hero .pill{{--c:{LEAF};--ink:{INK}}}
    .legend{{display:flex;gap:18px 34px;justify-content:center;flex-wrap:wrap;font:700 30px/1.1 "Roboto",sans-serif}}
    .legend span{{display:flex;align-items:center;gap:14px}}.legend svg{{width:120px;height:34px}}
    .chart{{width:100%;height:auto;display:block}}
    .chart .tk{{font:700 34px "Roboto",sans-serif;fill:{INK}}}.chart .ax{{font:700 36px "Chakra Petch",sans-serif;fill:{INK}}}
    .chart .bd{{font:700 30px "Chakra Petch",sans-serif;fill:#fff}}
    .cards{{display:grid;grid-template-columns:repeat(4,1fr);gap:30px;margin:64px 56px 0;padding:0;list-style:none}}
    .card{{position:relative;display:grid;align-content:start;justify-items:center;gap:12px;padding:70px 22px 24px;border:5px solid var(--c);border-radius:40px;background:var(--t);min-width:0}}
    .medal{{position:absolute;top:-48px;left:50%;width:100px;height:100px;margin-left:-50px;border:6px solid var(--c);border-radius:50%;background:{INK};box-shadow:0 6px 0 rgba(4,11,4,.14);object-fit:cover}}
    .card .big{{margin:0;font:700 86px/1 "Chakra Petch",sans-serif;color:{INK};text-align:center;white-space:nowrap}}
    .card .big small{{font-size:40px}}
    .card .pill{{font-size:22px;padding:7px 18px}}
    .card ul{{display:grid;gap:8px;margin:4px 0 0;padding:0;list-style:none;font:400 27px/1.25 "Roboto",sans-serif;text-align:center}}
    .c1{{--c:{LEAF};--t:{G16};--ink:{INK}}}.c2{{--c:{OCEAN};--t:{B14};--ink:{INK}}}.c3{{--c:{LEAF_D};--t:{mix(LEAF_D, 0.12)};--ink:#fff}}.c4{{--c:{FOREST};--t:{F10};--ink:#fff}}
    .find{{margin:36px 56px 0;padding:22px 34px 24px;border:5px solid {OCEAN};border-radius:40px;background:{mix(OCEAN, 0.10)};display:grid;grid-template-columns:1fr 1fr;gap:10px 36px;align-items:start}}
    .find h3{{margin:0;font:700 50px/1.05 "Chakra Petch",sans-serif;grid-column:1/-1}}
    .dr{{display:grid;gap:12px;font:400 29px/1.28 "Roboto",sans-serif}}.dr b{{font-weight:700}}
    .dr .h{{font:700 36px/1.1 "Chakra Petch",sans-serif}}
    .jev{{margin:2px 0 0;padding:12px 20px;border:3px solid {OCEAN_D};border-radius:24px;background:rgba(255,255,255,.75);font:700 27px/1.25 "Roboto",sans-serif}}
    .ig__foot{{display:grid;grid-template-columns:120px 1fr auto;align-items:center;gap:30px;margin:auto 56px 0;padding:22px 34px;border-radius:34px;background:linear-gradient(100deg,{INK},{FOREST});color:#fff}}
    .ig__foot-mark{{width:120px;height:120px}}
    .rem-h{{margin:0 0 6px;font:700 32px/1 "Chakra Petch",sans-serif;color:{LEAF_L}}}
    .rem ul{{display:grid;gap:4px;margin:0;padding:0;list-style:none;font:400 25px/1.28 "Roboto",sans-serif}}
    .rem li::before{{content:"\\25CB";margin-right:.5em;color:{LEAF_L}}}
    .stamp{{margin:12px 0 0;font:400 22px/1.25 "Roboto",sans-serif;letter-spacing:.02em;color:{LEAF_P}}}
    .slogan{{margin:0;max-width:520px;text-align:right;font:700 32px/1.15 "Chakra Petch",sans-serif;color:{LEAF_P}}}
    """

    d10, d24 = drops
    c16_into_10 = d10["c16"]
    body = f"""<div class="sheet"><article class="ig" aria-label="Eco player activity by cycle day">
    <header class="ig__head"><div class="ig__brand"><img class="ig__mark" src="eco-icon.png" alt="" width="124" height="124"><div><p class="ig__word">Eco <span>via Sirens</span></p><p class="ig__tag">Server activity</p></div></div>
    <div class="ig__sign"><h2 class="ig__title">Hours Played per Day</h2><p class="ig__sub">Cycle 16 against the {BAND[1]["n_cycles"]} cycles before it</p></div>
    <p class="ig__note">One person online all day counts as 24 hours.</p></header>

    <section class="hero"><h3>How Busy the Server Is, Day by Day</h3><p class="pill">The first {XMAX} days of a cycle</p>
    <div class="legend"><span>{key("c16")}Cycle 16 so far, days 1 to {n}</span><span>{key("mean")}Average of the {BAND[1]["n_cycles"]} earlier cycles</span><span>{key("band")}Lowest to highest of those cycles</span><span>{key("sun")}Sunday afternoon into Monday</span></div>
    {CHART}</section>

    <ul class="cards">
    <li class="card c1"><img class="medal" src="eco-icon.png" alt=""><p class="big">{fmt(total)}<small> hours</small></p><p class="pill">Played so far</p><ul><li>Cycle 16, days 1 to {n}</li><li>About {avg16:.0f} hours a day</li></ul></li>
    <li class="card c2"><img class="medal" src="eco-icon.png" alt=""><p class="big">{avg16:.0f} <small>vs</small> {past_avg:.0f}</p><p class="pill">Hours a day</p><ul><li>Cycle 16, then the average of the earlier cycles over the same {n} days</li><li>Quieter than that average on {len(below_mean)} of {n} days</li></ul></li>
    <li class="card c3"><img class="medal" src="eco-icon.png" alt=""><p class="big">{len(below)} <small>of</small> {n}</p><p class="pill">Below all earlier</p><ul><li>Days quieter than each of the {BAND[1]["n_cycles"]} earlier cycles was on the same day</li><li>{len(inside)} days landed inside their range, {"none" if not above else len(above)} above it</li></ul></li>
    <li class="card c4"><img class="medal" src="eco-icon.png" alt=""><p class="big" style="font-size:70px;padding-top:8px">{lens[0]}, {lens[1]}, {lens[2]}</p><p class="pill">Days each ran</p><ul><li>The earlier cycles, 13, 14 and 15 in order</li></ul></li>
    </ul>

    <section class="find"><h3>Play Dips on Day 10 and Day 24</h3>
    <div class="dr"><p class="h">What the numbers show</p>
    <p>In all {BAND[1]["n_cycles"]} earlier cycles, day 10 had the biggest or second-biggest one-day drop of days 2 to 34.</p>
    <p>On average, play fell <b>{-pct(d10["m0"], d10["m1"])}%</b> from day 9 to day 10 ({d10["m0"]:.0f} to {d10["m1"]:.0f} hours) and <b>{-pct(d24["m0"], d24["m1"])}%</b> from day 23 to day 24 ({d24["m0"]:.0f} to {d24["m1"]:.0f} hours).</p>
    <p>Cycle 16 fell {-pct(*c16_into_10)}% into day 10 ({c16_into_10[0]:.0f} to {c16_into_10[1]:.0f} hours) and has not reached day 24 yet.</p>
    <p>Across 4 cycles, play dropped on 14 of the 15 times a cycle reached day 3, 10, 17 or 24, by a typical 26%. Other days of the week moved by a typical -8% to +11%.</p></div>
    <div class="dr"><p class="h">Why</p>
    <p><b>The week.</b> Every cycle starts on a Friday, so days {", ".join(map(str, SUNMON[:-1]))} and {SUNMON[-1]} run Sunday afternoon into Monday (Pacific time).</p>
    <p>We checked and ruled out server downtime (0 to 1.5 hours on days 8 to 11 and 22 to 25), holidays (no date repeats), and the meteor's timing.</p>
    <p class="jev">Jev, the Sirens decision model, picked the week as the cause: {PICK_WEEK}, with confidence {PICK_CONF}.</p></div></section>

    <footer class="ig__foot"><img class="ig__foot-mark" src="eco-icon.png" alt="" width="120" height="120">
    <div class="rem"><p class="rem-h">How to read this</p><ul>
    <li>Each dot is one day, counted from the Friday the cycle started. Cycles 13 and 14 are numbered by counting back from 15.</li>
    <li>Earlier cycles can be off by a few hours at the edge of a day. The chart stops at day {XMAX}, where the earlier servers were winding down.</li></ul>
    <p class="stamp">Sources: the server log (cycle 16) and #eco-players join and leave posts (earlier cycles), {READ_ON}.</p></div>
    <p class="slogan">Cycle 16 has been quieter than the earlier average on {len(below_mean)} of {n} days.</p></footer>
    </article></div>"""

    def page(zoom):
        return f'<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Eco via Sirens, hours played per day</title><style>{css}.sheet{{zoom:{zoom}}}</style></head><body>{body}</body></html>'

    return page(1.275), page(0.408)


def build(series: Path, out: Path, chrome: str) -> None:
    png_page, pdf_page = render(json.loads(series.read_text()))
    out = out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    (out / "fonts").mkdir(exist_ok=True)
    for name in FONTS:
        shutil.copy(KIT / f"{name}.woff2", out / "fonts")
    shutil.copy(ICON, out)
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
    p.add_argument("--out", type=Path, required=True, help="directory for the HTML, PDF and PNG")
    p.add_argument("--series", type=Path, default=SERIES)
    p.add_argument("--chrome", default="google-chrome")
    a = p.parse_args()
    build(a.series, a.out, a.chrome)


if __name__ == "__main__":
    main()
