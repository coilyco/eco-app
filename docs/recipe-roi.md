# Recipe ROI

Every recipe's return at typical market prices, shown on its card on the item page, compared side by side when an item has more than one recipe, and listed at `/recipes/net-negative` when it loses money (COI-4773).

## The number

- **Net per craft** - outputs (product and byproducts) times their reference price, minus ingredients times theirs. One craft deep, never recursive, since `cost.py` marks unrelated leaves unpriced and one miss nulls its whole roll-up.
- **Reference price** - the trade norms' `referencePrice` over all stages, one overall average for the balance pass (Kai, COI-6391), so it never switches to a stage bucket when the live world upgrades. Item pages and `price_by_stage` keep the live stage. A tag ingredient takes its cheapest priced member.
- **Range** - each line also has a low and high total from the item's interquartile trade range, as fractions of its median, trade-weighted over past cycles in each cycle's primary currency. An item with fewer than 10 such trades takes ±25% instead. The recipe's range runs from the worst case (outputs low, inputs high) to the best case.
- **Verdict** - positive or negative only when the whole range is on that side of zero. A range that includes zero is neutral, and the flagged list shows only clearly negative recipes. Any line with no reference price makes it unknown, and an unknown never carries a number (Kai's follow-up on COI-4773).
- **Skill unlocks** - a recipe making a skill book or scroll (named `SkillBook`/`SkillScroll`, or in the Skill Books / Skill Scrolls tags) is worth its unlock, not a trade price. It takes the `skill` verdict, "not market-priced: skill unlock", carries no number, and stays out of the flagged list and the mod ranking. Research papers stay priced (Kai, COI-4773), but a recipe making one takes the `research` verdict, "research input: consumed for upgrade modules and skill books, rarely sold", keeps its numbers, and stays out of the positive, neutral and negative counts and the flagged list (COI-6393). A paper is an item named `ResearchPaper` or a member of the Basic, Advanced or Modern Research tags. The `/uses/price` page says the same for a paper and prices it from craft cost and its past-cycle price, since its shop and sales panels are usually empty.
- **Labor** - labor calories are a cost line at 1 currency per 1,000 calories, the community convention (COI-5374), so they count in the inputs, the range and the verdict. The rate lives in one place, `src/eco_mcp_app/labor_price.py`, and every payload carries it as `calorieRate` with its method, so a market-derived rate can replace it there. `caloriePrice` (per calorie) overrides it, and `minutePrice` adds a net-of-craft-time figure. Craft time is otherwise unpriced.
- Quantities are base amounts, before upgrade modules and talents.

## Which mod

`recipe_roi.recipe_mods` reads the Mods tree mounted at `ECO_MODS_DIR`. A `class X : RecipeFamily` under `Mods/UserCode/<Mod>/` is that mod's, `__core__` and the server's `UserCode/AutoGen` overrides are vanilla, and a mod redeclaring a vanilla recipe stays vanilla. Tag-variant recipes (Hardwood Lumber) take their family's mod, and the rest fall back to the mod whose code names them. Unmounted, every recipe is `unattributed`.

## Programmatic use

`/preview/recipe-roi.json` takes `product`, `recipe`, `verdict` (`negative` for the flagged list, sorted worst first), `caloriePrice` and `minutePrice`. It returns `coverage`, a per-mod `byMod` summary over the whole graph, and the rows. Code in `src/eco_mcp_app/recipe_roi.py`, pages in `frontend/src/components/RecipeRoi.tsx` and `frontend/src/pages/RecipesNetNegative.tsx`.
