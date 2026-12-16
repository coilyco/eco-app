import { useState } from "react"
import { Link, useSearchParams } from "react-router-dom"
import Card from "../components/Card"
import Layout from "../components/Layout"
import Loading from "../components/Loading"
import { fetchLaw, lawCardUrl } from "../lib/lawsApi"
import { Unreachable } from "../lib/reach"
import { useFreshData } from "../lib/useFreshData"

// One law: its full text, as selectable HTML first, with the card beside it.
export default function Law() {
  const [params] = useSearchParams()
  const key = params.get("key") ?? ""
  const [copied, setCopied] = useState<"" | "done" | "failed">("")

  // The fetcher carries the key it answered for, so a slow answer for another law is never shown under this one.
  const plane = useFreshData(
    "laws",
    async (signal) => {
      if (!key) return { key, law: null }
      try {
        return { key, law: await fetchLaw(key, signal) }
      } catch (error) {
        if (error instanceof Unreachable) throw error
        return { key, law: null }
      }
    },
    [key],
  )
  const loaded = !key || plane.data?.key === key
  const law = plane.data?.key === key ? plane.data.law : null

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(law?.text ?? "")
      setCopied("done")
    } catch {
      setCopied("failed")
    }
  }

  return (
    <Layout planes={[plane]}>
      <section className="hero hero-compact">
        <h1 className="hero-title">{law?.title ?? "Law"}</h1>
        <Card>
          <p className="hero-kicker"><Link className="linklike" to="/laws">← All laws</Link></p>
        </Card>
      </section>
      {!loaded && <Loading label="Reading the law…" />}
      {loaded && !law && (
        <Card as="p" className="empty-note" data-testid="law-unavailable">
          {key ? "That law is not published here." : "Choose a law from the list."}
        </Card>
      )}
      {law && (
        <section className="law-view">
          <Card className="law-text">
            {law.has_text ? (
              <>
                <button type="button" className="chip" onClick={copy}>Copy text</button>
                <span role="status" className="law-copied">
                  {copied === "done" && "Copied."}
                  {copied === "failed" && "Could not copy. Select the text instead."}
                </span>
                {law.sections.map((section, n) => (
                  <article key={`${n}-${section.title}`} className="law-section">
                    {section.title && <h2 className="section-title">{section.title}</h2>}
                    {section.note && <p className="law-note">{section.note}</p>}
                    <pre className="law-lines" data-testid="law-lines">{section.lines.join("\n")}</pre>
                  </article>
                ))}
              </>
            ) : (
              <Card as="p" className="empty-note" data-testid="law-no-text">
                The game's own text for this law is not published yet. The card shows its structure.
              </Card>
            )}
          </Card>
          <Card as="figure" className="law-card">
            <img src={lawCardUrl(law.key)} alt={`${law.title}, rendered from the law file`} />
            <figcaption>rendered from the law file</figcaption>
          </Card>
        </section>
      )}
    </Layout>
  )
}
