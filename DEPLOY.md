# Deploying The Lifer to a Fly.io Sprite (Sprites 2)

> This is the guide, written from the documentation and corrected
> afterwards. [DEPLOYED.md](DEPLOYED.md) is the log of the commands
> actually run, in order, including the ones that were wrong. Where
> the two disagree, believe the log.

Run everything below from your own machine, where `flyctl` is logged in.

**Read this first — it changes the shape of the deploy:**

A Sprite is **not** a Fly App. There is no `fly.toml`, no `fly deploy`, no
`fly volumes create`, no `fly secrets set`. A Sprite is one persistent VM that
you create from a container image and then configure with imperative
`fly sprites …` subcommands. `/root/deploy/sprite.json` is a written record of
the intended configuration, not a file any command consumes.

Three consequences:

- **Disk.** You do not attach a volume. Every Sprite has one root disk, and
  the default kind is *durable*: "Everything you write is kept across warm
  stops, cold stops, idle sleep and moves between hosts." So `/data` persists
  as long as you **do not** pass `--ephemeral-disk`. Default size 100 GB.
- **Secrets.** There is no per-Sprite secret store. The Sprites 2 OpenAPI
  schema has no env/secrets endpoint on the Sprite object. Environment goes in
  per-service `--env` flags, or is set inline by the command an automation
  runs. The Pinecone **API key never goes on the Sprite at all** — it lives in
  the connector gateway, which is the whole point of `lifer/connector.py`.
- **Code.** Code reaches the Sprite in the image (`--image`), fixed at
  creation. To ship new code you build a new tag and create a new Sprite — or
  push files in with `fly sprites file push` (see step 8).

Set these once, in your shell:

```sh
export ORG=my-org          # your Fly org slug
export SPRITE=lifer
export IMAGE=ghcr.io/OWNER/lifer:1   # explicit tag; ':latest' is REFUSED
```

---

## 0. Prerequisites

```sh
fly version                # must be v0.5.34 or later for `fly sprites`
fly auth whoami
```

`fly sprites` is the right CLI for a Sprites 2 org. The separate `sprite` CLI
does **not** work against Sprites 2 orgs.

---

## 1. The image, or no image at all

There are two routes. The short one needs no container registry.

### The short route, not the one used

The agent is pure Python standard library. A Sprite created with no
`--image` runs a base Ubuntu, which already has `python3`, so the whole
application is four directories copied onto the Sprite:

```sh
fly sprites file push -o "$ORG" -s "$SPRITE" -p lifer/      /opt/lifer/lifer/
fly sprites file push -o "$ORG" -s "$SPRITE" -p web/        /opt/lifer/web/
fly sprites file push -o "$ORG" -s "$SPRITE" -p run_on_sprite.sh /opt/lifer/run_on_sprite.sh
```

Check the Sprite's Python once, from `fly sprites console`: the code needs
3.11 or later. Nothing else is installed and nothing is compiled.

This route was not used in the end. Docker Desktop's credential helper hung
on the Mac and the GitHub token there had no `write:packages`, so the image
is built by `.github/workflows/image.yml` on GitHub Actions instead, which
already holds a registry credential. The route is kept here because it needs
nothing but flyctl and is the quickest way to stand up a copy.

### The image route

The workflow does this on every push that touches the code:

```sh
docker buildx build --platform linux/amd64 -t "$IMAGE" --push .
```

The package it pushes starts private. Make it public once, under Packages on
the repository page, or Fly cannot pull it without credentials.

The build context is the repository root and the Dockerfile is at its top
level. `linux/amd64` is required. The tag must be explicit: a missing tag,
or `latest`, is refused at Sprite creation.

On a Mac where Docker Desktop's credential helper is configured, this build
can sit for minutes with no output while `docker-credential-desktop` waits
on a keychain prompt behind another window. If the build makes no progress,
that is the first thing to check.

> UNVERIFIED: whether `registry.fly.io` works as the registry for a Sprite
> image with no associated Fly App. Use a registry you already have. For a
> private one, add `--image-auth-from-docker` to the `create` in step 2, or
> `--image-auth "$(printf '%s' 'USER:TOKEN' | base64)"`. Those credentials
> are used only to pull at creation and are not stored.

---

## 2. Create the Sprite

```sh
fly sprites create -o "$ORG" "$SPRITE" \
  --image "$IMAGE" \
  --skip-console
```

Do **not** pass `--ephemeral-disk` — an ephemeral disk is rebuilt from the
image at every cold start and would throw away `lifer.sqlite`.

Optional, to cap the root disk (default durable size is 100 GB, max 1024):

```sh
fly sprites create -o "$ORG" "$SPRITE" --image "$IMAGE" --max-disk-gb 50 --skip-console
```

Check it:

```sh
fly sprites info -o "$ORG" "$SPRITE"
```

---

## 3. Make sure /data exists

The image creates `/data`, and `run_on_sprite.sh` does `mkdir -p /data` anyway.
Confirm it:

```sh
fly sprites exec -o "$ORG" -s "$SPRITE" -- sh -lc 'mkdir -p /data && ls -la /data && df -h /data'
```

Note: `exec` times out after 30 s by default; pass `--timeout` for anything
longer.

---

## 4. Attach the Pinecone connector

The connector holds the Pinecone API key in the gateway; the Sprite never sees
it. Find out what is available to this Sprite:

```sh
fly sprites connectors list -o "$ORG" -s "$SPRITE"
fly sprites connectors find pinecone -o "$ORG" -s "$SPRITE" --json
```

Read two fields out of that JSON: `connector.gateway_base_url` and
`connector.usage_snippet`. **The usage snippet is the authority on the request
path** — see the warning in step 5.

If nothing comes back, the connector has not been provisioned or the Sprite is
not granted access. Connectors are deny-by-default: "a connector with no policy
refuses every Sprite." Provisioning is an **admin action in the Fly.io
dashboard**, not a flyctl command:

1. Open the org's Sprites → Connectors page in the Fly.io dashboard.
2. Add the Pinecone connector and paste the Pinecone API key.
3. In the **Access Configuration** card, grant this Sprite: either
   "Allow all sprites", or a **Name Prefix** of `lifer`, or a **Sprite Label**
   you also put on the Sprite (`fly sprites labels …`).
4. Re-run `fly sprites connectors find pinecone …` to confirm.

> UNVERIFIED: there is no documented `fly sprites connectors create` /
> `provision` subcommand — `fly sprites connectors` is documented only as
> "Find third-party API connectors a sprite can use". The documented
> programmatic alternative to the dashboard is a REST call,
> `POST https://api.sprites.dev/v1/oauth/connections/api_key` with a Bearer
> token and a body of `{"provider": …, "api_key": …, "access_policy": …}` —
> but that endpoint is described on the Sprites **1** connectors page, so
> confirm it applies to your Sprites 2 org before relying on it. Prefer the
> dashboard.

Verify the gateway from inside the Sprite:

```sh
fly sprites exec -o "$ORG" -s "$SPRITE" -- sh -lc 'curl -sS http://sprite.internal/v1/gateway/list'
```

---

## 5. Register the HTTP service on port 8080

The image carries LIFER_DB, PYTHONPATH and PORT already, and its init does
not start the server, so the service owns it:

```sh
fly sprites services register -o "$ORG" -s "$SPRITE" http \
  --port 8080 \
  --protocol http \
  --restart always \
  -- python3 -m web.app
```

The service name `http` matters: that is the one that gets the Sprite's
short URL. The app binds `0.0.0.0:8080`, which is required. `--restart
always` is what brings the page back if the server dies.

`fly sprites services logs` streams and does not return; add `--no-tail`.
`fly sprites services unregister` needs `--yes` when it is not run by hand:
without it the service quietly stays, and nothing says so.

If the Sprite was created from an image whose command starts the server, its
init already holds port 8080 and this service cannot have it. Rather than
recreate the Sprite and lose its URL, give the service another port: the
public URL follows the service named `http` whichever port it binds.

> **About the connector.** The documented gateway path is
> `http://sprite.internal/v1/gateway/<provider>/<connection_id>/<path>`, and
> `lifer/connector.py` now builds exactly that from `PINECONE_CONNECTION`.
> Until that variable is set, `connector.available()` is false and every
> Pinecone call is a no-op, so the agent runs fine without it.
>
> One slug covers everything. Pinecone has a control plane and per-index
> hosts, but the gateway hides that: data calls go under the same slug with
> the index name in the path. Sending them anywhere else returns a 403
> `connection provider mismatch` from the gateway itself. The agent creates
> its index on first use, so there is nothing to set up in Pinecone.
>
> The connector's access policy starts as "allow all", which lets any Sprite
> in the org use the key. Narrowing it to `lifer` in the Fly dashboard is
> worth the ten seconds.
>
> Before trusting any of it, ask the gateway what it offers, from a console
> on the Sprite:
>
> ```sh
> fly sprites console -o "$ORG" "$SPRITE"
> cd /opt/lifer && PINECONE_CONNECTION=YOUR-CONNECTION-ID python3 -m lifer.connector
> ```
>
> That prints the gateway's own list of what this Sprite may reach, then
> stores and recalls one test vector. Set the env on the service and the
> automation only once that round trip succeeds.

Check and view logs:

```sh
fly sprites services list -o "$ORG" -s "$SPRITE"
fly sprites logs -o "$ORG" -s "$SPRITE"
```

> UNVERIFIED: argument order. The quickstart shows
> `fly sprites services register -o my-org -s dev http --port 8080 -- <cmd>`
> (Sprite via `-s`), while the services concept page writes it as
> `fly sprites services register -o ORG SPRITE NAME …` (Sprite positional).
> If the form above is rejected, try
> `fly sprites services register -o "$ORG" "$SPRITE" http --port 8080 …`.
> `fly sprites services register --help` settles it.

---

## 5b. Seed the agent's memory, so day one is not blank

Optional but worth it for a demo. A fresh Sprite starts with an empty
database and its first journal entry reads "too early to say", which is
honest and dull. If you already have a `lifer.sqlite` with genomes read in
it, push it onto the Sprite's durable disk before the first automation
runs:

```sh
fly sprites file push -o "$ORG" -s "$SPRITE" -p seed/lifer-seed.sqlite /data/lifer.sqlite
fly sprites file push -o "$ORG" -s "$SPRITE" -p seed/control-seed.sqlite /data/control.sqlite
```

Checked against flyctl 0.5.43: local path first, then the path on the
Sprite. Pass `-p` always, even when the remote directory exists; without it
the command answers "remote directory /data does not exist".

`run_on_sprite.sh` is committed executable, but if a copy ever arrives
without the bit set, run it as `bash /opt/lifer/run_on_sprite.sh`.

The snapshots live in `seed/` in this repository, so the paths above are
`seed/lifer-seed.sqlite` and `seed/control-seed.sqlite`. Add `-p` if the
parent directory does not exist yet. Nothing breaks if you skip this: the
agent will build the same picture again over its first few days, it will
just say less on day one.

Push it *before* registering the service or running the automation, so
nothing is writing to the file while it is replaced.

## 6. Get the public URL

URLs are private by default (org admins only). To publish the case file:

```sh
fly sprites config update -o "$ORG" "$SPRITE" --url-auth public
fly sprites url -o "$ORG" "$SPRITE"
fly sprites info -o "$ORG" "$SPRITE"
```

The URL is of the form `https://lifer-ORGCODE.sprites.app/`, with a long form
`https://http--lifer--default--$ORG.sprites.app/`. Only HTTP services can be
public, and the service must exist before you make it public — so run step 5
before this one.

The platform does not authenticate callers on a public URL; the app serves a
read-only page, which is what you want here.

> UNVERIFIED: `--public-service NAME` / `--private-service NAME` are documented
> as the per-service switches, but the exact command they hang off is not
> shown. `--url-auth public` on `config update` is the form the quickstart
> gives, so use that.

---

## 7. Schedule the daily run

Automations are the Sprite cron. The schedule is a five-field expression
(minute, hour, day-of-month, month, day-of-week) and runs at most once a
minute. The timezone is an IANA name and **cannot be changed later** — delete
and recreate to change it.

Automations have no `env` field (the `AutomationAction` schema is
`type`/`argv`/`after`/`timeout`), so the command sets its own environment:

```sh
fly sprites automations create -o "$ORG" "$SPRITE" daily \
  --cron '17 3 * * *' \
  --timezone UTC \
  --exec \
  --after sleep_if_woken \
  --timeout 30m \
  --paused \
  -- /bin/sh -lc 'LIFER_GENOMES_PER_DAY=12 LIFER_CONTROL_DB=/data/control.sqlite /opt/lifer/run_on_sprite.sh >>/data/daily.log 2>&1'
```

`--after sleep_if_woken` lets the Sprite go back to sleep if the automation is
what woke it, which is what you want for a once-a-day batch. `--timeout`
defaults to 300 s; the daily job reads a dozen genomes over the network, so
raise it.

Manage it:

```sh
fly sprites automations list -o "$ORG" "$SPRITE"
fly sprites automations get -o "$ORG" "$SPRITE" daily
fly sprites automations run -o "$ORG" "$SPRITE" daily     # run now, don't wait a day
fly sprites automations pause -o "$ORG" "$SPRITE" daily
fly sprites automations delete -o "$ORG" "$SPRITE" daily --yes
```

Run it once by hand before trusting the schedule:

```sh
fly sprites automations run -o "$ORG" "$SPRITE" daily
fly sprites exec -o "$ORG" -s "$SPRITE" --timeout 60s -- sh -lc 'tail -40 /data/daily.log'
```

> UNVERIFIED: that `--exec` is a bare boolean flag taking the command after
> `--`. The docs show `--wake` as a bare flag for the wake action, and show
> `--exec` with `--after` / `--timeout` and a trailing command, but do not
> print that example's full line. Run
Checked against flyctl 0.5.43: `--exec` is a bare flag with the command
after `--`, and `--timeout 30m` is a valid duration.

`--paused` creates the automation without arming it, so the job can be run
once by hand and watched before it is let loose:

```sh
fly sprites automations run    -o "$ORG" "$SPRITE" daily
fly sprites automations get    -o "$ORG" "$SPRITE" daily   # run returns when accepted, not finished
fly sprites automations resume -o "$ORG" "$SPRITE" daily
```

---

## 8. Shipping a code change later

The image is fixed at creation, so the clean path is: build a new tag, create
a replacement Sprite, and copy `/data/lifer.sqlite` across. For a hackathon,
the fast path is to push files straight in and restart the service:

```sh
fly sprites file push -o "$ORG" -s "$SPRITE" ./lifer/daily.py /opt/lifer/lifer/daily.py
fly sprites services restart -o "$ORG" -s "$SPRITE" http
```

> UNVERIFIED: the exact argument order of `fly sprites file push` (local then
> remote, and whether it takes `-s`). The quickstart names the command but does
> not show a full invocation. `fly sprites file --help` settles it. The
> documented always-works fallback is a shell: `fly sprites console -o "$ORG"
> -s "$SPRITE"`, or `scp` over SSH to
> `"$SPRITE"--default--"$ORG"@sprites.dev`.

---

## 9. Outbound network

Nothing to do. With no rules — the default — a Sprite reaches the whole public
internet, which covers InterPro, UniProt, AlphaFold, ENA and Europe PMC.

Only if you later add an egress policy: once **any** rule exists, everything
not allowed is denied, so you would need to allow those five hosts explicitly.

```sh
fly sprites network-policy -o "$ORG" --help    # inspect before changing anything
```

> UNVERIFIED: the flyctl spelling of the network-policy subcommands. The docs
> show them over SSH (`ssh my-org@sprites.dev sprite network-policy get dev`,
> and `set` with `--input-json`) and note an HTTP API at
> `/sprites/<name>/policy/network`. `fly sprites network-policy` is listed as a
> subcommand but its flags are not documented.

---

## Teardown

```sh
fly sprites destroy -o "$ORG" "$SPRITE"
```

Permanent, and it takes the SQLite file with it. Snapshot first if the journal
matters:

```sh
fly sprites checkpoint -o "$ORG" "$SPRITE"   # UNVERIFIED: exact subcommand/flags
```
