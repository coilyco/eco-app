import Card from "./Card"

interface Props {
  onRetry: () => void
}

// What a data page shows in place of its body when its data never arrived (COI-4533).
export default function Offline({ onRetry }: Props) {
  const offline = typeof navigator !== "undefined" && navigator.onLine === false
  return (
    <section className="hero hero-compact" data-testid="offline">
      <h1 className="hero-title">{offline ? "You're offline" : "Can't reach the server"}</h1>
      <Card>
        <p className="hero-tagline" role="status">
          This device could not reach the server, so there is nothing to show here yet. It tries again when you reconnect.
        </p>
        <p className="k-btn-row">
          <button type="button" className="button" onClick={onRetry}>
            Try again
          </button>
        </p>
      </Card>
    </section>
  )
}
