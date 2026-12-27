# Installed app

eco.coilyco.ai installs from Android Chrome as a standalone app, "COILYCO Eco" (COI-4523).

- **Files.** `frontend/public/manifest.webmanifest`, `frontend/public/sw.js`, `frontend/public/icons/`, registered by `frontend/src/lib/pwa.ts` in production builds only.
- **Data is never saved.** `/preview*`, `/jobs/api` and every other read go to the network as if no worker existed. A saved price would read as new, because the freshness notes time data from when the fetch returned. Offline, a data page swaps its body for one "could not reach the server" panel (`Layout`'s `planes`), so it never says there is no data or how old it is. Home keeps its standing text (COI-4533).
- **What is saved.** The shell at `/`, the hashed `/assets` files it names and their fonts, and the icons. Splats and pictures are saved after their first view.
- **Updates.** Opening the app asks the network first and falls back to the saved shell after 3 seconds, or on a server error. A new shell is stored only after every file it names, so it cannot open blank offline.
- **Removing it.** A browser keeps a worker until it is replaced. To retire this one, ship a `sw.js` that calls `registration.unregister()` rather than deleting the file.

Icons are the colour coilyco mark on its dark ground, from `coilyco/website` `src/images/brand`.
