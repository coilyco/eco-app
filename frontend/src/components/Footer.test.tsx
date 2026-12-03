import { cleanup, render, screen, within } from "@testing-library/react"
import { afterEach, describe, expect, it } from "vitest"
import Footer from "./Footer"

afterEach(() => cleanup())

describe("Footer", () => {
  it("links the privacy page by that name, with or without a snapshot stamp", () => {
    for (const fetchedAtISO of [undefined, "2026-12-03T02:16:00Z"]) {
      render(<Footer fetchedAtISO={fetchedAtISO} />)
      const link = within(screen.getByRole("contentinfo")).getByRole("link", { name: "Privacy" })
      expect(link.getAttribute("href")).toBe("https://coilyco.ai/privacy/")
      cleanup()
    }
  })
})
