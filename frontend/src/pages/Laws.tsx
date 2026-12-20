import { useMemo } from "react"
import { useSearchParams } from "react-router-dom"
import Card from "../components/Card"
import Layout from "../components/Layout"
import { searchLaws } from "../lib/lawSearch"
import { fetchLaws, type CatalogLaw } from "../lib/lawsApi"
import { useFreshData } from "../lib/useFreshData"

// The /laws page: every law shape in the eco-ops law catalog as text, with the card eco-ops render_law.py drew for it (COI-5676).
// The catalog and cards are mounted at deploy, so this page reads only eco-app's own /preview/laws.json.

const GUARD: Record<string, string> = {
  pass: "PreventGuard ignores this shape",
  keep: "PreventGuard keeps this shape",
  repeal: "PreventGuard repeals this shape",
}

function Row({ label, values }: { label: string; values: string[] }) {
  if (values.length === 0) return null
  return (
    <div className="law-row">
      <dt>{label}</dt>
      <dd>{values.join(", ")}</dd>
    </div>
  )
}

function LawEntry({ law, focused, onFocus }: { law: CatalogLaw; focused: boolean; onFocus: (key: string) => void }) {
  return (
    <Card as="article" className="law-entry" data-testid={`law-${law.key}`} id={`law-${law.key}`}>
      <h3>{law.title}</h3>
      <dl className="law-facts">
        <Row label="Kind" values={law.kinds} />
        <Row label="Triggers" values={law.trigger} />
        <Row label="Conditions" values={law.condition} />
        <Row label="Effects" values={law.effect} />
      </dl>
      {law.lawText && <pre className="law-text">{law.lawText}</pre>}
      {law.variations.length > 0 && (
        <details>
          <summary>How players vary it ({law.variations.length})</summary>
          <ul>
            {law.variations.map((v) => (
              <li key={v}>{v}</li>
            ))}
          </ul>
        </details>
      )}
      {law.guard && GUARD[law.guard] && <p className="section-sub">{GUARD[law.guard]}.</p>}
      {law.card ? (
        <button
          className={`chip ${focused ? "chip-active" : ""}`}
          aria-pressed={focused}
          onClick={() => onFocus(focused ? "" : law.key)}
          data-testid={`focus-${law.key}`}
        >
          {focused ? "Hide the card" : "Show the card"}
        </button>
      ) : (
        <p className="section-sub">No card was drawn for this one.</p>
      )}
      {focused && law.card && (
        <figure className="law-card" data-testid={`card-${law.key}`}>
          <img src={law.card} alt={`The card drawn for "${law.title}"`} loading="lazy" />
          <figcaption>Drawn from the catalog's law file, not a screenshot of the game.</figcaption>
        </figure>
      )}
    </Card>
  )
}

export default function Laws() {
  const plane = useFreshData("laws", fetchLaws)
  const laws = plane.data
  const [params, setParams] = useSearchParams()
  const q = params.get("q") ?? ""
  const focus = params.get("law") ?? ""

  const update = (patch: Record<string, string>) => {
    const next: Record<string, string> = {}
    if (q) next.q = q
    if (focus) next.law = focus
    for (const [k, v] of Object.entries(patch)) {
      if (v) next[k] = v
      else delete next[k]
    }
    setParams(next, { replace: true })
  }

  const visible = useMemo(() => (laws ? searchLaws(laws, q) : []), [laws, q])

  return (
    <Layout planes={[plane]}>
      <section className="hero hero-compact">
        <h1 className="hero-title">
          The <span className="accent">law</span> catalog
        </h1>
        <Card>
          <p className="hero-tagline">
            Every law shape in the Sirens law catalog: what it does, the events that set it off, and its
            effects, with the law's text where the game wrote it. Search in plain words, then open a
            law's card.
          </p>
          {!laws && plane.error && (
            <p className="hero-pill hero-pill-muted" data-testid="laws-error">
              the law catalog is unavailable right now
            </p>
          )}
        </Card>
      </section>

      {laws && (
        <>
          <Card as="section" className="filter-row">
            <input
              className="filter-input"
              type="search"
              placeholder="Describe a law, like “stop people cutting trees in town”…"
              aria-label="Search laws"
              value={q}
              onChange={(e) => update({ q: e.target.value })}
              data-testid="laws-search"
            />
          </Card>
          <section>
            <h2 className="section-title">{q ? `Laws matching "${q}"` : "Every law"}</h2>
            <Card as="p" className="section-sub" data-testid="laws-count">
              Showing {visible.length} of {laws.length}
            </Card>
            {visible.length === 0 ? (
              <Card as="p" className="empty-note" data-testid="laws-none">
                No law matches. Try fewer or plainer words.
              </Card>
            ) : (
              visible.map((law) => (
                <LawEntry key={law.key} law={law} focused={focus === law.key} onFocus={(key) => update({ law: key })} />
              ))
            )}
          </section>
        </>
      )}
    </Layout>
  )
}
