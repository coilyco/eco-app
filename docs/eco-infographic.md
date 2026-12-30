# Player-activity infographic

One printable sheet of Eco hours played per cycle day: portrait US Letter, as a PDF and a 2550 by 3300 px PNG (300 dpi).

```
just eco-infographic --out /tmp/eco-sheet
```

* **Reads** - [`data/eco_player_hours_baseline.json`](../data/eco_player_hours_baseline.json), the series from the scientist seat's cycle 16 baseline run. Unit: player-hours per cycle day, where one person online all day is 24. Every number on the sheet is computed from it. The cause card retypes the file's `day9_day23_finding` in plain words, and the script stops if the finding stops saying what the words rely on.
* **Look** - Eco's own, not SEED's: the foliage ink, leaf green and ocean blue of [`eco-theme.css`](../frontend/src/eco-theme.css), the globe icon from the site header, and the kit's Chakra Petch and Roboto. The meteor amber stays off the sheet, as on the site. The infographic skill in coilyco/website (`coilyco-infographics`) carries the Eco and SEED branches.
* **Words** - written for players. The sheet says "hours played", "the 3 earlier cycles" and "the week", never series, mean, band, log or model ids. The one model name is Jev, credited with its pick.
* **Renders with** - headless Chrome (`--chrome`, default `google-chrome`). The output directory also holds the two HTML pages it prints from.
* **Chart** - cycle 16 as a thick solid line, the earlier average dashed, the lowest to highest earlier cycle as a dotted band, days 1 to 40. It holds in greyscale. Shaded columns are cycle days that run Sunday afternoon into Monday (Pacific), every cycle starting on a Friday, and the Day 10 and Day 24 tags mark the two dips.
* **Not plotted as drawn** - the series' `do_not_plot_as_drawn` list governs: cycle 16 is the server-log line, day 19 is partial and left out, and the band stops at day 40.
* **Refresh** - replace the series file with a newer read, run the verb, and read the PNG before sending it.

The sheet does not fit the website's `infographics.yaml` layout, whose kinds are steps, cards and columns with no chart.
