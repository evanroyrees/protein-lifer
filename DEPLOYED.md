# What was actually run

`DEPLOY.md` is the guide. This is the log: the real `fly sprites` commands
that put this agent on a Sprite on 29 December 2026, in the order they were
run, including the ones that turned out to be wrong. Where the two differ,
believe this file.

flyctl 0.5.43. `fly` is `~/.fly/bin/fly`. Read-only checks are left out.

### 1. Create the Sprite

```sh
fly sprites create -o personal lifer \
  --image ghcr.io/evanroyrees/protein-lifer:1 --skip-console
```

The image at the time still started the web server as its command. That is
the root of the awkwardness in step 3.

### 2. Seed its memory

```sh
fly sprites file push -o personal -s lifer -p seed/lifer-seed.sqlite   /data/lifer.sqlite
fly sprites file push -o personal -s lifer -p seed/control-seed.sqlite /data/control.sqlite
```

`-p` is required even when the remote directory exists. Without it: "remote
directory /data does not exist".

### 3. The service, first attempt — failed

Registering `http` on port 8080 with a command failed with **Address already
in use**: the Sprite's init was already serving on 8080. As a stopgap the
service was registered as an endpoint with no command. Superseded by step 7.

### 4. Make the page public

```sh
fly sprites config update -o personal lifer --url-auth public
```

### 5. A restore point, before changing anything

```sh
fly sprites checkpoint create -o personal -s lifer
```

Plus copies of both databases into `/data/backup-2026-12-29`, taken with
Python's `sqlite3` backup through `fly sprites exec`.

### 6. Push new code, and the service in its final form

```sh
fly sprites file push -o personal -s lifer -p lifer/*.py   /opt/lifer/lifer/
fly sprites file push -o personal -s lifer -p web/app.py   /opt/lifer/web/app.py

fly sprites services register -o personal -s lifer http \
  --port 8081 --protocol http --restart always --cwd /opt/lifer \
  --env LIFER_DB=/data/lifer.sqlite --env PYTHONPATH=/opt/lifer --env PORT=8081 \
  -- python3 -m web.app
```

Port 8081, not 8080, because init still holds 8080 on this Sprite. The
public URL follows the service named `http` whichever port it binds, so the
address is unaffected. The Sprite was deliberately **not** recreated to tidy
this up: recreating would most likely change the URL, and a stable address
was worth more than a tidy port.

**On a fresh Sprite this does not arise.** The current image's command is
`sleep infinity`, so init leaves 8080 alone and steps 3 and 6 collapse into
one `register` on port 8080. That path has not been tested.

### 7. Pinecone

```sh
fly sprites connectors find pinecone -o personal -s lifer --json

fly sprites exec -o personal -s lifer --no-stdin --timeout 45s --dir /opt/lifer \
  -e PINECONE_CONNECTION=yNW0W4-fH_TdR-G9NHS6LQ -e PINECONE_TIMEOUT=20 \
  -- python3 -m lifer.connector
```

Run twice: the index the agent creates for itself is not ready for its first
few seconds and answers 412. The code now waits for it.

### 8. The daily automation

```sh
fly sprites automations create -o personal lifer daily \
  --cron '17 3 * * *' --timezone UTC --exec --after sleep_if_woken --timeout 30m \
  -- /bin/sh -lc 'LIFER_GENOMES_PER_DAY=12 LIFER_CONTROL_DB=/data/control.sqlite \
     PINECONE_CONNECTION=yNW0W4-fH_TdR-G9NHS6LQ /opt/lifer/run_on_sprite.sh \
     >>/data/daily.log 2>&1'
```

Creating one under a name that already exists replaces it. It was first
created `--paused`, run by hand, then resumed:

```sh
fly sprites automations run    -o personal lifer daily
fly sprites automations get    -o personal lifer daily   # run returns on accept, not finish
fly sprites automations resume -o personal lifer daily
```

### 9. Does it come back after a crash?

The live server was not killed. Instead a throwaway service with the same
restart setting was made to exit every three seconds:

```sh
fly sprites services register -o personal -s lifer crashtest --restart always \
  -- sh -c 'date -u +%T >>/tmp/crashtest.log; sleep 3; exit 1'
fly sprites services unregister -o personal -s lifer crashtest --yes
```

Fly restarted it after about 2, 3, 5 and 9 seconds, backing off each time.
The `http` service carries the same `--restart always`, so the page should
recover the same way. **That is inferred, not demonstrated on the page
itself**, and it is the one claim here that has not been checked directly.

`unregister` needs `--yes` when it is not run by hand; without it the
service quietly stays and nothing says so.

### 10. Clearing a backlog by hand

```sh
fly sprites exec -o personal -s lifer --no-stdin --timeout 35m --dir /opt/lifer \
  -e LIFER_DB=/data/lifer.sqlite -e LIFER_CONTROL_DB=/data/control.sqlite \
  -e PINECONE_CONNECTION=yNW0W4-fH_TdR-G9NHS6LQ -e PYTHONPATH=/opt/lifer \
  -- python3 -m lifer.daily --genomes 60
```

---

Most of what is in this file was learned by something going wrong. The list
of faults the first live day turned up is in the commit history, and the
two worth reading are the one where a failed lookup quietly lowered a
published number, and the one where a gateway error lost a day's evidence
without saying so.
