import { cleanup, render } from "@testing-library/react"
import { afterEach, describe, expect, it } from "vitest"
import App from "./App"

afterEach(cleanup)

describe("SPA routes", () => {
  it("sends a retired /mods link home", () => {
    window.history.pushState({}, "", "/mods")
    render(<App />)

    expect(window.location.pathname).toBe("/")
  })

  it("sends a retired /uses/buy-sell link to the item page", () => {
    window.history.pushState({}, "", "/uses/buy-sell")
    render(<App />)

    expect(window.location.pathname).toBe("/item")
  })
})
