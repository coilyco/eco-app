import { useEffect, useState, type ReactNode } from "react"
import Card from "./Card"

// One section of the item page: a title and a short count that stay on screen, the rest opens on a click (COI-5841). `forced` opens it for a link into it, such as `#recipe-<name>`. A reader's own click wins over the default from then on.
export default function Disclosure({
  id,
  title,
  meta,
  defaultOpen,
  forced = false,
  onOpenChange,
  testId,
  children,
}: {
  id: string
  title: string
  /** A count or figure beside the title, so the closed section still says something. */
  meta?: ReactNode
  defaultOpen: boolean
  forced?: boolean
  onOpenChange?: (open: boolean) => void
  testId?: string
  children: ReactNode
}) {
  const [chosen, setChosen] = useState<boolean | null>(null)
  const open = chosen ?? (forced || defaultOpen)
  useEffect(() => onOpenChange?.(open), [open, onOpenChange])
  return (
    <Card
      as="details"
      className="disclosure"
      id={id}
      open={open}
      onToggle={(e: React.SyntheticEvent<HTMLDetailsElement>) => {
        const next = e.currentTarget.open
        if (next !== open) setChosen(next)
      }}
      data-testid={testId}
    >
      <summary className="disclosure-summary">
        <h2 className="disclosure-title">{title}</h2>
        {meta !== undefined && meta !== null && <span className="disclosure-meta">{meta}</span>}
      </summary>
      <div className="disclosure-body">{children}</div>
    </Card>
  )
}
