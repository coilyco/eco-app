import { act, cleanup, render } from "@testing-library/react"
import { MemoryRouter } from "react-router-dom"
import { afterEach, beforeEach, describe, expect, it } from "vitest"
import { resetPageMeta } from "../lib/pageMeta"
import PageMeta from "./PageMeta"

const spec = { path: "/species", crawl: "index", title: "Species", description: "Plants and animals." }

beforeEach(() => {
  document.head.innerHTML = '<title>shell</title><meta property="og:url" content="https://eco.coilyco.ai/" />'
  resetPageMeta()
})
afterEach(() => {
  cleanup()
  document.head.innerHTML = ""
  resetPageMeta()
})

const ogUrl = () => document.head.querySelector('meta[property="og:url"]')?.getAttribute("content") ?? null

describe("PageMeta", () => {
  it("applies the route's words and its own canonical on arrival", async () => {
    render(
      <MemoryRouter initialEntries={["/species"]}>
        <PageMeta spec={spec} />
      </MemoryRouter>,
    )
    await act(async () => {})
    expect(document.title).toBe("Species")
    expect(ogUrl()).toBe(`${location.origin}/species`)
  })

  it("drops og:url once a query string makes the URL non-canonical", async () => {
    render(
      <MemoryRouter initialEntries={["/species?x=1"]}>
        <PageMeta spec={spec} />
      </MemoryRouter>,
    )
    await act(async () => {})
    expect(ogUrl()).toBeNull()
  })
})
