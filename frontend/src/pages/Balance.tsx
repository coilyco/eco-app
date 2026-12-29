import Card from "../components/Card"
import Disclosure from "../components/Disclosure"
import FreshnessNote from "../components/FreshnessNote"
import Layout from "../components/Layout"
import {
  fetchBalance,
  type BalancePart,
  type RecipeChange,
  type RecipeField,
  type RecipeSide,
  type SettingValue,
} from "../lib/balanceApi"
import { formatCount } from "../lib/format"
import { useFreshData } from "../lib/useFreshData"

// Numbers only: every server setting and recipe that differs from the base game, and the date
// and commit each section reflects. Both sections are read from files, so neither waits on the
// running server. The same data is JSON at /preview/balance.json.

const ABSENT = "—"
const SERVER_OVERRIDE = "server override"

function day(iso: string): string {
  return `${iso.slice(0, 10)} UTC`
}

export function showValue(v: SettingValue): string {
  if (v === null) return ABSENT
  return String(v)
}

const parts = (list: BalancePart[]) => list.map((p) => `${p.quantity} ${p.displayName}`).join(", ")

function SideCell({ side, fields, label }: { side: RecipeSide; fields: RecipeField[]; label: string }) {
  const lines: [RecipeField, string][] = [
    ["ingredients", `In: ${parts(side.ingredients)}`],
    ["product", `Out: ${parts([side.product])}`],
  ]
  if (side.byproducts.length) lines.push(["byproducts", `Also: ${parts(side.byproducts)}`])
  lines.push(["laborCost", `Labor: ${side.laborCost}`], ["craftMinutes", `Time: ${side.craftMinutes} min`])
  lines.push(["skill", side.skill ? `Skill: ${side.skill.name} ${side.skill.level}` : "Skill: none"])
  return (
    <td data-label={label}>
      {lines.map(([field, text]) => (
        <div key={field}>{fields.includes(field) ? <strong>{text}</strong> : text}</div>
      ))}
    </td>
  )
}

function RecipeTable({ rows }: { rows: RecipeChange[] }) {
  // A group is one mod or the server's own overrides, so its rows share a baseline.
  const baseline = rows[0].baseline === "base game" ? "Base game" : "As imported"
  return (
    <table tabIndex={0} className="ledger-table balance-recipes">
      <thead>
        <tr>
          <th>Recipe</th>
          <th>{baseline}</th>
          <th>This server</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((r) => (
          <tr key={r.recipe} data-testid="balance-recipe">
            <td>{r.displayName}</td>
            <SideCell side={r.vanilla} fields={r.fields} label={baseline} />
            <SideCell side={r.ours} fields={[]} label="This server" />
          </tr>
        ))}
      </tbody>
    </table>
  )
}

function byMod(rows: RecipeChange[]): [string, RecipeChange[]][] {
  const groups = new Map<string, RecipeChange[]>()
  for (const r of rows) groups.set(r.mod, [...(groups.get(r.mod) ?? []), r])
  // The base game comparison leads, then each mod against its own import.
  const lead = (mod: string) => (mod === SERVER_OVERRIDE ? 0 : 1)
  return [...groups.entries()].sort(([a], [b]) => lead(a) - lead(b) || a.localeCompare(b))
}

export default function Balance() {
  const plane = useFreshData("recipes", (signal) => fetchBalance(signal), [])
  const data = plane.data
  const recipes = data?.recipes
  const groups = byMod(recipes?.recipes ?? [])

  return (
    <Layout planes={[plane]}>
      <section className="hero hero-compact">
        <h1 className="hero-title">Balance against the base game</h1>
        <Card>
          {data?.settings.source && (
            <p className="hero-sub" data-testid="balance-settings-source">
              Settings as of {day(data.settings.source.committedAt)}, commit {data.settings.source.commit}.
            </p>
          )}
          {recipes?.source && (
            <p className="hero-sub" data-testid="balance-recipes-source">
              Recipes as of {day(recipes.source.committedAt)}, commit {recipes.source.commit}.
            </p>
          )}
          <FreshnessNote plane="recipes" loadedAt={plane.loadedAt} />
        </Card>
      </section>

      {plane.error && !data && (
        <Card as="p" className="k-empty empty-note" data-testid="balance-error">
          The balance numbers can't load right now. Try again in a minute.
        </Card>
      )}
      {!data && !plane.error && <Card as="p" className="k-empty empty-note">Loading…</Card>}

      {data && (
        <>
          <section aria-labelledby="balance-settings">
            <h2 className="section-title" id="balance-settings">
              Server settings
            </h2>
            {!data.settings.available && (
              <Card as="p" data-testid="balance-settings-missing">
                The settings comparison is not available on this server.
              </Card>
            )}
            {data.settings.files.map((f) => (
              <Card key={f.file} data-testid="balance-settings-file">
                <h3 className="section-title">{f.file}</h3>
                <table tabIndex={0} className="ledger-table">
                  <thead>
                    <tr>
                      <th>Setting</th>
                      <th>Base game</th>
                      <th>This server</th>
                    </tr>
                  </thead>
                  <tbody>
                    {f.changes.map((c) => (
                      <tr key={c.setting}>
                        <td>{c.setting}</td>
                        <td>{showValue(c.vanilla)}</td>
                        <td>{showValue(c.ours)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </Card>
            ))}
          </section>

          <section aria-labelledby="balance-recipes">
            <h2 className="section-title" id="balance-recipes">
              Recipes
            </h2>
            {!recipes?.available && (
              <Card as="p" data-testid="balance-recipes-missing">
                The recipe comparison is not available on this server.
              </Card>
            )}
            {recipes?.available && groups.length === 0 && (
              <Card as="p" data-testid="balance-recipes-empty">
                No recipe differs from the base game.
              </Card>
            )}
            {groups.map(([mod, rows]) => (
              <Disclosure
                key={mod}
                id={`balance-mod-${mod}`}
                title={mod}
                meta={formatCount(rows.length)}
                defaultOpen
                testId="balance-mod"
              >
                <RecipeTable rows={rows} />
              </Disclosure>
            ))}
          </section>
        </>
      )}
    </Layout>
  )
}
