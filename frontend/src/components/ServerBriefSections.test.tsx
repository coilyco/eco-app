import { cleanup, render, screen, within } from "@testing-library/react"
import { afterEach, describe, expect, it } from "vitest"
import { SkillTreesSection } from "./ServerBriefSections"
import { SERVER_BRIEF, type ServerBrief } from "../lib/serverBrief"

afterEach(cleanup)

const withSkills = (skillTrees: ServerBrief["skillTrees"]): ServerBrief => ({ ...SERVER_BRIEF, skillTrees })

describe("SkillTreesSection", () => {
  it("lists skills that need no other skill first, beside the chains", () => {
    render(
      <SkillTreesSection
        brief={withSkills({ pickOne: [], chains: [["Farming", "Milling"]], standalone: ["Recycling", "Painting"] })}
      />,
    )
    const note = screen.getByTestId("home-standalone-skills")
    expect(within(note).getByText("Recycling")).toBeInTheDocument()
    expect(within(note).getByText("Painting")).toBeInTheDocument()
    expect(within(screen.getByTestId("home-skill-trees")).queryByText("Recycling")).not.toBeInTheDocument()
  })

  it("leaves the note out when every skill sits in a chain", () => {
    render(<SkillTreesSection brief={withSkills({ pickOne: [], chains: [["Farming", "Milling"]], standalone: [] })} />)
    expect(screen.queryByTestId("home-standalone-skills")).not.toBeInTheDocument()
  })
})
