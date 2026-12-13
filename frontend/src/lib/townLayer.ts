// The town layer on /map (COI-4534): which homesteads sit together, and where a
// town could be founded. Pure geometry in world metres, x east and z north. The
// map image runs y down, so a point draws at (x, world.z - z). Drawing it
// unflipped puts homesteads in the sea, which sank the old deed overlay.

export interface Deed {
  name: string
  owner: string
  /** South-west corners of 5 m plots, as [x, z]. */
  plots: [number, number][]
}

export interface World {
  x: number
  z: number
}

export type Point = [number, number]

export const PLOT_M = 5
// eco-ops configs/Configs/Settlements.eco: a town starts with 871 plots of
// influence, needs 3 founders, and half of each founder's homestead inside it.
export const TOWN_PLOTS = 871
export const FOUNDERS = 3
export const COVERAGE = 0.5
export const TOWN_RADIUS_M = PLOT_M * Math.sqrt(TOWN_PLOTS / Math.PI)
/** Homesteads whose middles are this close read as one neighborhood. */
export const CLUSTER_LINK_M = 150

export interface Homestead {
  owner: string
  plots: Point[]
  centre: Point
}

export interface Town {
  name: string
  /** A foundation is placed but the town is not founded yet. */
  draft: boolean
  centre: Point
}

const mod = (n: number, size: number) => ((n % size) + size) % size

/** Shortest offset from `a` to `b` along one axis of a world that wraps. */
function delta(a: number, b: number, size: number): number {
  const d = mod(b - a, size)
  return d > size / 2 ? d - size : d
}

export function distance(a: Point, b: Point, world: World): number {
  return Math.hypot(delta(a[0], b[0], world.x), delta(a[1], b[1], world.z))
}

/** The middle of a set of points, each plot counted at its own middle. */
function middle(points: Point[], world: World): Point {
  const [ax, az] = points[0]
  let x = 0
  let z = 0
  for (const [px, pz] of points) {
    x += delta(ax, px, world.x)
    z += delta(az, pz, world.z)
  }
  return [
    mod(ax + x / points.length + PLOT_M / 2, world.x),
    mod(az + z / points.length + PLOT_M / 2, world.z),
  ]
}

/** Eco writes role tags into names, such as "[Admin]Sam". */
export function cleanName(name: string): string {
  return name.replace(/^(\[[^\]]*\])+/, "").trim() || name
}

export function homesteadsOf(deeds: Deed[], world: World): Homestead[] {
  return deeds
    .filter((d) => d.name.startsWith("Homestead of "))
    .map((d) => ({ owner: cleanName(d.owner), plots: d.plots, centre: middle(d.plots, world) }))
    .sort((a, b) => a.owner.localeCompare(b.owner))
}

const FOUNDATION = / Foundation Deed$/

export function townsOf(deeds: Deed[], world: World): Town[] {
  return deeds
    .filter((d) => FOUNDATION.test(d.name))
    .map((d) => ({
      name: d.name.replace(FOUNDATION, ""),
      draft: d.owner.endsWith("(draft)"),
      centre: middle(d.plots, world),
    }))
}

/** Single-linkage groups of two or more homesteads, biggest first. */
export function clustersOf(homesteads: Homestead[], world: World): Homestead[][] {
  const left = new Set(homesteads)
  const clusters: Homestead[][] = []
  for (const seed of homesteads) {
    if (!left.delete(seed)) continue
    const group = [seed]
    for (let i = 0; i < group.length; i++) {
      for (const other of left) {
        if (distance(group[i].centre, other.centre, world) > CLUSTER_LINK_M) continue
        left.delete(other)
        group.push(other)
      }
    }
    if (group.length > 1) clusters.push(group)
  }
  return clusters.sort((a, b) => b.length - a.length)
}

export interface Zone {
  /** Everyone whose homestead counts somewhere in this zone. */
  owners: string[]
  /** The spot counting the most of them, and how many that is. */
  best: Point
  count: number
}

export interface Founding {
  /** Grid cells, by column and row, where a town could be founded now. */
  ready: Point[]
  /** Cells where one more homestead beside them would make it. */
  nearly: Point[]
  zones: Zone[]
  /** Pairs outside every zone who need one more neighbor. */
  pairs: Zone[]
}

// Cell offsets whose middles lie within a town's starting radius of a plot's.
const DISC: Point[] = (() => {
  const r = TOWN_RADIUS_M / PLOT_M
  const out: Point[] = []
  for (let i = -Math.floor(r); i <= r; i++) {
    for (let j = -Math.floor(r); j <= r; j++) if (i * i + j * j <= r * r) out.push([i, j])
  }
  return out
})()

/**
 * A town can be founded at a point when at least three homesteads each have
 * half their plots within the starting radius of it. Tested on the 5 m plot grid.
 */
export function foundingOf(homesteads: Homestead[], world: World): Founding {
  const cols = Math.ceil(world.x / PLOT_M)
  const rows = Math.ceil(world.z / PLOT_M)
  const at = new Map<number, number[]>()
  homesteads.forEach((home, who) => {
    const near = new Map<number, number>()
    for (const [x, z] of home.plots) {
      for (const [i, j] of DISC) {
        const cell = mod(Math.floor(x / PLOT_M) + i, cols) + mod(Math.floor(z / PLOT_M) + j, rows) * cols
        near.set(cell, (near.get(cell) ?? 0) + 1)
      }
    }
    for (const [cell, plots] of near) {
      if (plots < home.plots.length * COVERAGE) continue
      const members = at.get(cell)
      if (members) members.push(who)
      else at.set(cell, [who])
    }
  })

  const where = (cell: number): Point => [cell % cols, Math.floor(cell / cols)]
  const metres = (cell: number): Point => {
    const [i, j] = where(cell)
    return [i * PLOT_M, j * PLOT_M]
  }
  const names = (who: Iterable<number>) => [...who].map((w) => homesteads[w].owner).sort((a, b) => a.localeCompare(b))

  const readyCells = new Set([...at].filter(([, m]) => m.length >= FOUNDERS).map(([cell]) => cell))
  const zones: Zone[] = []
  const unseen = new Set(readyCells)
  for (const seed of readyCells) {
    if (!unseen.delete(seed)) continue
    const group = [seed]
    for (let k = 0; k < group.length; k++) {
      const [i, j] = where(group[k])
      for (const [di, dj] of [[1, 0], [-1, 0], [0, 1], [0, -1]]) {
        const next = mod(i + di, cols) + mod(j + dj, rows) * cols
        if (unseen.delete(next)) group.push(next)
      }
    }
    const count = Math.max(...group.map((c) => at.get(c)!.length))
    const bestCells = group.filter((c) => at.get(c)!.length === count)
    const centre = middle(bestCells.map(metres), world)
    // A real cell of the zone, since the middle of a curved one can fall outside it.
    const best = bestCells.reduce((a, b) => (distance(metres(a), centre, world) <= distance(metres(b), centre, world) ? a : b))
    zones.push({
      owners: names(new Set(group.flatMap((c) => at.get(c)!))),
      best: middle([metres(best)], world),
      count,
    })
  }

  const together = new Set(zones.flatMap((z) => z.owners))
  const nearly = [...at].filter(([, m]) => m.length === FOUNDERS - 1)
  const byPair = new Map<string, { who: number[]; cells: number[] }>()
  for (const [cell, who] of nearly) {
    const key = who.join(",")
    const pair = byPair.get(key) ?? { who, cells: [] }
    pair.cells.push(cell)
    byPair.set(key, pair)
  }
  const pairs = [...byPair.values()]
    .filter(({ who }) => !who.every((w) => together.has(homesteads[w].owner)))
    .map(({ who, cells }) => ({ owners: names(who), best: middle(cells.map(metres), world), count: who.length }))

  return {
    ready: [...readyCells].map(where),
    nearly: nearly.map(([cell]) => where(cell)),
    zones: zones.sort((a, b) => b.count - a.count || b.owners.length - a.owners.length),
    pairs: pairs.sort((a, b) => a.owners[0].localeCompare(b.owners[0])),
  }
}

/** One SVG path over grid cells, each row's neighbors joined into one bar. */
export function cellPath(cells: Point[], world: World): string {
  const sorted = [...cells].sort((a, b) => a[1] - b[1] || a[0] - b[0])
  let d = ""
  for (let i = 0; i < sorted.length; ) {
    const [col, row] = sorted[i]
    let width = 1
    while (sorted[i + width]?.[1] === row && sorted[i + width][0] === col + width) width++
    d += `M${col * PLOT_M} ${world.z - (row + 1) * PLOT_M}h${width * PLOT_M}v${PLOT_M}h${-width * PLOT_M}z`
    i += width
  }
  return d
}

export interface View {
  x: number
  y: number
  size: number
}

/** The square of the map image that holds every point, with room around it. */
export function viewAround(points: Point[], world: World): View {
  const whole = { x: 0, y: 0, size: Math.max(world.x, world.z) }
  if (points.length === 0) return whole
  const xs = points.map((p) => p[0])
  const ys = points.map((p) => world.z - p[1])
  const pad = TOWN_RADIUS_M
  const size = Math.max(Math.max(...xs) - Math.min(...xs), Math.max(...ys) - Math.min(...ys)) + pad * 2
  if (size >= whole.size) return whole
  const start = (values: number[], limit: number) => {
    const centre = (Math.min(...values) + Math.max(...values)) / 2
    return Math.min(Math.max(centre - size / 2, 0), limit - size)
  }
  return { x: start(xs, world.x), y: start(ys, world.z), size }
}
