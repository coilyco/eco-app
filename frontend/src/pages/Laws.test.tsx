import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react"
import { MemoryRouter } from "react-router-dom"
import { afterEach, describe, expect, it, vi } from "vitest"
import Law from "./Law"
import Laws from "./Laws"

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

// Made up, not copied from any server's law.
const LISTING = {
  laws: [
    { key: "fence-rule", title: "Fence rule", sections: 2, summary: "On event Build Fence if on owned land", terms: ["Build Fence"] },
    { key: "bare-law", title: "Bare title", sections: 1, summary: "", terms: [] },
  ],
}
const DETAIL = {
  key: "fence-rule",
  title: "Fence rule",
  sections: [{ title: "Fence rule", note: "Keeps goats out", lines: ["On event Build Fence if on owned land", " then Prevent."] }],
  terms: ["Build Fence"],
  text: "Fence rule\nKeeps goats out\nOn event Build Fence if on owned land\n then Prevent.",
  has_text: true,
}

function answer(body: unknown, status = 200) {
  return vi.spyOn(globalThis, "fetch").mockResolvedValue(
    new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } }),
  )
}

describe("Laws pages", () => {
  it("lists every law with its card, summary and terms", async () => {
    answer(LISTING)
    render(<MemoryRouter><Laws /></MemoryRouter>)
    expect(await screen.findByTestId("law-fence-rule")).toBeTruthy()
    expect(screen.getByText("On event Build Fence if on owned land")).toBeTruthy()
    expect(screen.getByText("Build Fence")).toBeTruthy()
    const card = screen.getAllByRole("img")[0] as HTMLImageElement
    expect(card.getAttribute("src")).toBe("/og/law.png?key=fence-rule")
    expect(card.getAttribute("alt")).toContain("rendered from the law file")
    expect(screen.getByTestId("law-bare-law").textContent).not.toContain("On event")
  })

  it("says so when no law is published", async () => {
    answer({ laws: [] })
    render(<MemoryRouter><Laws /></MemoryRouter>)
    expect(await screen.findByTestId("laws-empty")).toBeTruthy()
  })

  it("shows one law's full text as selectable text beside its card, and copies it", async () => {
    answer(DETAIL)
    const writeText = vi.fn(() => Promise.resolve())
    Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true })
    render(<MemoryRouter initialEntries={["/law?key=fence-rule"]}><Law /></MemoryRouter>)
    const lines = await screen.findByTestId("law-lines")
    expect(lines.textContent).toBe("On event Build Fence if on owned land\n then Prevent.")
    expect(screen.getByText("rendered from the law file")).toBeTruthy()
    fireEvent.click(screen.getByRole("button", { name: "Copy text" }))
    await waitFor(() => expect(writeText).toHaveBeenCalledWith(DETAIL.text))
  })

  it("shows no invented words for a law without the game's text", async () => {
    answer({ ...DETAIL, key: "bare-law", has_text: false, text: "", sections: [{ title: "Bare", note: "", lines: [] }] })
    render(<MemoryRouter initialEntries={["/law?key=bare-law"]}><Law /></MemoryRouter>)
    expect(await screen.findByTestId("law-no-text")).toBeTruthy()
    expect(screen.queryByTestId("law-lines")).toBeNull()
  })

  it("treats an unknown law as a normal miss", async () => {
    answer({}, 404)
    render(<MemoryRouter initialEntries={["/law?key=nope"]}><Law /></MemoryRouter>)
    expect(await screen.findByTestId("law-unavailable")).toBeTruthy()
  })
})
