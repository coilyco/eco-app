# Player-hours infographic

One printable sheet of Eco player-hours by cycle day: portrait US Letter, as a PDF and a 2550 by 3300 px PNG (300 dpi).

```
just eco-infographic --website ../website --out /tmp/eco-sheet
```

* **Reads** - [`data/eco_player_hours_baseline.json`](../data/eco_player_hours_baseline.json), the series from the scientist seat's cycle 16 baseline run. Unit: player-hours per cycle day, where one person online all day is 24. Every number on the sheet is computed from it, and the cause card is the file's `day9_day23_finding`.
* **Style** - the Sirens infographic house style of coilyco/website (`seed-infographic.njk`, `seed-ig.scss`). `--website` points at a checkout, and the script copies the three house fonts and the planet mark from it.
* **Renders with** - headless Chrome (`--chrome`, default `google-chrome`). Output also holds the two HTML pages it prints from.
* **Chart** - cycle 16 as a thick solid line, the past-cycle mean dashed, the lowest to highest past cycle as a dotted band, days 1 to 40. It holds in greyscale. The shaded columns are cycle days that run Sunday afternoon into Monday (Pacific), every cycle starting on a Friday, and A and B mark days 10 and 24.
* **Not plotted as drawn** - the series' `do_not_plot_as_drawn` list governs: cycle 16 is the server-log line, day 19 is partial and left out, and the band stops at day 40.
* **Mark** - the SEED planet mark, because no Eco mark exists. Swap it when one does.
* **Refresh** - replace the series file with a newer read, run the verb, and read the PNG before sending it.

The sheet does not fit the website's `infographics.yaml` layout, whose kinds are steps, cards and columns with no chart.
