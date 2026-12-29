import Card from "../components/Card"
import Disclosure from "../components/Disclosure"
import FreshnessNote from "../components/FreshnessNote"
import Layout from "../components/Layout"
import {
  fetchBalance,
  type BalancePart,
  type RecipeChange,
  type RecipeField,
  type RecipeGroup,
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

const NOUN: Record<RecipeField, string> = {
  ingredients: "ingredient",
  byproducts: "byproduct",
  product: "product amount",
  laborCost: "labor",
  craftMinutes: "craft time",
  skill: "skill gate",
}

function times(v: number | string): string {
  return `×${v}`
}

// What a group changed, as a person reads it: "Fiberglass ingredient ×0.55".
export function changeText(g: RecipeGroup): string {
  const noun = NOUN[g.field]
  const { type, value } = g.change
  if (g.itemTag) return `a ${g.itemTag} ${noun} ${times(value)}, different items`
  const what = g.item ? `${g.itemName} ${noun}` : noun
  if (type === "x") return `${what} ${times(value)}`
  if (type === "added") return `${g.itemName} ${noun} added, ${value} each`
  if (type === "removed") return `${what} removed`
  if (g.field === "skill") {
    const skill = JSON.parse(String(value)) as { name: string; level: number } | null
    return skill ? `skill gate ${skill.name} ${skill.level}` : "skill gate removed"
  }
  return `${what} set to ${value}`
}

function GroupRows({ groups, rows }: { groups: RecipeGroup[]; rows: RecipeChange[] }) {
  const byName = new Map(rows.map((r) => [r.recipe, r]))
  return (
    <>
      {groups.map((g, i) => {
        const members = g.recipes.map((n) => byName.get(n)).filter((r): r is RecipeChange => !!r)
        const of = g.tagRecipes !== null && g.tagRecipes >= members.length ? ` of ${g.tagRecipes}` : ""
        return (
          <Disclosure
            key={`${g.tag}-${i}`}
            id={`balance-group-${g.mod}-${i}`}
            title={`${g.tag}: ${changeText(g)}`}
            meta={`${members.length}${of} recipes`}
            defaultOpen={false}
            testId="balance-group"
          >
            <RecipeTable rows={members} />
          </Disclosure>
        )
      })}
    </>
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
  const tagGroups = recipes?.groups ?? []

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
            {groups.map(([mod, rows]) => {
              const shared = tagGroups.filter((g) => g.mod === mod)
              const single = rows.filter((r) => r.left > 0)
              return (
                <Disclosure
                  key={mod}
                  id={`balance-mod-${mod}`}
                  title={mod}
                  meta={
                    shared.length > 0
                      ? `${formatCount(rows.length)} recipes: ${shared.length} groups, ${single.length} alone`
                      : formatCount(rows.length)
                  }
                  defaultOpen
                  testId="balance-mod"
                >
                  {shared.length > 0 && <GroupRows groups={shared} rows={rows} />}
                  {shared.length > 0 && single.length > 0 && (
                    <h3 className="section-title">Changes to one recipe</h3>
                  )}
                  {single.length > 0 && <RecipeTable rows={single} />}
                </Disclosure>
              )
            })}
          </section>
        </>
      )}
    </Layout>
  )
}
