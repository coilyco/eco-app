# `/api/v1/labor-board` and `/api/v1/towns` DTO contract

The job board and per-town missing-professions page on eco.coilyco.ai (COI-5310) reads these two routes. They serve as
JSON what eco-mods `LaborBoard` (`/labor`, `/towns`) already reads in-process, with the same selection rules, so the
page and the chat commands agree. Both are read-only and take the same `X-API-Key: <admin token>` as the other
`/api/v1/*` routes. Neither carries ids, admin flags, or last-seen times.

## `GET /api/v1/labor-board`

One row per unfinished work order whose labour left is at least 1:

```jsonc
{ "recipe": "Lumber",              // recipe display name, " Recipe" trimmed
  "table": "Carpentry Table",      // the crafting object's name
  "owner": "Haj_Abdallah",         // the order's owner, or null
  "laborLeft": 1830,               // LaborFullCost - LaborPerformed, for the whole order
  "laborTotal": 2400,              // LaborFullCost
  "requiredSkills": [ { "name": "Carpentry", "level": 1 } ],  // [] means no skill is needed
  "location": { "x": 612, "y": 71, "z": 405 },               // block coords of the table, or null
  "nearestTown": "Riverton" }      // the nearest founded town, or null when there is none
```

The scan walks every world object, so the server holds its result for 30 seconds. Poll at 60 seconds or slower.
Distance depends on who is looking, so it is not a field. The page sorts.

## `GET /api/v1/towns`

One row per founded settlement:

```jsonc
{ "name": "Riverton",
  "location": { "x": 640, "y": 70, "z": 400 },   // or null
  "active": true,                                // Settlement.IsActive, the set /status counts
  "citizenCount": 10,
  "citizens": [ { "name": "thejaxx",
                  "specialties": [ { "name": "Cooking", "level": 3, "maxLevel": 7 } ] } ] }
```

A specialty is a skill that is a specialty, not a root skill, and above level 0. A player in no town is any `/skills`
player who appears in no town's `citizens`.

## Matching rules

- A skill's `name` is its `DisplayName` in both `requiredSkills` and `specialties`, so an order's need matches a
  town's holders by string.
- Row key for an order: `location`, `recipe`, `owner`, with array position as the tie-break. There is no table id,
  because Eco renumbers world objects on every load, so an id would not survive a server restart.
- A partial list is valid. An object the scan cannot read cleanly is skipped, as in the stores contract.

## Local development

`just run-shell-jobs` serves both routes with mock data on `:5100`, from `shell/MockLaborBoardController.cs`.
