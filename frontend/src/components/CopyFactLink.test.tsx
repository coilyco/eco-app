import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react"
import { MemoryRouter } from "react-router-dom"
import { afterEach, describe, expect, it, vi } from "vitest"
import CopyFactLink from "./CopyFactLink"

function renderLink() {
  return render(
    <MemoryRouter initialEntries={["/item?id=BirchLog&q=someone"]}>
      <CopyFactLink path="/item" params={{ id: "BirchLog" }} show="price" about="the suggested price" />
    </MemoryRouter>,
  )
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

describe("CopyFactLink", () => {
  it("copies the aimed link without the page's own filters, and says so", async () => {
    const writeText = vi.fn(async () => {})
    vi.stubGlobal("navigator", { clipboard: { writeText } })
    renderLink()
    const button = screen.getByRole("button", { name: "Copy link to this: the suggested price" })
    expect(button).toHaveAccessibleDescription(/Adds show=price/)
    expect(screen.getByRole("status")).toHaveTextContent("")
    fireEvent.click(button)
    await waitFor(() =>
      expect(screen.getByRole("status")).toHaveTextContent("Copied. The link preview leads with the suggested price."),
    )
    expect(writeText).toHaveBeenCalledWith(`${window.location.origin}/item?id=BirchLog&show=price`)
  })

  it("hands over the link to copy by hand when the browser refuses", async () => {
    vi.stubGlobal("navigator", { clipboard: { writeText: vi.fn(async () => Promise.reject(new Error("no"))) } })
    renderLink()
    fireEvent.click(screen.getByRole("button"))
    const box = await screen.findByRole("textbox", { name: /Copy this link/ })
    expect(box).toHaveValue(`${window.location.origin}/item?id=BirchLog&show=price`)
    expect(screen.getByRole("status")).toHaveTextContent("")
  })
})
