// A link to one part of a page scrolls there as soon as that part renders, but
// the market above it arrives later and pushes it off screen (COI-4553). Chrome
// hides this with scroll anchoring. WebKit has none, so every iPhone landed on
// the market with no recipe in sight.

const HOLD_MS = 10_000
// Any of these means the person has taken over, and the page stops moving.
const TAKEOVER = ["wheel", "touchstart", "pointerdown", "keydown"] as const

/** Scroll to `target` and keep it there while the page loads around it. Returns the release. */
export function holdInView(target: Element, block: ScrollLogicalPosition): () => void {
  const scroll = () => target.scrollIntoView?.({ block })
  scroll()
  if (typeof ResizeObserver === "undefined") return () => {}

  const observer = new ResizeObserver(scroll)
  const release = () => {
    observer.disconnect()
    clearTimeout(timer)
    for (const type of TAKEOVER) window.removeEventListener(type, release)
  }
  const timer = setTimeout(release, HOLD_MS)
  for (const type of TAKEOVER) window.addEventListener(type, release, { passive: true })
  observer.observe(document.body)
  return release
}
