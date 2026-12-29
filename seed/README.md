# Seed databases

Snapshots of the agent's memory, so a fresh copy has something to show
instead of an empty page saying "too early to say".

- `lifer-seed.sqlite` — DUF6597, 355 genomes read, 600 member proteins known,
  218 still queued.
- `control-seed.sqlite` — the PF02311 control, 131 genomes read.

They are working data, not code. The agent does not need them: given time it
rebuilds the same picture from the same public sources, and it will carry on
from wherever these leave off. They are here so that the case file is worth
looking at from the first minute, and so that anyone can check the numbers on
the page against the rows they came from.

To use one locally:

    cp seed/lifer-seed.sqlite lifer.sqlite
    PYTHONPATH=. LIFER_DB=lifer.sqlite python3 -m web.app

On a Sprite, push them onto the durable disk before the first automation
runs; see the seeding step in DEPLOY.md.

Both are plain SQLite. `journal`, `evidence` and `neighbourhood` are the
tables worth reading.
