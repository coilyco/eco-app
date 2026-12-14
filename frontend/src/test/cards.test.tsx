import { render } from "@testing-library/react"
import { describe, expect, it } from "vitest"
import Card from "../components/Card"
import { looseText } from "./looseText"

// The rule itself (docs/frontend/cards.md). Page states are held to it by
// setup.ts, on whatever any other test renders.

function hits(body: React.ReactElement): string[] {
  // Detached, so setup.ts does not watch the deliberate breaks below.
  const host = document.createElement("div")
  render(<main className="content">{body}</main>, { container: host })
  return looseText(host)
}

describe("only a big short heading sits on the plain background", () => {
  it("lets an h1, an h2, and anything in a Card through", () => {
    expect(
      hits(
        <>
          <h1>Lumber</h1>
          <section>
            <h2>Recipes</h2>
            <Card>
              <p>updated 3 minutes ago</p>
              <input aria-label="Filter" />
              <h2>Lumber <span className="section-sub">(3)</span></h2>
            </Card>
          </section>
        </>,
      ),
    ).toEqual([])
  })

  it.each([
    ["a paragraph", <p key="p">Loose words.</p>],
    ["a bare link", <a key="a" href="/items">All items</a>],
    ["an h3", <h3 key="h">Smaller heading</h3>],
    ["a list row", <ul key="u"><li>Iron Bar</li></ul>],
    ["a control with no words of its own", <input key="i" aria-label="Filter" />],
    ["small print inside a heading", <h2 key="s">Recipes <span className="section-sub">(3)</span></h2>],
  ])("fails on %s", (_name, body) => {
    expect(hits(body)).not.toEqual([])
  })
})
