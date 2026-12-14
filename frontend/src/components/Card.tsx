import type { ComponentPropsWithRef, ElementType } from "react"

// The one raised surface (COI-4785): only a big short heading sits on the plain
// background, and everything else sits in one of these. docs/frontend/cards.md.

type CardProps<T extends ElementType> = { as?: T } & Omit<ComponentPropsWithRef<T>, "as">

export default function Card<T extends ElementType = "div">({ as, className, ...rest }: CardProps<T>) {
  const Tag: ElementType = as ?? "div"
  return <Tag {...rest} className={className ? `surface-card ${className}` : "surface-card"} data-surface="" />
}
