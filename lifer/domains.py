"""The same question asked of protein domains instead of words.

Word counting is how the agent starts, because every gene has a name. But
names are not a controlled vocabulary. In the genomes read so far the same
protein fold arrives under at least three names: "glyoxalase", "bleomycin
resistance protein" and "VOC domain-containing protein" are all the vicinal
oxygen chelate superfamily. Counting words splits one piece of evidence
into three weak ones, and counting them by hand would mean deciding the
answer in advance.

So where a neighbour is a UniProt entry, the agent asks UniProt which Pfam
domains it carries and counts those. A Pfam accession is the same string
whoever annotated the genome, so the split disappears and nobody has to
curate a synonym list. The test is otherwise identical: against a
background drawn from the same genome, and re-run with each genus collapsed
to one genome.

Only neighbourhoods read through the coordinate route carry UniProt
accessions, so this pass sees a subset of the genomes. That subset is
reported with the result rather than hidden.
"""
import urllib.parse
from collections import Counter, defaultdict

from .independence import clade_of
from .neighbourhood import binomial_tail
from .sources import _get, UNIPROT

BATCH = 90
BACKGROUND_PER_GENOME = 60


def pfam_of(accessions, workers=4, conn=None):
    """Pfam domains for each UniProt entry, and which lookups failed.

    Returns (found, failed). The distinction matters more than it looks: a
    protein that carries no Pfam domain and a protein the agent could not
    look up are the same empty dict, and treating the second as the first
    makes a published count fall when the network has a bad minute. Failed
    accessions are named so the caller can leave their genomes out of the
    denominator instead of quietly counting them as absences.
    """
    from concurrent.futures import ThreadPoolExecutor
    accessions = sorted(set(a for a in accessions if a))

    out = store_cache = {}
    if conn is not None:
        from . import store
        out = dict(store.cached_pfam(conn, accessions))
        store_cache = out
    missing = [a for a in accessions if a not in out]
    chunks = [missing[i:i + BATCH] for i in range(0, len(missing), BATCH)]

    def fetch(chunk):
        query = urllib.parse.quote(" OR ".join(f"accession:{a}" for a in chunk))
        url = (f"{UNIPROT}/uniprotkb/search?query={query}"
               f"&size=500&fields=accession,xref_pfam")
        try:
            return chunk, _get(url).get("results", [])
        except Exception:                             # noqa: BLE001 - say so, don't pretend
            return chunk, None

    def harvest(chunk, results, fresh):
        returned = set()
        for rec in results:
            doms = {}
            for xref in rec.get("uniProtKBCrossReferences", []):
                if xref.get("database") != "Pfam":
                    continue
                name = next((p["value"] for p in xref.get("properties", [])
                             if p["key"] == "EntryName"), xref["id"])
                doms[xref["id"]] = name
            fresh[rec["primaryAccession"]] = doms
            returned.add(rec["primaryAccession"])
        # UniProt answered, so an accession it did not mention genuinely has
        # no Pfam domain, or no entry. That is a real absence.
        for acc in chunk:
            if acc not in returned:
                fresh[acc] = {}

    fresh, failed, retry = {}, set(), []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for chunk, results in pool.map(fetch, chunks):
            if results is None:
                retry.append(chunk)
                continue
            harvest(chunk, results, fresh)

    # A batch usually fails because it was too big or came too fast, not
    # because the proteins are unknown. Halve it and ask again, one at a
    # time, before writing a genome off for the day.
    for chunk in retry:
        halves = [chunk[:len(chunk) // 2], chunk[len(chunk) // 2:]]
        for half in halves:
            if not half:
                continue
            _, results = fetch(half)
            if results is None:
                failed |= set(half)
            else:
                harvest(half, results, fresh)

    if conn is not None and fresh:
        from . import store
        store.save_pfam(conn, fresh)
    out = dict(store_cache)
    out.update(fresh)
    return out, failed


def usable(records):
    """The genomes whose neighbours can be looked up by accession."""
    return [r for r in records if r.get("source") == "uniprot-coordinates"]


def enrichment(records, min_genomes=3, top=25, rank="genus", conn=None):
    """Pfam domains commoner beside this domain than elsewhere in the same genomes.

    A genome counts towards the total only if its neighbours were actually
    looked up. Otherwise a lookup that failed would read as a genome where
    the domain is absent, and the published numbers would wobble with the
    weather rather than with the evidence.
    """
    import random
    records = usable(records)
    if not records:
        return {"genomes": 0, "rows": [], "note": "no genome has accession-level neighbours yet"}

    wanted, plan = set(), []
    for record in records:
        near = [n["protein_id"] for n in record["neighbours"] if n.get("protein_id")]
        rng = random.Random(record["genome"])
        pool = [b["protein_id"] for b in record.get("background", []) if b.get("protein_id")]
        far = rng.sample(pool, min(BACKGROUND_PER_GENOME, len(pool)))
        wanted |= set(near) | set(far)
        plan.append((record, near, far))

    lookup, failed = pfam_of(wanted, conn=conn)
    names = {}
    skipped = []
    near_hits, far_hits, near_genomes = Counter(), Counter(), Counter()
    near_clades = defaultdict(set)
    near_total = far_total = 0
    clades = set()

    counted = []
    for record, near, far in plan:
        # If any neighbour of this genome could not be looked up, the genome
        # says nothing reliable today and is left out of both halves.
        if any(acc in failed for acc in near):
            skipped.append(record["genome"])
            continue
        counted.append(record)
        clade = clade_of(record, rank) or "unknown"
        clades.add(clade)
        genome_domains = set()
        for acc in near:
            doms = lookup.get(acc)
            if doms is None:
                continue
            near_total += 1
            for pf, name in doms.items():
                names[pf] = name
                near_hits[pf] += 1
                genome_domains.add(pf)
        for pf in genome_domains:
            near_genomes[pf] += 1
            near_clades[pf].add(clade)
        for acc in far:
            doms = lookup.get(acc)
            if doms is None:
                continue
            far_total += 1
            for pf in doms:
                far_hits[pf] += 1

    rows = []
    for pf, hits in near_hits.items():
        if near_genomes[pf] < min_genomes:
            continue
        background_rate = (far_hits.get(pf, 0) + 1) / (far_total + 2) if far_total else 0.01
        observed = hits / max(1, near_total)
        rows.append({
            "pfam": pf,
            "name": names.get(pf, pf),
            "genomes_near": near_genomes[pf],
            "genomes_total": len(counted),
            "clades_near": len(near_clades[pf]),
            "clades_total": len(clades),
            "genes_near": hits,
            "genes_read": near_total,
            "background": round(background_rate, 5),
            "ratio": round(observed / background_rate, 2) if background_rate else None,
            "p_value": round(binomial_tail(hits, max(1, near_total), background_rate), 10),
        })
    rows.sort(key=lambda r: (r["p_value"], -r["clades_near"]))
    note = ""
    if skipped:
        note = (f"{len(skipped)} of {len(records)} genomes were left out today because "
                f"some of their neighbours could not be looked up. They are not counted "
                f"as absences.")
    return {"genomes": len(counted), "genomes_available": len(records),
            "genomes_skipped": len(skipped), "genes_near": near_total,
            "genes_background": far_total, "rows": rows[:top], "note": note}
