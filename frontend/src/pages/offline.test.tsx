import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react"
import { MemoryRouter } from "react-router-dom"
import { afterEach, describe, expect, it, vi } from "vitest"
import Item from "./Item"
import Trade from "./Trade"

// COI-4533: with the network off a page says so, and claims nothing about the data.
const noNetwork = () => vi.fn().mockRejectedValue(new TypeError("Failed to fetch"))

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

function open(path: string, page: React.ReactNode) {
  return render(<MemoryRouter initialEntries={[path]}>{page}</MemoryRouter>)
}

describe.each([
  ["/trade", <Trade key="trade" />],
  ["/item?id=BoardItem", <Item key="item" />],
] as const)("%s with no network", (path, page) => {
  it("says the server was not reached, with no age and no claim about the data", async () => {
    vi.stubGlobal("fetch", noNetwork())
    open(path, page)

    await waitFor(() => expect(screen.getByTestId("offline")).toBeInTheDocument())
    expect(document.body.textContent).not.toMatch(/ago|once players have traded|not available/)
    expect(screen.getByRole("navigation", { name: "primary" })).toBeInTheDocument()
  })
})

describe("the offline panel", () => {
  it("says you're offline when the device says so", async () => {
    vi.spyOn(navigator, "onLine", "get").mockReturnValue(false)
    vi.stubGlobal("fetch", noNetwork())
    open("/trade", <Trade />)

    await waitFor(() => expect(screen.getByRole("heading", { name: "You're offline" })).toBeInTheDocument())
  })

  it.each(["Try again", "reconnecting"])("brings the page back after %s", async (how) => {
    const fetch = noNetwork()
    vi.stubGlobal("fetch", fetch)
    open("/trade", <Trade />)
    await waitFor(() => expect(screen.getByTestId("offline")).toBeInTheDocument())

    fetch.mockImplementation(async () => new Response("{}", { status: 404 }))
    if (how === "Try again") fireEvent.click(screen.getByRole("button", { name: "Try again" }))
    else fireEvent(window, new Event("online"))

    await waitFor(() => expect(screen.queryByTestId("offline")).not.toBeInTheDocument())
  })

  it("leaves the page up when only some of it failed to arrive", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        if (String(input).includes("market")) throw new TypeError("Failed to fetch")
        return new Response("{}", { status: 404 })
      }),
    )
    open("/trade", <Trade />)

    await waitFor(() => expect(screen.getByTestId("trade-error")).toBeInTheDocument())
    expect(screen.queryByTestId("offline")).not.toBeInTheDocument()
  })
})
