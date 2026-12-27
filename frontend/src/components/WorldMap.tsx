import Card from "./Card"
import { useMemo, useState } from "react"
import { useSearchParams } from "react-router-dom"
import type { MapPayload } from "../lib/mapApi"
import {
  cellPath,
  clustersOf,
  type Deed,
  type Founding,
  foundingOf,
  type Homestead,
  homesteadsOf,
  PLOT_M,
  type Point,
  type Town,
  TOWN_RADIUS_M,
  townsOf,
  type View,
  viewAround,
  type World,
} from "../lib/townLayer"

// The world map: base preview and per-biome highlight rasters, plus the
// town layer over live deeds (COI-4534, docs/frontend/town-layer.md).

interface Layer {
  homesteads: Homestead[]
  clusters: Homestead[][]
  towns: Town[]
  founding: Founding
}

function buildLayer(deeds: Deed[], world: World): Layer {
  const homesteads = homesteadsOf(deeds, world)
  return {
    homesteads,
    clusters: clustersOf(homesteads, world),
    towns: townsOf(deeds, world),
    founding: foundingOf(homesteads, world),
  }
}

const REACH_M = Math.round(TOWN_RADIUS_M * 2)
const RADIUS_M = Math.round(TOWN_RADIUS_M)

const list = new Intl.ListFormat("en-US", { type: "conjunction" })
const spot = ([x, z]: Point) => `x ${Math.round(x)}, z ${Math.round(z)}`
const count = (n: number, one: string) => `${n} ${one}${n === 1 ? "" : "s"}`

function TownOverlay({ layer, world, view, picked }: { layer: Layer; world: World; view: View; picked: Homestead | null }) {
  const flip = ([x, z]: Point): Point => [x, world.z - z]
  const label = view.size * 0.04
  const hatch = view.size / 60
  const plots = (home: Homestead) =>
    cellPath(home.plots.map(([x, z]) => [Math.floor(x / PLOT_M), Math.floor(z / PLOT_M)]), world)
  return (
    <svg
      className="map-towns"
      viewBox={`${view.x} ${view.y} ${view.size} ${view.size}`}
      role="img"
      aria-label={`${count(layer.homesteads.length, "homestead")}, ${count(layer.founding.zones.length, "place")} where a town can be founded, and ${count(layer.towns.length, "town foundation")}. The list under the map names them.`}
      data-testid="town-overlay"
    >
      <defs>
        <pattern id="town-hatch" width={hatch} height={hatch} patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
          <rect width={hatch / 3} height={hatch} />
        </pattern>
      </defs>
      <path className="map-towns__nearly" fill="url(#town-hatch)" d={cellPath(layer.founding.nearly, world)} />
      <path className="map-towns__ready" d={cellPath(layer.founding.ready, world)} data-testid="town-ready" />
      {layer.homesteads.map((h) => (
        // A thick outline under a plain fill, so the plots read as one shape.
        <g key={h.owner} className={h === picked ? "map-towns__home map-towns__home--picked" : "map-towns__home"}>
          <title>{h.owner}</title>
          <path className="map-towns__edge" d={plots(h)} />
          <path d={plots(h)} />
        </g>
      ))}
      {layer.towns.map((t) => {
        const [x, y] = flip(t.centre)
        return (
          <g key={t.name}>
            <circle className={t.draft ? "map-towns__town map-towns__town--draft" : "map-towns__town"} cx={x} cy={y} r={TOWN_RADIUS_M} />
            <text className="map-towns__label" x={x} y={y - TOWN_RADIUS_M - label * 0.3} fontSize={label}>
              {t.name}
            </text>
          </g>
        )
      })}
      {picked && (
        <g data-testid="town-reach">
          <circle className="map-towns__reach" cx={flip(picked.centre)[0]} cy={flip(picked.centre)[1]} r={TOWN_RADIUS_M * 2} />
          <text className="map-towns__label" x={flip(picked.centre)[0]} y={flip(picked.centre)[1] + label * 1.6} fontSize={label}>
            {picked.owner}
          </text>
        </g>
      )}
    </svg>
  )
}

function TownList({ layer, picked, onPick }: { layer: Layer; picked: Homestead | null; onPick: (h: Homestead) => void }) {
  const { zones, pairs } = layer.founding
  const loners = layer.homesteads.filter((h) => !layer.clusters.some((c) => c.includes(h)))
  const groups = [
    ...layer.clusters.map((c) => ({ title: `${c.length} close together`, homes: c })),
    ...(loners.length ? [{ title: "On their own", homes: loners }] : []),
  ]
  return (
    <div className="town-list" data-testid="town-list">
      {layer.homesteads.length === 0 ? (
        <Card as="p" className="k-empty empty-note" data-testid="town-empty">
          No homesteads yet. Once one is placed, it shows here the next time this page loads.
        </Card>
      ) : (
        <>
          <h3 className="subsection-title">Where a town can be founded now</h3>
          {zones.length === 0 ? (
            <Card as="p" className="k-empty empty-note" data-testid="town-none">
              No spot has three homesteads in reach yet.
            </Card>
          ) : (
            <ul className="town-zones">
              {zones.map((z) => (
                <li key={`${z.best[0]},${z.best[1]}`}>
                  <strong>Around {spot(z.best)}</strong>:{" "}
                  {z.owners.length > z.count
                    ? `one spot here reaches ${z.count} homesteads. Across the whole area: ${list.format(z.owners)}.`
                    : `${list.format(z.owners)}.`}
                </li>
              ))}
            </ul>
          )}
          {pairs.length > 0 && (
            <>
              <h3 className="subsection-title">One more homestead would do it</h3>
              <ul className="town-zones">
                {pairs.map((p) => (
                  <li key={p.owners.join()}>
                    <strong>{list.format(p.owners)}</strong>, around {spot(p.best)}.
                  </li>
                ))}
              </ul>
            </>
          )}
          <h3 className="subsection-title">Homesteads</h3>
          <p className="hint-line">
            Pick one to circle how far away a neighbor can be, about {REACH_M} m, and still share a town spot.
          </p>
          {groups.map((g) => (
            <div key={g.homes[0].owner} className="town-group">
              <span className="section-sub">{g.title}</span>
              <ul>
                {g.homes.map((h) => (
                  <li key={h.owner}>
                    <button type="button" className="k-btn" aria-pressed={h === picked} onClick={() => onPick(h)}>
                      {h.owner}
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </>
      )}
      {layer.towns.length > 0 && (
        <>
          <h3 className="subsection-title">Towns</h3>
          <ul className="town-zones">
            {layer.towns.map((t) => (
              <li key={t.name}>
                <strong>{t.name}</strong>, {t.draft ? "foundation placed, not founded yet" : "founded"}, at {spot(t.centre)}.
              </li>
            ))}
          </ul>
          <p className="hint-line">
            A town's ring is the {RADIUS_M} m it starts with. It grows with culture, which this map can't see.
          </p>
        </>
      )}
    </div>
  )
}

function Key() {
  return (
    <ul className="town-key" data-testid="town-key">
      <li><span className="town-key__swatch town-key__swatch--home" />Homestead</li>
      <li><span className="town-key__swatch town-key__swatch--ready" />A town can be founded here</li>
      <li><span className="town-key__swatch town-key__swatch--nearly" />One more homestead would do it</li>
      <li><span className="town-key__swatch town-key__swatch--town" />Town's starting reach (dashed: not founded)</li>
    </ul>
  )
}

export default function WorldMap({ map, hoveredBiome }: { map: MapPayload; hoveredBiome: string | null }) {
  const [params, setParams] = useSearchParams()
  const on = params.get("layer") === "towns"
  const [whole, setWhole] = useState(false)
  const [pickedOwner, setPickedOwner] = useState<string | null>(null)

  const world = map.worldDim
  const deeds = map.deeds
  const layer = useMemo(() => (on && deeds ? buildLayer(deeds, world) : null), [on, deeds, world])
  const picked = layer?.homesteads.find((h) => h.owner === pickedOwner) ?? null
  const full = { x: 0, y: 0, size: Math.max(world.x, world.z) }
  const view =
    layer && !whole
      ? viewAround([...layer.homesteads, ...layer.towns].map((p) => p.centre), world)
      : full
  const scale = full.size / view.size

  const toggle = () => {
    const next = new URLSearchParams(params)
    if (on) next.delete("layer")
    else next.set("layer", "towns")
    setParams(next, { replace: true })
  }

  return (
    <div className="map-figure">
      <div className="map-controls">
        <button type="button" className="k-btn" aria-pressed={on} onClick={toggle}>
          Town layer
        </button>
        {layer && (
          <button type="button" className="k-btn" aria-pressed={whole} onClick={() => setWhole((w) => !w)}>
            Whole world
          </button>
        )}
      </div>
      {on && !deeds && (
        <Card as="p" className="k-empty empty-note" data-testid="town-unavailable">
          The town layer can't be drawn right now, because the game server didn't send its deeds. Reload to try again.
        </Card>
      )}
      <div className="map-frame" data-testid="map-frame" style={{ aspectRatio: "1 / 1" }}>
        <div
          className="map-rasters"
          data-testid="map-rasters"
          style={{ transform: `scale(${scale}) translate(${(-view.x / full.size) * 100}%, ${(-view.y / full.size) * 100}%)` }}
        >
          <img className="map-base" src={map.gifDataUri} alt="Map of the Eco world" draggable={false} />
          {map.pollutionDataUri && (
            <img className="map-pollution" src={map.pollutionDataUri} alt="" aria-hidden="true" />
          )}
          {/* Per-biome highlight rasters — invisible until their biome is hovered. */}
          {map.biomeLayers.map((b) => (
            <img
              key={b.name}
              className="map-biome"
              src={b.dataUri}
              alt=""
              aria-hidden="true"
              data-testid={`map-biome-${b.name}`}
              style={{ opacity: hoveredBiome === b.name ? 0.92 : 0 }}
            />
          ))}
        </div>
        {layer && <TownOverlay layer={layer} world={world} view={view} picked={picked} />}
      </div>
      <p className="map-meta" data-testid="map-meta">
        world size {world.x} × {world.z}
      </p>
      {layer && (
        <>
          <Key />
          <p className="intro">
            <span>
              Drawn from the server's deeds when this page loaded. A town needs three homesteads, each with half its
              plots within {RADIUS_M} m of one spot. It checks that distance rule only, not who already belongs to a
              town.
            </span>
          </p>
          <TownList
            layer={layer}
            picked={picked}
            onPick={(h) => setPickedOwner((was) => (was === h.owner ? null : h.owner))}
          />
        </>
      )}
    </div>
  )
}
