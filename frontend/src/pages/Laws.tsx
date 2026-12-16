import { Link } from "react-router-dom"
import Card from "../components/Card"
import Layout from "../components/Layout"
import Loading from "../components/Loading"
import { fetchLaws, lawCardUrl } from "../lib/lawsApi"
import { useFreshData } from "../lib/useFreshData"

// Every law the server publishes, each with Eco's own words and the card drawn from the law file.
export default function Laws() {
  const plane = useFreshData("laws", (signal) => fetchLaws(signal))
  const laws = plane.data

  return (
    <Layout planes={[plane]}>
      <section className="hero hero-compact">
        <h1 className="hero-title">Laws</h1>
        <Card>
          <p>
            Example laws for the Eco via Sirens server. Each page carries the law's text as the game words it, which you can
            select and copy, and a picture drawn from the law file.
          </p>
        </Card>
      </section>
      {plane.loading && <Loading label="Reading the laws…" />}
      {laws && laws.length === 0 && (
        <Card as="p" className="empty-note" data-testid="laws-empty">
          No laws are published here right now.
        </Card>
      )}
      {laws && laws.length > 0 && (
        <ul className="laws-list" data-testid="laws-list">
          {laws.map((law) => (
            <Card as="li" key={law.key} className="laws-item" data-testid={`law-${law.key}`}>
              <Link to={`/law?key=${encodeURIComponent(law.key)}`} className="laws-thumb">
                <img src={lawCardUrl(law.key)} alt={`${law.title}, rendered from the law file`} loading="lazy" />
              </Link>
              <div className="laws-body">
                <h2 className="section-title">
                  <Link className="linklike" to={`/law?key=${encodeURIComponent(law.key)}`}>{law.title}</Link>
                </h2>
                {law.summary && <p className="laws-summary">{law.summary}</p>}
                {law.terms.length > 0 && (
                  <ul className="laws-terms" aria-label="Terms in this law">
                    {law.terms.map((term) => (
                      <li key={term} className="chip">{term}</li>
                    ))}
                  </ul>
                )}
              </div>
            </Card>
          ))}
        </ul>
      )}
    </Layout>
  )
}
