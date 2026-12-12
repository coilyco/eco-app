import { useId, useState, type FormEvent, type KeyboardEvent } from "react"
import { useLocation, useNavigate, useSearchParams } from "react-router-dom"
import { loadCatalog } from "../lib/itemLookup"
import { hitHref, suggest, type Catalog, type SearchHit } from "../lib/itemSearch"

function label(hit: SearchHit): string {
  return hit.kind === "tag" ? hit.tag.name : hit.item.name
}

function hitKey(hit: SearchHit): string {
  return hit.kind === "tag" ? `tag-${hit.tag.tag}` : `item-${hit.item.id}`
}

// The one search box, on every page (COI-4518). Enter asks /find, which answers
// with the item or tag page. Arrowing into a suggestion goes straight there. The
// catalog is heavy, so it loads on first focus and never for a passing reader.
export default function ItemSearch() {
  const navigate = useNavigate()
  const { pathname } = useLocation()
  const [params] = useSearchParams()
  const asked = pathname === "/find" ? (params.get("q") ?? "") : ""
  const [text, setText] = useState(asked)
  const [seen, setSeen] = useState(asked)
  const [catalog, setCatalog] = useState<Catalog | null>(null)
  const [open, setOpen] = useState(false)
  const [active, setActive] = useState(-1)
  const listId = useId()
  const inputId = useId()

  // A back or forward step changes the question under a box that stays mounted.
  if (asked !== seen) {
    setSeen(asked)
    setText(asked)
  }

  const load = () => {
    if (catalog) return
    // Without suggestions the box still works, so a failure here says nothing.
    loadCatalog().then(setCatalog, () => {})
  }

  const hits = open && catalog ? suggest(catalog, text) : []

  const close = () => {
    setOpen(false)
    setActive(-1)
  }

  const go = (to: string) => {
    close()
    navigate(to)
  }

  const submit = (e: FormEvent) => {
    e.preventDefault()
    if (active >= 0 && hits[active]) return go(hitHref(hits[active]))
    const q = text.trim()
    if (q) go(`/find?q=${encodeURIComponent(q)}`)
  }

  const onKeyDown = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "Escape") return close()
    if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return
    e.preventDefault()
    setOpen(true)
    if (!hits.length) return
    const step = e.key === "ArrowDown" ? 1 : -1
    // -1 is the typed text itself, so arrowing past either end comes back to it.
    const next = active + step
    setActive(next < -1 ? hits.length - 1 : next >= hits.length ? -1 : next)
  }

  return (
    <search className="item-search">
      <form onSubmit={submit} data-testid="item-search">
        <label className="item-search__label" htmlFor={inputId}>
          Find a price for any item or tag
        </label>
        <div className="item-search__row">
          <div className="item-search__field">
            <input
              id={inputId}
              className="filter-input"
              type="search"
              role="combobox"
              aria-autocomplete="list"
              aria-expanded={hits.length > 0}
              aria-controls={listId}
              aria-activedescendant={active >= 0 && hits[active] ? `${listId}-${active}` : undefined}
              autoComplete="off"
              placeholder="Birch log, wood log, au3…"
              value={text}
              onFocus={load}
              onChange={(e) => {
                load()
                setText(e.target.value)
                setOpen(true)
                setActive(-1)
              }}
              onBlur={close}
              onKeyDown={onKeyDown}
              data-testid="item-search-input"
            />
            <ul className="item-search__list" id={listId} role="listbox" aria-label="Matching items and tags" hidden={hits.length === 0}>
              {hits.map((hit, i) => (
                <li
                  key={hitKey(hit)}
                  id={`${listId}-${i}`}
                  role="option"
                  aria-selected={i === active}
                  className="item-search__option"
                  // Keeps focus in the input, so the blur cannot close the list first.
                  onMouseDown={(e) => e.preventDefault()}
                  onClick={() => go(hitHref(hit))}
                >
                  <span>{label(hit)}</span>
                  {hit.kind === "tag" && <span className="item-search__kind">tag · {hit.tag.members.length} items</span>}
                </li>
              ))}
            </ul>
          </div>
          <button className="button button-primary" type="submit">
            Find
          </button>
        </div>
      </form>
    </search>
  )
}
