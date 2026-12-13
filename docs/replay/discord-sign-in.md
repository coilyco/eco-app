# Discord staff sign-in

A member of one Discord server who holds the staff role can open `/replay` without the page
password (COI-4486). The password keeps working beside it.

## Turn it on

All five must be set, else the sign-in is off and the button is not drawn.

* `DISCORD_OAUTH_CLIENT_ID` and `DISCORD_OAUTH_CLIENT_SECRET` - a Discord application whose
  redirect is `<ECO_PUBLIC_SITE_URL>/auth/discord/callback`. No bot is needed.
* `DISCORD_GUILD_ID` and `DISCORD_STAFF_ROLE_ID` - the server and the role that may read.
* `DISCORD_SESSION_KEY` - at least 64 hex characters.

## What happens

`GET /auth/discord/login` sends the browser to Discord with `state` and PKCE, asking for
`identify guilds.members.read`. The callback reads the user's own roles in that one server
with their token, then drops the token. A staff member gets the `eco_discord_session` cookie.
Anyone else returns to `/replay?signin=not_staff`.

## Limits

* A session lasts 7 days, and roles are not re-checked inside it. Removing someone's role
  takes effect when their session ends.
* A new `DISCORD_SESSION_KEY` ends every session at once. There is no single-user sign-out.
* A leaked key lets its holder forge a session.

## The front door

`GET /preview/replay-front.json` is public: cycle, day, player counts, the number of events
and the time of the newest one. No names. It is read at most once a minute.
