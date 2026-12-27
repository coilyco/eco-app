import Card from "../components/Card"
import { Link, Navigate, useSearchParams } from "react-router-dom"
import Layout from "../components/Layout"
import { loadCatalog, lookUp, type Lookup } from "../lib/itemLookup"
import { hitHref, type SearchHit } from "../lib/itemSearch"
import { useFreshData } from "../lib/useFreshData"
import { orNull } from "../lib/reach"

async function answer(q: string, signal: AbortSignal): Promise<Lookup & { q: string; tagsDown: boolean }> {
  // Without the catalog the resolver still answers item words, so carry on.
  const catalog = await loadCatalog().catch(orNull)
  const found = await lookUp(q, catalog, undefined, signal)
  return { ...found, q, tagsDown: !catalog }
}

const EXAMPLES = ["birch log", "wood log", "au3"]

function Choice({ hit }: { hit: SearchHit }) {
  return (
    <li>
      <Link className="rank-row" to={hitHref(hit)} data-testid="find-choice">
        <span className="rank-name">{hit.kind === "tag" ? hit.tag.name : hit.item.name}</span>
        <span className="rank-count">
          {hit.kind === "tag" ? `tag · any of ${hit.tag.members.length} items` : "item"}
        </span>
      </Link>
    </li>
  )
}

// Where the search box lands. One clear answer redirects, so "back"
// returns to where the question was asked. Anything else is a short list.
export default function Find() {
  const [params] = useSearchParams()
  const q = (params.get("q") ?? "").trim()
  const plane = useFreshData("recipes", (signal) => (q ? answer(q, signal) : Promise.resolve(null)), [q])
  // The hook keeps the last answer while the next loads. Only this question's counts.
  const found = plane.data?.q === q ? plane.data : null

  if (found?.go) return <Navigate to={hitHref(found.go)} replace />

  const down = found?.resolverDown || found?.tagsDown

  return (
    <Layout planes={[plane]}>
      <section className="hero hero-compact">
        <h1 className="hero-title">
          {!q ? "What are you pricing?" : !found ? <>Looking up “{q}”…</> : <>Matches for “{found.words}”</>}
        </h1>
      </section>

      {!q && (
        <section>
          <Card as="div" className="k-empty empty-note" data-testid="find-blank">
            Type an item or a tag in the box above, or try one of these.
            <nav className="tag-links" aria-label="Example searches" data-testid="find-examples">
              <ul>
                {EXAMPLES.map((word) => (
                  <li key={word}>
                    <Link className="k-btn" to={`/find?q=${encodeURIComponent(word)}`}>
                      {word}
                    </Link>
                  </li>
                ))}
              </ul>
            </nav>
          </Card>
        </section>
      )}

      {found && (
        <Card as="section" aria-live="polite">
          {found.note && (
            <Card as="p" className="k-empty empty-note" data-testid="find-note">
              {found.note}
            </Card>
          )}
          {down && (
            <Card as="p" className="k-empty empty-note" data-testid="find-degraded">
              Part of the search can't load right now, so this list may be short. Try again in a minute.
            </Card>
          )}
          {found.choices.length > 0 ? (
            <ul className="rank-rows" data-testid="find-choices">
              {found.choices.map((hit) => (
                <Choice key={hitHref(hit)} hit={hit} />
              ))}
            </ul>
          ) : (
            !down && (
              <Card as="p" className="k-empty empty-note" data-testid="find-none">
                No item or tag is called “{found.words}”. Try fewer words, or browse the{" "}
                <Link className="linklike" to="/items">
                  item directory
                </Link>
                .
              </Card>
            )
          )}
        </Card>
      )}
    </Layout>
  )
}
