import { act, cleanup, render } from "@testing-library/react"
import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from "vitest"
import App from "../App"
import { routeSpecs } from "../routes"
import { axeReport, applyShellDocument } from "./axeReport"

// axe on every SPA route. The price pages with data drawn get the same gate in
// priceNormsRender.test.tsx.

const SAMPLE: Record<string, string> = {
  "/jobs/*": "/jobs",
  "/users/:hex": "/users/636f696c79736972656e",
  "/item": "/item?name=IronBarItem",
  "/recipe": "/recipe?id=IronBar",
}

const urls = routeSpecs.map((spec) => SAMPLE[spec.path] ?? spec.path)

beforeAll(() => {
  applyShellDocument()
  // The worst state first: every data plane is down. Each page must still be
  // a well-formed document with its heading, landmarks, and labelled controls.
  vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("offline")))
})

afterAll(() => {
  vi.unstubAllGlobals()
})

afterEach(cleanup)

describe("accessibility on every route, with every data plane down", () => {
  it("covers the whole route manifest, so a silent pass is not possible", () => {
    expect(urls.length).toBeGreaterThan(20)
  })

  it.each(urls)("raises no axe violation on %s", async (url) => {
    window.history.pushState({}, "", url)
    render(<App />)
    await act(async () => {
      await new Promise((r) => setTimeout(r, 0))
    })
    const report = await axeReport()
    expect(report, `${url}\n${report}`).toBe("")
  })
})
