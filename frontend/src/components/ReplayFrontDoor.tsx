import Card from "./Card"
import { useEffect, useState } from "react"
import { formatCount } from "../lib/format"

// The public half of /replay (COI-4486): what anyone sees above the sign-in.
// Counts and one timestamp, served by GET /preview/replay-front.json.

interface FrontDoor {
  cycle: number | null
  day: number | null
  playersOnline: number | null
  playersTotal: number | null
  replay: { events: number; latestUnixTime: number | null; mockData: boolean } | null
}

export default function ReplayFrontDoor() {
  const [data, setData] = useState<FrontDoor | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    fetch("/preview/replay-front.json", { signal: controller.signal })
      .then((r) => (r.ok ? (r.json() as Promise<FrontDoor>) : null))
      .then(setData)
      // The sign-in below works without these numbers.
      .catch(() => { })
    return () => controller.abort()
  }, [])

  const replay = data?.replay && !data.replay.mockData ? data.replay : null
  const latest = replay?.latestUnixTime
  const stats: [string, string][] = []
  if (data?.cycle != null) stats.push(["Cycle", String(data.cycle)])
  if (data?.day != null) stats.push(["Day", String(data.day)])
  if (data?.playersOnline != null) stats.push(["Online now", formatCount(data.playersOnline)])
  if (data?.playersTotal != null) stats.push(["Players", formatCount(data.playersTotal)])
  if (replay) stats.push(["Events recorded", formatCount(replay.events)])
  if (latest != null) {
    const day = new Date(latest * 1000).toISOString().slice(0, 16).replace("T", " ")
    stats.push(["Latest event", `${day} UTC`])
  }

  return (
    <section className="hero hero-compact" data-testid="replay-front">
      <h1 className="hero-title">
        The server's <span className="accent">chronicle</span>
      </h1>
      <Card>
        <p className="hero-kicker">Kaihronicler</p>
        <p className="hero-tagline">
          Every recorded player action on the server. Reading it takes a staff sign-in.
        </p>
        {stats.length > 0 && (
          <Card className="k-facts info-facts" data-testid="replay-front-stats">
            {stats.map(([label, value]) => (
              <div className="k-fact" key={label}>
                <span className="k-fact__label">{label}</span>
                <span className="k-fact__value">{value}</span>
              </div>
            ))}
          </Card>
        )}
      </Card>
    </section>
  )
}
