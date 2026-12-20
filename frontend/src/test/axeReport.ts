import axe from "axe-core"
import SHELL from "../../index.html?raw"

// The kit's accessibility gate (website cypress/e2e/accessibility.cy.ts) with
// its exact tag set. jsdom has no layout, so colour contrast and scroll-region
// rules cannot be judged here: contrastMatrix.test.ts covers colour by token.

const TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "best-practice"]
const LAYOUT_RULES = ["color-contrast", "scrollable-region-focusable"]

/** The shell's own <html lang> and <title>, so axe judges the document the browser gets rather than jsdom's empty one. */
export function applyShellDocument() {
  document.documentElement.lang = SHELL.match(/<html lang="([^"]+)"/)?.[1] ?? ""
  document.title = SHELL.match(/<title>([^<]*)<\/title>/)?.[1] ?? ""
}

/** One line per violation on the current document, "" when there are none. */
export async function axeReport(): Promise<string> {
  const results = await axe.run(document, {
    runOnly: TAGS,
    rules: Object.fromEntries(LAYOUT_RULES.map((id) => [id, { enabled: false }])),
  })
  return results.violations
    .map((v) => `${v.impact ?? "?"} ${v.id} x${v.nodes.length}: ${v.nodes.slice(0, 2).map((n) => n.target.join(" ")).join(" | ")}`)
    .join("\n")
}
