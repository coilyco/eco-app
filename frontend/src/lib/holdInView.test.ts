import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { holdInView } from "./holdInView"

// jsdom lays nothing out, so the test stands in for the observer and says when
// the page changed height.
let resize: (() => void) | null = null

class FakeResizeObserver {
  private readonly callback: () => void
  constructor(callback: () => void) {
    this.callback = callback
  }
  observe() {
    resize = this.callback
  }
  disconnect() {
    resize = null
  }
}

function target() {
  const el = document.createElement("div")
  const scrollIntoView = vi.fn()
  el.scrollIntoView = scrollIntoView
  return { el, scrollIntoView }
}

describe("holdInView", () => {
  beforeEach(() => {
    vi.useFakeTimers()
    vi.stubGlobal("ResizeObserver", FakeResizeObserver)
  })
  afterEach(() => {
    vi.unstubAllGlobals()
    vi.useRealTimers()
    resize = null
  })

  it("scrolls at once and again each time the page grows", () => {
    const { el, scrollIntoView } = target()
    holdInView(el, "start")
    resize?.()
    resize?.()
    expect(scrollIntoView).toHaveBeenCalledTimes(3)
    expect(scrollIntoView).toHaveBeenLastCalledWith({ block: "start" })
  })

  it.each(["wheel", "touchstart", "pointerdown", "keydown"])("lets go on %s", (type) => {
    const { el } = target()
    holdInView(el, "start")
    window.dispatchEvent(new Event(type))
    expect(resize).toBeNull()
  })

  it("lets go after ten seconds, so a later refresh cannot pull the page back", () => {
    const { el } = target()
    holdInView(el, "start")
    vi.advanceTimersByTime(10_000)
    expect(resize).toBeNull()
  })

  it("lets go when released", () => {
    const { el } = target()
    holdInView(el, "center")()
    expect(resize).toBeNull()
  })

  it("still scrolls once where there is no ResizeObserver", () => {
    vi.stubGlobal("ResizeObserver", undefined)
    const { el, scrollIntoView } = target()
    holdInView(el, "center")()
    expect(scrollIntoView).toHaveBeenCalledTimes(1)
  })
})
