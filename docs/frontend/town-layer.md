# Town layer on /map

A toggle on `/map`, or the link `/map?layer=towns`, draws the server's deeds over the world map (COI-4534). It answers where a town could be founded, and how far from a neighbor you can settle and still found one together.

## What it draws

* **Homesteads** - deeds named `Homestead of ...`, grouped when their middles are within 150 m. A renamed homestead is not recognised.
* **A town can be founded here** - a spot with three or more homesteads each having at least half their plots within the starting radius, about 83 m.
* **One more homestead would do it** - the same test met by exactly two. Hatched, so it does not rely on color.
* **Town reach** - a circle at each foundation deed, dashed while the town is a draft.
* **Picked homestead** - a circle of about 167 m, twice the radius, around the one chosen from the list.

## Where the numbers come from

`MinInfluence` (871 plots, a radius of `5 * sqrt(871 / pi)` m), `MinCitizensToFoundSettlement` (3) and `HomesteadMinRequiredPlotCoveragePercentage` (0.5), from eco-ops `configs/Configs/Settlements.eco`. They are copied into `frontend/src/lib/townLayer.ts`, so a config change there needs the same change here.

## What it does not know

The server publishes no town influence, so a ring is the starting radius even for a town that has grown. The layer does not check who already belongs to a town.

## Data

`/preview-map.json` carries `deeds`, read from the game server's `/api/v1/map/property` on each request, and `null` when that read fails. The map image draws a world point `(x, z)` at `(x, size - z)`.
