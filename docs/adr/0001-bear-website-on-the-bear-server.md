# The BEAR website runs on the BEAR server, as its own service

The **BEAR website** is how the owner uses BEAR from a browser, and it is taking over from Discord, whose
upload limits get in the way. It lives in this repo and runs on the BEAR server as its own systemd service
(`bear-web`), next to the Discord bot rather than inside it, so it keeps working when Discord or the bot is
down and is what's left when Discord support stops. Tailscale serves it to the owner's own devices only
(`tailscale serve`, never Funnel), so there is no login.

## Considered Options

- **Keep it on the dev box** (where the first version was built): the dev box read the server over SSH as
  root. Uploads and runs would have been started from another machine, outside BEAR's own run queue, with
  code that is not in git or the offline tests. Dropped.
- **Run it inside the Discord bot's process**: simpler, because it could share the bot's run queue directly,
  but the website would go down whenever the bot can't reach Discord. Dropped.
- **Send website uploads through Discord**: no server change, but it keeps Discord's upload limits, which
  are what the website is for getting away from. Dropped.

## Consequences

- Website runs and Discord runs must share the one limit on how many run at once (`BEAR_MAX_RUNS`), so the
  limit has to live somewhere both services can see, not in the bot's memory.
- Photos uploaded on the website are the only copy (Discord keeps its own), so the website's housekeeping
  can't treat them as copies.
