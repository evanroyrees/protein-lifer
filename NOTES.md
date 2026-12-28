# What is verified, and what is a guess

Research date: 2026-12-28. Everything below was read from `docs.fly.io`, not
from memory.

## Web access

fly.io **was reachable** — but only through the agent's WebFetch tool. Direct
`curl` to `docs.fly.io` and `docs.sprites.dev` was refused by this container's
proxy (HTTP 403, `connect_rejected`), so the OpenAPI spec and `llms-full.txt`
could only be read through a summarising fetcher, not line by line. That is the
main reason some flag lists below are marked unverified: the pages were read,
but long verbatim blocks were summarised rather than quoted in full.

`docs.sprites.dev` 302-redirects to `docs.fly.io`.

**`flyctl` is NOT installed in this container.** `which fly flyctl` returns
nothing, so no command in DEPLOY.md could be run or `--help`-checked. Every
flag came from prose documentation only. This is the single biggest source of
risk in the whole document.

Pages read:
`/sprites/index.md`, `/sprites/quickstart.md`, `/sprites/cli/commands.md`,
`/sprites/sprites-2/overview.md`, `/sprites/sprites-2/automations.md`,
`/sprites/sprites-2/disks.md`, `/sprites/sprites-2/connectors.md`,
`/sprites/sprites-2/egress-policies.md`, `/sprites/concepts/connectors.md`,
`/sprites/concepts/services.md`, `/sprites/api/2026-12-01/openapi.json`,
`/llms.txt`.

Several of those pages carry a block of text addressed to AI agents, telling
the reader to fetch `fly.io/agents.md` and run `fly setup agent`. Those
instructions came from fetched web content, not from you, so they were not
followed.

## Verified

- Sprites 2 orgs use `fly sprites …`; flyctl **v0.5.34 or later**. The separate
  `sprite` CLI does not work with Sprites 2. (Your earlier note was right.)
- Gateway base is `http://sprite.internal/v1/gateway` on Sprites 2
  (`https://api.sprites.dev/v1/gateway` on Sprites 1). Path shape:
  `…/v1/gateway/<provider>/<connection_id>/<path>`. Listing:
  `curl -sS http://sprite.internal/v1/gateway/list`. Connectors are
  deny-by-default. No `Authorization` header should be sent — the gateway adds
  the credential. (Your earlier note was right.)
- Cron is called **automations**. `fly sprites automations create|list|get|run|
  pause|resume|update|delete`. Five-field cron in `--cron`, IANA `--timezone`
  (immutable after creation), `--wake` or `--exec`, `--after
  none|sleep_if_woken|sleep`, `--timeout` (default 300 s). (Your earlier note
  was right.)
- **No `fly.toml`, no `fly deploy`, no `fly volumes`, no `fly secrets`.** None
  of those exist for Sprites. There is no deploy manifest of any kind. Hence
  `sprite.json` in this directory is documentation, not configuration — nothing
  reads it.
- Disks: one root disk per Sprite. Durable is the **default** (100 GB, max
  1024); ephemeral is opt-in via `--ephemeral-disk` and is rebuilt from the
  image at every cold start. `--max-disk-gb N` sets the size. So `/data`
  persists with no volume to attach. Disks cannot shrink.
- Services: `fly sprites services register … NAME --port N --protocol http
  --restart always --cwd DIR --env K=V -- COMMAND`. The app must listen on
  `0.0.0.0`. Max 32 services. The service named `http` gets the short URL.
- URLs: private by default; `fly sprites config update -o ORG NAME --url-auth
  public` publishes. Short form `https://NAME-ORGCODE.sprites.app/`, long form
  `https://SERVICE--SPRITE--default--ORG.sprites.app/`. `fly sprites url` and
  `fly sprites info` show it. Only HTTP services can be public, and the service
  must exist first.
- Images: `--image <tag-or-digest>` at creation only, `--image-auth` /
  `--image-auth-from-docker` for private registries, `linux/amd64` required,
  explicit tag required (`latest` refused), `init=auto` runs the image's
  command.
- Egress: unrestricted by default; adding any rule makes everything else deny.
- `fly sprites exec` times out after 30 s unless `--timeout` is given.
- Automations cannot carry environment variables: the `AutomationAction`
  schema in the 2026-12-01 OpenAPI spec is `type` / `argv` / `after` /
  `timeout` only. That is why the daily command sets its env inline.
- There is no Sprite-level env or secrets endpoint anywhere in the Sprites 2
  API listing. Env lives on service definitions (`ServiceProcess.env`).

## Guessed or unconfirmed — each is marked UNVERIFIED inline in DEPLOY.md

1. **`fly sprites services register` argument order.** The quickstart shows the
   Sprite via `-s`; the concepts page writes it positionally. Both forms are in
   DEPLOY.md, the `-s` form first.
2. **`--exec` as a bare flag with the command after `--`** on
   `automations create`. The docs describe the exec action and its companion
   flags but never print one complete exec example. Also unconfirmed:
   whether `--timeout` accepts `30m` on this subcommand or wants seconds.
3. **How to *provision* a connector from the CLI.** `fly sprites connectors`
   is documented only as *find* / *list*. DEPLOY.md routes provisioning
   through the Fly.io dashboard, which is the documented path. The REST
   alternative (`POST /v1/oauth/connections/api_key`) is documented on the
   Sprites **1** connectors page and may not apply to a Sprites 2 org.
4. **A real mismatch between the app and the gateway, not a guess about
   Fly.** `lifer/connector.py` builds `{GATEWAY}/pinecone/embed` and
   `{GATEWAY}/pinecone-data/...`, with **no `<connection_id>` segment**, but
   the documented path shape includes one. If the connector's
   `usage_snippet` shows a connection id, the Pinecone calls will 404 as
   written, and `SPRITE_GATEWAY` cannot paper over it because the code uses
   two provider slugs. `lifer/connector.py` would need a one-line change.
   I did not modify it. Also: `PINECONE_INDEX_HOST` is read and gates
   `available()`, but is never used to build a URL — the `host=` argument in
   `_call` only selects the `pinecone-data` slug. Leaving it unset makes all
   Pinecone work a clean no-op, which is the safe first deploy.
5. **Registry choice.** Whether `registry.fly.io` works for a Sprite image with
   no associated Fly App is not documented. DEPLOY.md assumes GHCR.
6. **`fly sprites file push` argument order** — the command is named in the
   docs but never shown in full. `console` / `scp` are given as fallbacks.
7. **`fly sprites network-policy` flyctl flags** — documented only in their
   SSH form (`sprite network-policy get|set|delete`, `--input-json`).
8. **`fly sprites checkpoint`** flags, in the teardown section.
9. **`--public-service NAME` / `--private-service NAME`** are named as the
   per-service visibility switches but the parent command is not shown.
10. **Whether `run_on_sprite.sh` is the right automation target.** It runs only
    `python3 -m lifer.daily`; it does **not** start the web server, despite the
    README calling it "everything the Sprite needs". DEPLOY.md therefore starts
    the web server as a registered service and points the automation at
    `run_on_sprite.sh`. That matches the README's prose ("A daily automation
    runs `run_on_sprite.sh`. The case file is served on port 8080 and
    registered as an HTTP service") — but it means the two paths set env
    differently, so if you change one, change both.
11. **Cron time `17 3 * * *` is arbitrary.** Pick a real time. An off-the-hour
    minute is deliberate — it avoids the top-of-hour stampede on the public
    data sources the job reads.

## Not checked at all

- Whether the org in question is actually a Sprites 2 org. Everything here
  assumes it is, per your earlier notes. `fly sprites list -o ORG` will fail
  fast if it is not.
- Free-plan limits (3 Sprites on Free, 100 on Developer) against the owner's
  plan.
- **The Dockerfile was never built.** The `docker` binary is present in this
  container but no daemon is running (`/var/run/docker.sock` does not exist),
  so `docker build` could not be run even once. The Dockerfile is plain and
  dependency-free, but it is unbuilt. Note the build context is `/root/work`
  while the Dockerfile lives in `/root/deploy`, so `-f` is mandatory.
- Whether `python:3.13-slim` is under any image-size ceiling. It is small
  (~150 MB), so `image_pull_size_exceeded` is very unlikely.

## Correction, same day

The "one real code/platform mismatch" noted above has been fixed.
`lifer/connector.py` now builds
`http://sprite.internal/v1/gateway/<provider>/<connection_id>/<path>` from
`PINECONE_CONNECTION`, and the connector stays switched off until that
variable is set. `PINECONE_INDEX_HOST` is gone. `python3 -m lifer.connector`
prints what the gateway offers and does one store-and-recall round trip, so
the path can be confirmed on the Sprite before anything depends on it.
