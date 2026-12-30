import type { ReactNode } from "react"
import { Link, NavLink } from "react-router-dom"
import ecoIcon from "../assets/eco-icon.png"
import Card from "./Card"
import Footer from "./Footer"
import ItemSearch from "./ItemSearch"
import Offline from "./Offline"

interface LayoutProps {
  children: ReactNode
  fetchedAtISO?: string
  planes?: ReadonlyArray<{ unreachable: boolean; refresh: () => void }>
}

// Recipes earns its own nav entry as a primary browse surface. Progression lives inside Jobs, the trades ledger inside Trade, climate inside World, so they get no entry. Server is titled Info and Map is titled World. The cycle 14 3D scenes get an entry because they are a headline surface (COI-5771).
const NAV: Array<[string, string]> = [
  ["/", "Home"],
  ["/jobs", "Jobs"],
  ["/labor", "Labor"],
  ["/trade", "Trade"],
  ["/daily", "Daily"],
  ["/items", "Items"],
  ["/recipes", "Recipes"],
  ["/crafting", "Crafting"],
  ["/map", "World"],
  ["/cycle-14", "Cycle 14 in 3D"],
]

function Brand() {
  return (
    <Link to="/" className="k-nav__brand">
      <img className="eco-mark" src={ecoIcon} alt="" width={28} height={28} />
      <span>eco-app</span>
    </Link>
  )
}

// One flat surface on the kit's page shell: the nav and footer are the kit's frame bands and .k-page paints the planet texture behind every page. Below 600px the kit hides the nav's brand and shows the stub's instead.
export default function Layout({ children, fetchedAtISO, planes = [] }: LayoutProps) {
  const offline = planes.length > 0 && planes.every((plane) => plane.unreachable)
  return (
    <div className="page k-page">
      <header className="k-nav-stub">
        <Brand />
      </header>
      <nav className="k-nav" aria-label="primary">
        <div className="k-nav__identity">
          <Brand />
          <p className="k-eyebrow k-nav__eyebrow">Eco via Sirens</p>
        </div>
        <ul className="k-nav__links k-nav__links--paired">
          {NAV.map(([to, label]) => (
            <li key={to}>
              <NavLink to={to} end={to === "/"}>
                {label}
              </NavLink>
            </li>
          ))}
        </ul>
      </nav>

      <main className="content">
        {offline ? (
          <Offline onRetry={() => planes.forEach((plane) => plane.refresh())} />
        ) : (
          <>
            <Card>
              <ItemSearch />
            </Card>
            {children}
          </>
        )}
      </main>

      <Footer fetchedAtISO={fetchedAtISO} />
    </div>
  )
}
