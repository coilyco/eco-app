# Server status JSON

`GET /preview/eco-info.json` serves the facts DiscordLink's Server Status embed showed in #eco-info, so Echo's text widget can replace that embed (COI-5436). `?server=` passes through like every preview route.

## Fields

- `playerCount` - `online`, `total`, and `text` as `5 Online / 56 Total`.
- `clock` - `day`, `time` (`HH:MM`), and `text` as `Day 9 00:21`. Day 1 starts when the world does, the same count the game and DiscordLink use.
- `meteor` - `impactUnix`, `impactISO`, and `discord` as `<t:UNIX:R>`, a Discord countdown, on a minute boundary so repeated reads agree. Null when the world has no meteor.
- `onlinePlayers[]` - `name`, `isAdmin`, `sessionSeconds`, `session` (`HH:MM`), `label` (`[Admin]name` for admins), and `line` (`label - session`). Sorted by name, case-insensitive.
- `settlements[]` - `name`, `activeCitizens`, `influence`, `leader`, `leaderLabel`, and `line`, as `Underground Utopia - 6 citizens, 113 influence - leader [Admin]reihtnog` with unknown parts dropped. Ordered by influence when the jobs mod answers.
- `elections[]` - `name`, `endsUnix`, `discord` countdown, and `line` as `<name> - ends <t:UNIX:R>`. An empty list means no open elections.

Every `line` is a non-null string, and `onlinePlayers[].line` is the bare label while the session is unknown. The lists are never null, because Echo's widget keeps its last message when a placeholder resolves to null.
- `warnings[]` - one line per source that failed.

## Sources

- `/info` gives the player count, clock, meteor, and who is online. If it fails, the route returns a 502.
- The civic endpoints (`/api/v1/elections/titles`, `/api/v1/elections`) give the settlement names, their leaders, and the elections. If they fail, `settlements` and `elections` are empty lists and `warnings` names the failure.
- The jobs mod's `/api/v1/status` gives session times, admin flags, active citizens, and influence. Each rule copies DiscordLink's, so the two show the same numbers. Influence is the settlement's recursive culture total. Without the mod, those fields are null and the settlements fall back to the civic titles.
