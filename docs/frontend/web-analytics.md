# Web analytics

eco-app loads the Cloudflare Web Analytics beacon on its pages when, and only
when, the service has a token in `CF_WEB_ANALYTICS_TOKEN` (COI-3977).

## What a visitor gets

* **With a token**, every page of the SPA shell carries one inline loader in
  `<head>` that adds `beacon.min.js`. The MCP cards and JSON APIs carry none.
* **A browser is left out** once it visits with `?no-analytics=1` (`=0` undoes
  it, COI-4722), and so is one reporting `navigator.webdriver`.
* **Without one**, the served shell is unchanged and nothing reaches Cloudflare.
* **With a value of the wrong shape**, no page loads the beacon, the service
  keeps serving, and it logs one warning naming the variable and not the value.
* **Either way**, every page footer links
  [Privacy](https://coilyco.ai/privacy/).

## Where the token comes from

The token is never committed. It lives in AWS SSM at
`/cloudflare/web-analytics/coilyco.ai`, one Cloudflare site for every
`coilyco.ai` subdomain, and the deploy puts it in the environment. It is read once
at startup, so a new value needs a restart. The shell's `ETag` covers the tag, so
a browser holding the old shell picks it up on its next load.

## Turning it on

The privacy page must name `eco.coilyco.ai`, including what the service records
itself, no later than the deploy that supplies the token. That page lives in the
website repository.
