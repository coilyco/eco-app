import Card from "./Card"

// Shared loading indicator: a spinning leaf ring plus a label, wired for assistive tech via role=status. One component so every still-fetching moment reads the same instead of each page hand-rolling a `.loading` paragraph.
interface LoadingProps {
  label?: string
  testid?: string
}

export default function Loading({ label = "Loading…", testid = "loading" }: LoadingProps) {
  return (
    <Card as="p" className="k-empty loading" role="status" aria-live="polite" data-testid={testid}>
      <span className="loading-spinner" aria-hidden="true" />
      {label}
    </Card>
  )
}
