# The Lifer

An agent that adopts one protein nobody understands and works on it every
day for as long as it is alive.

It has adopted **DUF6597**, Pfam **PF20240**. The domain appears in 13,470
proteins across 8,173 species of bacteria. It has no solved structure, no
recorded interactions, and Europe PMC returns no paper that names it. In
12,560 of those proteins it is fused to an AraC-type DNA-binding domain, so
it is almost certainly the sensing half of a genetic switch.

Its one question: **what is the switch waiting for?**

It runs on a single [Fly.io Sprite](https://fly.io/docs/sprites/), wakes once
a day, reads a few more genomes, and publishes a case file: its current best
answer, how sure it is, and what would prove it wrong.

## The answer it has now

> The genes sitting beside DUF6597 carry the Glyoxalase / VOC domain
> (PF00903) in 68 of 181 genomes, across 45 genera, at about ten times the
> rate of a background sample drawn from those same genomes.

Read as a hypothesis: if an AraC-type regulator sits beside what it
controls, this switch is waiting for a small reactive or aromatic
metabolite, the kind of molecule VOC-fold enzymes handle.

That is a hypothesis. It is not a finding, and the page says so.

## Why you should believe any of it

Three things keep this from being a word cloud with a p value stapled on.

**It is tested where the answer is known.** The entire argument rests on one
assumption: that a regulator of this kind sits beside the genes it controls.
Rather than assert that, the agent points the same code, unchanged, at
PF02311, the effector-binding domain of AraC and its relatives, whose ligand
has been known for decades. The expected answer is written into
`lifer/control.py` *before* the run. Over 36 genomes it came back with
rhamnulokinase at 440× background, L-rhamnose at 297×, and
rhamnulose-1-phosphate aldolase at 287×: the rhamnose operon, which is
exactly what those regulators control. The method names a known ligand from
gene neighbours alone.

    python3 -m lifer.control --genomes 24

If that control ever fails, the DUF6597 claim is worthless, and the case
file says that in as many words.

**One lineage cannot carry a result.** Genomes are not independent
observations. Forty Pseudomonas genomes carrying the same arrangement are
one evolutionary event seen forty times, not forty pieces of evidence. So
every term is re-tested with each genus collapsed to a single genome
(`lifer/independence.py`), and the page prints both p values side by side.
Several terms that look strong fail this test and are shown failing it.

**It counts domains, not words.** Gene names are not a controlled
vocabulary. The same protein fold reached this agent as "glyoxalase", as
"bleomycin resistance protein" and as "VOC domain-containing protein",
which split one strong piece of evidence into three weak ones. Counting
Pfam accessions instead (`lifer/domains.py`) needs no hand-written synonym
list and no judgement call, and it is what revealed the real size of the
signal.

The background for every comparison is drawn from the same genome as the
neighbourhood it is compared against, so the question is always "is this
commoner here than elsewhere in *this* organism", never "is this common in
biology".

## How it reads a genome

Two routes, because one is not enough. ENA serves a finished genome as an
EMBL flat file with every CDS in order, which is ideal. It will not serve
an individual contig of a whole-genome-shotgun set: it answers with the
set's master record, which carries no features at all. Most bacterial
genomes are WGS, so that silently lost about three of every five members
until `lifer/coordinates.py` was added, which rebuilds gene order from the
genomic coordinates UniProt holds for each protein. Every neighbourhood
records which route produced it.

## What it will not do

State a guess as a finding. Every number on the case file was counted; every
sentence around those numbers was computed from them. The confidence is the
agent's own arithmetic and is labelled as such. The falsifier is published
next to the claim, every day.

It also watches for the day somebody else answers the question. If an
experimental structure appears in InterPro's counters overnight, that goes
to the top of the journal.

## Running it

No dependencies. Python 3.11 or later, standard library only.

    PYTHONPATH=. LIFER_DB=lifer.sqlite python3 -m lifer.daily --genomes 12
    PYTHONPATH=. LIFER_DB=lifer.sqlite python3 -m web.app      # case file on :8080
    PYTHONPATH=. python3 -m lifer.control --genomes 24         # the method, checked

`lifer.daily` keeps a queue and a UniProt paging cursor, so it can be run
again and again and will keep walking the family rather than re-reading its
first page.

## On the Sprite

The agent lives on one Sprite and keeps its memory in SQLite on the Sprite's
durable root disk. A daily automation runs `run_on_sprite.sh`. The case file
is registered as an HTTP service on port 8080, so the Sprite wakes when
somebody opens the page and sleeps again when they leave.

The **Pinecone connector** gives it a memory that outlasts any one day:
every piece of evidence it computes is embedded and stored, so it can ask
whether it has seen a pattern before in any year of its life. The key never
touches the Sprite. The connector gateway holds it and adds it to the
request, and the agent only ever speaks to `sprite.internal`. The agent
creates its own index the first time it needs one, so a fresh Sprite needs
no setting up. The whole connector degrades to a no-op when
`PINECONE_CONNECTION` is unset, so the same code runs on a laptop.

Everything goes through one provider slug, with the index name in the path.
Pinecone's own split between a control plane and per-index hosts is hidden
by the gateway, and sending data calls to a second slug earns a 403
`connection provider mismatch` before Pinecone ever sees them.

    python3 -m lifer.connector     # prints what the gateway will let it reach

Deployment commands are in [DEPLOY.md](DEPLOY.md), with anything that could
not be verified marked as such and listed in [NOTES.md](NOTES.md).
[DEPLOYED.md](DEPLOYED.md) is the log of what was actually run to put this
on a Sprite, mistakes included; where the guide and the log disagree,
believe the log.

## Data

InterPro, UniProt, the EBI Proteins API, AlphaFold, ENA and Europe PMC. All
public, none of it behind a key.

## Layout

    lifer/sources.py        the public data sources
    lifer/neighbourhood.py  reading genomes from ENA, counting, enrichment
    lifer/coordinates.py    the same, from UniProt coordinates, for WGS contigs
    lifer/domains.py        the neighbours' Pfam domains, which words miss
    lifer/independence.py   one genome per genus, so a clade cannot carry a result
    lifer/control.py        the method, run where the answer is already known
    lifer/store.py          everything it remembers
    lifer/connector.py      Pinecone through the Sprites connector gateway
    lifer/daily.py          one day's work
    web/app.py              the case file page

## Licence

MIT.
