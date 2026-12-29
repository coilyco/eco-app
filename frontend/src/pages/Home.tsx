import Card from "../components/Card"
import castleStill from "../assets/og-art/castle.jpg"
import { Link } from "react-router-dom"
import Layout from "../components/Layout"
import StatGrid from "../components/StatGrid"
import { useCivicsPulse } from "../hooks/useCivicsPulse"
import { useClimatePulse } from "../hooks/useClimatePulse"
import { useCraftingPulse } from "../hooks/useCraftingPulse"
import { useEcoregionPulse } from "../hooks/useEcoregionPulse"
import { useEcoStatus } from "../hooks/useEcoStatus"
import { useTradePulse } from "../hooks/useTradePulse"
import { useTradesPulse } from "../hooks/useTradesPulse"
import { useWorldPulse } from "../hooks/useWorldPulse"
import { formatCount, prettifyEcoName, safeHttpUrl } from "../lib/format"
import type { EcoStatus } from "../lib/api"
import {
  SERVER_BRIEF,
  humanizeEnum,
  meteorState,
  parseCycle,
  parseEcoVersion,
  parseMeteorLength,
  parseWorldSize,
  type MeteorState,
} from "../lib/serverBrief"
import {
  ConfigsSection,
  NotesSection,
  SkillTreesSection,
} from "../components/ServerBriefSections"

const STEAM_URL = "https://store.steampowered.com/app/382310/Eco/"
// Eco Gnome (MIT) is the crafting-cost calculator, shown as a homepage card that links out to the gnome service.
const ECO_GNOME_URL = "https://eco-gnome.coilysiren.me/"

// The homepage is the one link a player hands anyone: live world state first, then the reviewed server brief, then the directory of other surfaces. Per-cycle facts come from live status only, so they cannot go stale.

function LivePill({ status, error, unreachable }: { status: EcoStatus | null; error: string | null; unreachable: boolean }) {
  if (status) {
    const online = status.players.online
    return (
      <p className="hero-pill" data-testid="home-live">
        <span className="pulse-dot" aria-hidden="true" />
        {online === null ? "Can't tell how many players are online" : `${formatCount(online)} online now`}
        {status.players.total !== null && ` // ${formatCount(status.players.total)} settlers this cycle`}
      </p>
    )
  }
  if (error) {
    return (
      <p className="hero-pill hero-pill-muted" data-testid="home-live">
        {unreachable ? "This device could not reach the server." : "Can't reach the server right now."} The server info below is still correct.
      </p>
    )
  }
  return (
    <p className="hero-pill hero-pill-muted" data-testid="home-live">
      Checking the server
    </p>
  )
}

function MeteorLine({ state, hasStatus }: { state: MeteorState; hasStatus: boolean }) {
  switch (state.kind) {
    case "countdown":
      return (
        <p className="home-meteor home-meteor--warn" data-testid="home-meteor">
          ☄ {state.days} {state.days === 1 ? "day" : "days"} until the meteor
        </p>
      )
    case "destroyed":
      return (
        <p className="home-meteor home-meteor--safe" data-testid="home-meteor">
          Meteor destroyed on day {state.day}
          {state.time ? ` at ${state.time}` : ""}. The world is safe this cycle.
        </p>
      )
    case "none":
      return (
        <p className="home-meteor" data-testid="home-meteor">
          No meteor this cycle.
        </p>
      )
    default:
      return hasStatus ? (
        <p className="home-meteor" data-testid="home-meteor">
          The server is not reporting the meteor date.
        </p>
      ) : null
  }
}

function Fact({ label, value }: { label: string; value: string | null }) {
  return (
    <div className="k-fact">
      <span className="k-fact__label">{label}</span>
      <span className={value ? "k-fact__value" : "k-fact__value home-unknown"}>
        {value ?? "Unknown"}
      </span>
    </div>
  )
}

function JoinSteps({ steps, serverName }: { steps: string[]; serverName: string }) {
  return (
    <ol className="home-join-steps">
      {steps.map((step) => {
        const at = step.indexOf(serverName)
        return (
          <li key={step}>
            {at < 0 ? (
              step
            ) : (
              <>
                {step.slice(0, at)}
                <strong>{serverName}</strong>
                {step.slice(at + serverName.length)}
              </>
            )}
          </li>
        )
      })}
    </ol>
  )
}

export default function Home() {
  const { status, error, unreachable } = useEcoStatus()
  const brief = SERVER_BRIEF
  const tradePulse = useTradePulse()
  const civicsPulse = useCivicsPulse()
  const worldPulse = useWorldPulse()
  const tradesPulse = useTradesPulse()
  const craftingPulse = useCraftingPulse()
  const climatePulse = useClimatePulse()
  const ecoregionPulse = useEcoregionPulse()
  // Live first, because the server announces its own invite; the reviewed copy
  // keeps the CTA working through an outage.
  const discordUrl = safeHttpUrl(status?.server.discord) ?? safeHttpUrl(brief.join.discordUrl)
  const cycle = parseCycle(status?.server.description)
  const meteorDays = parseMeteorLength(status?.server.detailedDescription)
  const version = parseEcoVersion(status?.server.version)

  return (
    <Layout>
      <section className="k-hero--split home-hero" aria-labelledby="home-title">
        <div className="k-stack k-stack--4">
          <h1 id="home-title" className="k-display">
            {brief.join.serverName}
          </h1>
          <Card className="k-stack k-stack--3">
            <p className="k-eyebrow">
              {cycle !== null ? `Cycle ${cycle}` : "Eco server"}
              {version ? ` // Eco ${version}` : ""}
            </p>
            <LivePill status={status} error={error} unreachable={unreachable} />
            <MeteorLine state={meteorState(status)} hasStatus={status !== null} />
          </Card>
          {/* The 3D scenes are the page's most-asked-for surface (COI-5771), so the
              entry sits in the hero beside the live state rather than ninth in the
              directory. The still is the castle's, the same file the index card uses. */}
          <Card as={Link} className="home-splat" to="/cycle-14" data-testid="home-splat">
            <img className="home-splat__still" src={castleStill} width={1200} height={630} alt="" />
            <div className="home-splat__text">
              <h2 className="k-h3">Cycle 14 in 3D</h2>
              <p>
                The castle, the BioDrive station and the terrace farms, captured as 3D scenes you
                can look around in.
              </p>
            </div>
          </Card>
        </div>

        <Card as="section" className="k-panel k-stack k-stack--4" aria-labelledby="home-join">
          <h2 id="home-join" className="k-h3">
            Join the server
          </h2>
          <JoinSteps steps={brief.join.steps} serverName={brief.join.serverName} />
          <p className="k-btn-row">
            {discordUrl && (
              <a className="k-btn k-btn--primary button-discord" href={discordUrl}>
                Join the Discord
              </a>
            )}
            <a className="k-btn" href={STEAM_URL}>
              Eco on Steam
            </a>
          </p>
        </Card>
      </section>

      {/* Only with live status: six Unknown tiles read as a broken page, and the
          live pill above already says status is down. A single fact the server
          omits still shows as Unknown. */}
      {status && (
        <section aria-label="world at a glance">
          <Card className="k-facts" data-testid="home-facts">
            <Fact label="Cycle" value={cycle !== null ? String(cycle) : null} />
            <Fact label="World size" value={parseWorldSize(status?.server.description)} />
            <Fact label="Meteor timer" value={meteorDays !== null ? `${meteorDays} days` : null} />
            <Fact
              label="Collaboration"
              value={humanizeEnum(status?.cycle.collaboration?.replace(/Collaboration$/, ""))}
            />
            <Fact label="Game speed" value={humanizeEnum(status?.cycle.gameSpeed)} />
            <Fact label="Eco version" value={version} />
          </Card>
          {/* The live world totals that lived on /info until it folded in here
              (eco-app#8385). */}
          <StatGrid status={status} />
        </section>
      )}

      <section className="k-stack k-stack--4" aria-labelledby="home-explore">
        <div className="k-section-heading">
          <h2 id="home-explore" className="k-h2 home-h2">
            Explore the live world
          </h2>
          <Card>
            <p className="home-sub">
              Tools for playing Eco on this server. See what the world needs, where to trade, who
              can craft it, how laws and elections changed, and what happened while you were away.
            </p>
          </Card>
        </div>
        <section className="k-card-grid k-card-grid--condensed dir-cards" aria-label="site directory">
          <Card as={Link} className="dir-card" to="/jobs" data-testid="dir-jobs">
            <h3 className="k-card__name">Jobs</h3>
            <p>Who can make what: professions, specialties, and every player's skills.</p>
            {status && (
              <p className="dir-badges">
                <span className="mini-pill">{formatCount(status.players.total)} settlers</span>
              </p>
            )}
          </Card>

          {/* Trade + the trades ledger are one surface now (eco-app#90). The
              badge strip fixes the old empty bubbles: markets falls back to a
              graceful 0 (the market plane is empty on servers that trade but have
              no priced markets), while volume and the trade count come from the
              ledger's own totalCurrencyVolume / totalTrades. */}
          <Card as={Link} className="dir-card" to="/trade" data-testid="dir-trade">
            <h3 className="k-card__name">Trade &amp; logistics</h3>
            <p>
              Biggest price changes, price history, every trade, shops, and what to buy, sell, and
              move next.
            </p>
            {(tradePulse || tradesPulse) && (
              <p className="dir-badges" data-testid="trade-badges">
                <span className="mini-pill">{formatCount(tradePulse?.markets ?? 0)} priced items</span>
                {tradesPulse && (
                  <>
                    <span className="mini-pill">{formatCount(tradesPulse.volume)} spent</span>
                    <span className="mini-pill">{formatCount(tradesPulse.trades)} trades</span>
                  </>
                )}
                {tradesPulse?.topItem && (
                  <span className="mini-pill">top seller: {prettifyEcoName(tradesPulse.topItem)}</span>
                )}
              </p>
            )}
          </Card>

          <Card as={Link} className="dir-card" to="/crafting" data-testid="dir-crafting">
            <h3 className="k-card__name">Crafting atlas</h3>
            <p>What the world is making: the most-crafted items and stations.</p>
            {craftingPulse && (
              <p className="dir-badges" data-testid="crafting-badges">
                <span className="mini-pill">{formatCount(craftingPulse.crafts)} crafts</span>
                {craftingPulse.topItem && (
                  <span className="mini-pill">top: {prettifyEcoName(craftingPulse.topItem)}</span>
                )}
              </p>
            )}
          </Card>

          <Card as={Link} className="dir-card" to="/items" data-testid="dir-items">
            <h3 className="k-card__name">Item directory</h3>
            <p>Every item ever bought, sold, or crafted. Click one to see its full history.</p>
          </Card>

          {/* The recipe browse surface (eco-app#101): the bill-of-materials for
              every craftable, deep-linkable by product, profession, station, or
              ingredient. /recipe details are URL-only, reached from here. */}
          <Card as={Link} className="dir-card" to="/recipes" data-testid="dir-recipes">
            <h3 className="k-card__name">Recipes</h3>
            <p>How everything is made: ingredients, station, profession, labor, and craft time.</p>
          </Card>

          {/* The /uses hub is the ONLY homepage card the whole use-case family
              gets (eco-app#99): the demand-side pages (what's in demand, buy/sell,
              arbitrage, shop-check) are URL-only, reached from the hub. */}
          <Card as={Link} className="dir-card" to="/uses" data-testid="dir-uses">
            <h3 className="k-card__name">Use cases</h3>
            <p>Quick answers: what people want to buy, where to buy or sell, buying low and selling high, and pricing your shop.</p>
          </Card>

          <Card as={Link} className="dir-card" to="/civics" data-testid="dir-civics">
            <h3 className="k-card__name">Civics &amp; governance</h3>
            <p>Elections, how many people vote, who lives here, and new settlements over time.</p>
            {civicsPulse && (
              <p className="dir-badges" data-testid="civics-badges">
                <span className="mini-pill">{formatCount(civicsPulse.events)} law and election events</span>
                {civicsPulse.turnoutPct !== null && (
                  <span className="mini-pill">{civicsPulse.turnoutPct}% voted</span>
                )}
              </p>
            )}
          </Card>

          {/* Climate folded into the World card (eco-app#90). The focused page
              keeps the map, biomes, ecoregions, biodiversity, and atmosphere. */}
          <Card as={Link} className="dir-card" to="/map" data-testid="dir-map">
            <h3 className="k-card__name">World</h3>
            <p>
              The live map, biomes and water, the real-world places most like this world, which
              species are at risk, and the climate (CO₂, temperature, and sea level).
            </p>
            {(worldPulse || ecoregionPulse || climatePulse) && (
              <p className="dir-badges" data-testid="world-badges">
                {worldPulse && (
                  <span className="mini-pill">{formatCount(worldPulse.events)} events</span>
                )}
                {worldPulse?.topCategory && (
                  <span className="mini-pill">{worldPulse.topCategory}</span>
                )}
                {ecoregionPulse?.topBiome && (
                  <span className="mini-pill">{ecoregionPulse.topBiome}</span>
                )}
                {climatePulse && <span className="mini-pill">{climatePulse.status}</span>}
                {climatePulse?.co2Ppm != null && (
                  <span className="mini-pill">CO₂ {formatCount(climatePulse.co2Ppm)} parts per million</span>
                )}
              </p>
            )}
          </Card>

          <Card as="a"
            className="dir-card"
            href={ECO_GNOME_URL}
            target="_blank"
            rel="noreferrer"
            data-testid="dir-gnome"
          >
            <h3 className="k-card__name">Crafting calculator ↗</h3>
            <p>
              Price your crafts with Eco Gnome, a free open-source tool that works out the best
              buy and sell prices from your professions and recipes. Opens on its own site.
            </p>
          </Card>
        </section>
      </section>

      <ConfigsSection brief={brief} />
      <SkillTreesSection brief={brief} />
      <NotesSection brief={brief} />
    </Layout>
  )
}
