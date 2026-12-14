// What sits directly on the page background inside <main>, against the rule in
// docs/frontend/cards.md: a big short h1 or h2 may, and nothing else.

const UNSEEN = "script, style, template, [hidden], .sr-only, .visually-hidden"

const where = (el: Element): string => {
  const step = (e: Element) => `${e.tagName.toLowerCase()}${e.classList.length ? `.${[...e.classList].join(".")}` : ""}`
  const chain: string[] = []
  for (let e: Element | null = el; e && e.tagName !== "MAIN"; e = e.parentElement) chain.unshift(step(e))
  return chain.slice(-4).join(" > ")
}

export function looseText(root: ParentNode): string[] {
  const found: string[] = []
  const onSurface = (el: Element) => !!el.closest("[data-surface]")

  for (const main of root.querySelectorAll("main.content")) {
    const walker = main.ownerDocument.createTreeWalker(main, NodeFilter.SHOW_TEXT)
    for (let node = walker.nextNode(); node; node = walker.nextNode()) {
      const el = node.parentElement
      const words = node.textContent?.trim()
      if (!el || !words || el.closest(UNSEEN) || onSurface(el) || el.closest("h1, h2")) continue
      found.push(`text "${words.slice(0, 60)}" at ${where(el)}`)
    }
    // A control's words are its value or placeholder, so no text node names it.
    for (const el of main.querySelectorAll("input, select, textarea, button, table, svg[role='img'], canvas")) {
      if (!el.closest(UNSEEN) && !onSurface(el)) found.push(`${el.tagName.toLowerCase()} at ${where(el)}`)
    }
    // Small print inside a heading is still small print on the background.
    for (const el of main.querySelectorAll(":is(h1, h2) :is(.section-sub, small)")) {
      if (!onSurface(el)) found.push(`small text "${el.textContent?.trim().slice(0, 60)}" inside a heading at ${where(el)}`)
    }
  }
  return found
}
