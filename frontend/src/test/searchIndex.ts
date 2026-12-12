// A small recipe graph for the search tests (COI-4518): a tag whose members
// share a head noun, a tag that shares its name with an item, and a skill.

const part = (item: string, displayName: string, isTag = false) => ({ item, displayName, quantity: 1, isTag })

export const SEARCH_INDEX = {
  recipes: [
    {
      name: "HewnLog",
      displayName: "Hewn Log",
      product: part("HewnLogItem", "Hewn Log"),
      ingredients: [part("Wood", "Wood", true)],
      byproducts: [],
    },
    {
      name: "Charcoal",
      displayName: "Charcoal",
      product: part("CharcoalItem", "Charcoal"),
      ingredients: [part("BirchLogItem", "Birch Log")],
      byproducts: [],
    },
  ],
  tags: {
    Wood: ["BirchLogItem", "OakLogItem", "SaguaroRibItem"],
    HewnLog: ["HewnLogItem", "SoftwoodHewnLogItem"],
    Profession: ["LoggingSkill"],
    "World Object": ["WoodShelfObject", "BirchLogStacked1Block"],
  },
}
