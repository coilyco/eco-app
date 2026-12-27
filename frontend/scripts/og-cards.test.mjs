// @vitest-environment node
import { existsSync, readFileSync } from "node:fs"
import path from "node:path"
import { fileURLToPath } from "node:url"
import { describe, expect, it } from "vitest"
import UPNG from "upng-js"
import { BORDER, BORDER_COLOR, DEFAULT_IMAGE, HEIGHT, MARGIN, PADDING, RADIUS, SCALE, TITLE_SIZE, TITLE_WEIGHT, WIDTH, card, jobs, render, seeded } from "./og-cards.mjs"

const HERE = path.dirname(fileURLToPath(import.meta.url))
const manifest = JSON.parse(readFileSync(path.join(HERE, "..", "..", "data", "spa_routes.json"), "utf8"))

const dimensions = (png) => ({ width: png.readUInt32BE(16), height: png.readUInt32BE(20) })
const draw = (n, rand) => Array.from({ length: n }, rand)

describe("seeded", () => {
  it("gives one path the same art every time, and another path different art", () => {
    expect(draw(8, seeded("/items"))).toEqual(draw(8, seeded("/items")))
    expect(draw(8, seeded("/items"))).not.toEqual(draw(8, seeded("/map")))
  })
})

describe("jobs", () => {
  it("draws a card for every route that has words, so none falls back to the default unseen", () => {
    const drawn = new Set(jobs().map((job) => job.image))
    for (const route of manifest.routes.filter((r) => r.title)) {
      expect(route.image, `${route.path} has a title and no image`).toBeTruthy()
      expect(drawn.has(route.image), route.path).toBe(true)
    }
  })

  it("gives each card its own file, and the default one a card of its own", () => {
    const images = jobs().map((job) => job.image)
    expect(new Set(images).size).toBe(images.length)
    expect(images).toContain(DEFAULT_IMAGE)
  })

  it("keeps each image under /og/ as a png, which is what the shell and the server name", () => {
    for (const { image } of jobs()) expect(image).toMatch(/^\/og\/[a-z0-9-]+\.png$/)
  })

  it("finds the art every route names", () => {
    for (const route of manifest.routes.filter((r) => r.art)) {
      expect(existsSync(path.join(HERE, "..", "src", "assets", "og-art", route.art)), route.path).toBe(true)
    }
  })
})

describe("render", () => {
  it("draws a 1200x630 png for the default card", async () => {
    const png = await render(jobs().find((job) => job.image === DEFAULT_IMAGE))
    expect(png.subarray(1, 4).toString()).toBe("PNG")
    expect(dimensions(png)).toEqual({ width: WIDTH, height: HEIGHT })
  })

  it("survives a title far longer than any page has, rather than overflowing the card", async () => {
    const png = await render({ title: "A ".repeat(120), description: "word ".repeat(200), url: "eco.coilyco.ai/x", seed: "/x" })
    expect(dimensions(png)).toEqual({ width: WIDTH, height: HEIGHT })
  })

  it("draws a route that names art", async () => {
    const withArt = jobs().find((job) => job.photo)
    expect(withArt, "no route names art").toBeTruthy()
    expect(dimensions(await render(withArt))).toEqual({ width: WIDTH, height: HEIGHT })
  })

  it("keeps a card over a photograph under 300 KB, as a palette png", async () => {
    // The lossless render of the castle card is about 670 KB.
    for (const job of jobs().filter((j) => j.photo)) {
      const png = await render(job)
      expect(png.length, job.image).toBeLessThan(300 * 1024)
      expect(png.subarray(1, 4).toString()).toBe("PNG")
      // IHDR colour type 3 is a palette image.
      expect(png[25], job.image).toBe(3)
    }
  })
})

const pixels = (png) => {
  const rgba = new Uint8Array(UPNG.toRGBA8(UPNG.decode(png))[0])
  return (x, y) => Array.from(rgba.subarray((y * WIDTH + x) * 4, (y * WIDTH + x) * 4 + 4))
}
const hex = (color) => [1, 3, 5].map((i) => parseInt(color.slice(i, i + 2), 16))

describe("the unified card frame (COI-5418)", () => {
  it("is the kit card at one scale, the same as the fact card draws it", () => {
    expect(SCALE).toBe(3)
    expect([RADIUS, BORDER, PADDING, TITLE_SIZE, TITLE_WEIGHT]).toEqual([12 * SCALE, 1 * SCALE, 16 * SCALE, 18 * SCALE, 600])
    expect(MARGIN).toBe(BORDER + PADDING)
  })

  it("lays the title out at the title size and weight inside the border and padding", () => {
    const root = card({ title: "A title", description: "words", url: "eco.coilyco.ai/x", seed: "/x" })
    const flat = (node) => [node, ...[node?.props?.children ?? []].flat().flatMap(flat)]
    const all = flat(root).filter((n) => n && typeof n === "object")
    const frame = all.find((n) => n.props?.style?.border)
    expect(frame.props.style).toMatchObject({ borderRadius: RADIUS, border: `${BORDER}px solid ${BORDER_COLOR}` })
    expect(all.some((n) => n.props?.style?.padding === MARGIN)).toBe(true)
    const title = all.find((n) => n.props?.children === "A title")
    expect(title.props.style).toMatchObject({ fontFamily: "Chakra Petch", fontWeight: TITLE_WEIGHT, fontSize: TITLE_SIZE })
  })

  it("rounds the corners of the png and draws the border along each edge", async () => {
    const at = pixels(await render(jobs().find((job) => job.image === DEFAULT_IMAGE)))
    const out = Math.floor(RADIUS / 8)
    expect(at(out, out)[3]).toBe(0)
    expect(at(WIDTH - 1 - out, HEIGHT - 1 - out)[3]).toBe(0)
    expect(at(RADIUS >> 1, RADIUS >> 1)[3]).toBe(255)
    const border = [...hex(BORDER_COLOR), 255]
    for (let i = 0; i < BORDER; i++) {
      expect(at(i, HEIGHT >> 1)).toEqual(border)
      expect(at(WIDTH - 1 - i, HEIGHT >> 1)).toEqual(border)
      expect(at(WIDTH >> 1, i)).toEqual(border)
      expect(at(WIDTH >> 1, HEIGHT - 1 - i)).toEqual(border)
    }
    expect(at(BORDER, HEIGHT >> 1)).not.toEqual(border)
  })
})
