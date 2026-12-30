"""One day's work. The agent wakes, does what it can, writes it down, sleeps."""
import argparse, json, os, time
from concurrent.futures import ThreadPoolExecutor

from . import connector, coordinates, domains, independence, neighbourhood, sources, store

PFAM = os.environ.get("LIFER_PFAM", "PF20240")
NAMES = [n.strip() for n in os.environ.get("LIFER_NAMES", "DUF6597,PF20240,IPR046532").split(",")]
GENOMES_PER_DAY = int(os.environ.get("LIFER_GENOMES_PER_DAY", "12"))


def run(conn=None, genomes=GENOMES_PER_DAY):
    conn = conn or store.connect()
    did = []

    facts = sources.family(PFAM)
    before = store.previous_snapshot(conn)
    store.save_snapshot(conn, facts)
    if before:
        moved = {k: (before[k], facts[k]) for k in ("proteins", "taxa", "experimental_structures")
                 if before.get(k) != facts.get(k)}
        if moved:
            did.append(f"the record changed overnight: {moved}")
        if before.get("experimental_structures", 0) == 0 and facts["experimental_structures"] > 0:
            did.append("SOMEONE SOLVED A STRUCTURE. The question may be answered elsewhere.")

    # Keep the queue stocked, following UniProt's cursor so the agent walks
    # the whole family over its life rather than re-reading the first page.
    tries = 0
    while store.counts(conn)["queued"] < genomes * 3 and tries < 10:
        tries += 1
        cursor = store.bookmark(conn, "members_cursor")
        found, nxt = sources.members(PFAM, size=200, cursor=cursor, return_cursor=True)
        added = store.enqueue_members(conn, found)
        store.bookmark(conn, "members_cursor", nxt or "")
        did.append(f"queued {added} more member proteins")
        if not nxt:
            store.bookmark(conn, "members_cursor", "")
            break

    # Reading is the only step that can run long, because it waits on other
    # people's servers. It gets a budget; whatever is unread stays queued
    # for tomorrow, which is the whole point of an agent that comes back.
    budget = float(os.environ.get("LIFER_READ_BUDGET", "900"))
    started = time.monotonic()
    back = store.requeue_absent(conn)
    if back:
        did.append(f"put {back} genome(s) back in the queue to be judged again. They "
                   f"were retired as 'absent' while the code could not tell a genome "
                   f"with no record from a download that failed. Which each one was "
                   f"is not recoverable, so they are all being asked again")

    queue = store.next_queued(conn, genomes)
    results = []
    pool = ThreadPoolExecutor(max_workers=4)
    try:
        futures = {pool.submit(read_one, row): row for row in queue}
        for future in futures:
            left = budget - (time.monotonic() - started)
            if left <= 0:
                break
            try:
                results.append((futures[future], future.result(timeout=left)))
            except Exception:                         # noqa: BLE001 - timed out or failed
                continue
    finally:
        # Leaving the `with` form would wait for every download already
        # submitted, which made the budget no limit at all.
        pool.shutdown(wait=False, cancel_futures=True)
    if len(results) < len(queue):
        did.append(f"ran out of reading time with {len(queue) - len(results)} genome(s) "
                   f"left; they stay queued for tomorrow")
    counts = record_results(conn, results)
    did.extend(reading_lines(counts))

    # Once a week, check the method still recovers a known answer. The agent
    # has no business publishing a claim from a method it has not tested.
    if store.counts(conn)["days"] % 7 == 0 and not os.environ.get("LIFER_NO_CONTROL"):
        try:
            from . import control
            store.save_control(conn, control.run(genomes=24,
                                                 db=os.environ.get("LIFER_CONTROL_DB",
                                                                   "/data/control.sqlite")))
            did.append("re-checked the method against a family whose ligand is known")
        except Exception as exc:                      # noqa: BLE001
            did.append(f"could not re-check the method today: {exc}")

    # Europe PMC goes down from time to time. Nobody writing a paper about
    # this domain overnight is a normal result; the literature check failing
    # is not a reason to throw away a day's genome reading.
    try:
        fresh = store.save_papers(conn, sources.literature(NAMES))
        if fresh:
            did.append(f"{len(fresh)} paper(s) mentioned it for the first time")
    except Exception as exc:                          # noqa: BLE001
        did.append(f"could not reach the literature today ({type(exc).__name__}); "
                   f"the rest of the day's work stands")

    records = store.all_neighbourhoods(conn)
    table = neighbourhood.enrichment(records) if records else []
    # A term counted in forty Pseudomonas genomes is one event seen forty
    # times. Every term is re-tested with each genus collapsed to one genome.
    table = independence.check(records, table) if records else []
    if table:
        store.save_evidence(
            conn, "enrichment",
            ["term", "genomes_near", "genomes_total", "clades_near", "clades_total",
             "background", "ratio", "p_value", "p_value_one_per_clade", "verdict"],
            [[r.get(k) for k in ("term", "genomes_near", "genomes_total", "clades_near",
                                 "clades_total", "background", "ratio", "p_value",
                                 "p_value_one_per_clade", "verdict")] for r in table],
            note="One genome per genus for the clade-corrected p value.")

    if connector.available():
        wanted = [
            {"id": f"ev:{store.today()}:{r['term']}",
             "text": f"Genes named '{r['term']}' sit beside {PFAM} in "
                     f"{r['genomes_near']} of {r['genomes_total']} genomes read.",
             "metadata": {"kind": "enrichment", "term": r["term"], "day": store.today()}}
            for r in table[:20]]
        stored = connector.remember(wanted)
        if stored:
            did.append(f"stored {stored} piece(s) of evidence in its long memory")
        elif wanted:
            # Say so. A day that quietly fails to reach the long memory is a
            # gap nobody would ever notice from the page.
            did.append(f"could not reach its long memory today, so {len(wanted)} piece(s) "
                       f"of evidence are in SQLite but not in Pinecone")

    # The same question asked of Pfam domains, which do not change name
    # between annotators the way gene products do.
    try:
        by_domain = domains.enrichment(records, conn=conn)
    except Exception as exc:                          # noqa: BLE001
        by_domain = {"genomes": 0, "rows": [], "note": f"domain pass failed: {exc}"}
    if by_domain.get("note"):
        did.append(by_domain["note"])
    if by_domain["rows"]:
        store.save_evidence(
            conn, "domains",
            ["pfam", "name", "genomes_near", "genomes_total", "clades_near",
             "clades_total", "background", "ratio", "p_value"],
            [[r[k] for k in ("pfam", "name", "genomes_near", "genomes_total",
                             "clades_near", "clades_total", "background", "ratio",
                             "p_value")] for r in by_domain["rows"]],
            note=f"Pfam domains of the neighbours, over the {by_domain['genomes']} "
                 f"genomes whose neighbours carry UniProt accessions.")

    hypothesis, confidence, falsifier = judge(table, len(records), facts, by_domain)
    entry = compose(did, table, len(records))
    store.write_journal(conn, entry, hypothesis, confidence, falsifier, did)
    return {"did": did, "hypothesis": hypothesis, "confidence": confidence,
            "falsifier": falsifier, "table": table, "genomes": len(records)}



def record_results(conn, results):
    """Store a day's reads and count what became of each genome.

    Separated from run() so the counting can be tested without a network:
    a day that miscounts its failures is a day the page misreports them.
    """
    counts = {"read": 0, "failed": 0, "absent": 0, "retired": 0}
    for row, (record, reason) in results:
        if record is None:
            if reason == "failed":
                if store.note_attempt(conn, row["accession"]) >= 3:
                    counts["retired"] += 1
                else:
                    counts["failed"] += 1
            else:
                store.mark(conn, row["accession"], "absent")
                counts["absent"] += 1
            continue
        record["organism"] = row["organism"]
        record["lineage"] = json.loads(row["lineage"] or "[]")
        store.save_neighbourhood(conn, row["accession"], record)
        store.mark(conn, row["accession"], "read")
        counts["read"] += 1
    return counts


def reading_lines(counts):
    """The journal lines for a day's reading.

    A day that drops a genome in silence lets the published denominator
    move with no explanation, so every outcome gets a line.
    """
    lines = [f"read the gene neighbourhood in {counts['read']} more genomes"]
    if counts["failed"]:
        lines.append(f"could not download {counts['failed']} genome(s) it asked "
                     f"for; they stay queued and will be tried again, and are "
                     f"counted nowhere until they are read")
    if counts["retired"]:
        lines.append(f"gave up on {counts['retired']} genome(s) after three failed "
                     f"downloads; they will not be tried again")
    if counts["absent"]:
        lines.append(f"{counts['absent']} genome(s) had no usable record and were "
                     f"set aside")
    return lines


def read_one(row):
    """One genome, by whichever route can see it.

    Returns (record, reason). The reason matters: "absent" means this
    genome really has nothing to say, and is final; "failed" means the
    network would not answer, which is not a fact about biology and must
    not retire the genome for good.

    ENA serves a finished genome as an EMBL flat file with every CDS in
    order. It will not serve a single contig of a whole-genome-shotgun set,
    and most bacterial genomes are WGS, so the coordinate route picks up
    what ENA drops.
    """
    broke = False
    try:
        record = neighbourhood.neighbours_of(row["embl"], row["protein_id"])
        if record is not None:
            record["source"] = "ena-embl"
            return record, "ok"
    except Exception:                                 # noqa: BLE001 - network, or no such record
        broke = True
    try:
        record = coordinates.neighbours_of(row["embl"], row["accession"])
    except Exception:                                 # noqa: BLE001
        return None, "failed"
    if record is not None:
        return record, "ok"
    return None, ("failed" if broke else "absent")


def _p(value):
    """A p value written the same way here as in the tables on the page."""
    if value is None:
        return "unknown"
    if value == 0:
        return "< 1e-300"
    return f"= {value:.1e}"


def judge(table, genomes, facts, by_domain=None):
    """The claim is computed, never narrated into being.

    Domains are asked first. A Pfam accession means the same thing whoever
    annotated the genome, so it is the stronger evidence; gene-name words
    are the fallback for the genomes where no accession is available.
    """
    if genomes < 5:
        return ("Too early to say. The neighbourhoods of at least a few dozen genomes "
                "are needed before any pattern means anything.", 0.0,
                "Nothing yet; the agent has not read enough genomes.")

    best = None
    for row in (by_domain or {}).get("rows", []):
        if row["p_value"] < 0.001 and row["clades_near"] >= 5:
            best = row
            break

    word_lead = [r for r in table
                 if r["p_value"] < 0.01
                 and r.get("clades_near", 0) >= 3
                 and (r.get("p_value_one_per_clade") or 1) < 0.01]

    if best:
        confidence = min(0.8, 0.25
                         + min(0.3, best["genomes_near"] / max(1, best["genomes_total"]))
                         + min(0.25, best["clades_near"] / 30))

        return (
            f"The genes beside this domain carry {best['name']} ({best['pfam']}) far more "
            f"often than chance allows: in {best['genomes_near']} of {best['genomes_total']} "
            f"genomes, across {best['clades_near']} genera, at {best['ratio']} times the rate "
            f"in a background sample drawn from those same genomes "
            f"(p {_p(best['p_value'])}). If an AraC-type regulator sits beside what "
            f"it controls, the switch is waiting for a small molecule that this chemistry "
            f"handles.",
            round(confidence, 2),
            f"The claim fails if {best['pfam']} stops gaining genera as more genomes are "
            f"read, which would mean one lineage inherited the arrangement rather than many "
            f"keeping it. It fails if the same test, run on a sensor family whose ligand is "
            f"already known, does not recover that ligand. It fails outright if an "
            f"experimental structure shows a bound ligand of another kind.")

    if not word_lead:
        return ("No function is consistently encoded beside this domain. If that holds as the "
                "sample grows, the domain is not a local regulator and the neighbourhood "
                "approach will not answer the question.", 0.1,
                "A gene word, or a Pfam domain, holding up across several genera once each "
                "is counted a single time would overturn this.")

    lead = word_lead[:5]
    top = lead[0]
    confidence = min(0.5, 0.1 + 0.05 * len(lead)
                     + min(0.2, top["genomes_near"] / max(1, genomes))
                     + min(0.15, top.get("clades_near", 0) / 20))
    return (
        f"The genes beside this domain are enriched for: {', '.join(r['term'] for r in lead)}. "
        f"The strongest is '{top['term']}', beside it in {top['genomes_near']} of {genomes} "
        f"genomes, over {top.get('clades_near', 0)} genera, against a background rate of "
        f"{top['background']} per gene in those same genomes. It still clears p < 0.01 with "
        f"each genus collapsed to one genome, so it is not one lineage counted many times. "
        f"This is counted from gene names, which are not a controlled vocabulary, so it is "
        f"weaker evidence than a domain count would be.",
        round(confidence, 2),
        f"Reading more genomes and seeing '{top['term']}' fall below its background rate "
        f"would overturn this, as would its genus count failing to grow. So would an "
        f"experimental structure with a bound ligand of another kind.")


def compose(did, table, genomes):
    lines = [f"Read {genomes} genomes in all."]
    lines += [f"Today: {d}" for d in did]
    if table:
        lines.append("Leading neighbours: " + ", ".join(
            f"{r['term']} ({r['genomes_near']}/{r['genomes_total']}, p={r['p_value']})"
            for r in table[:6]))
    return "\n".join(lines)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--genomes", type=int, default=GENOMES_PER_DAY)
    parser.add_argument("--db")
    args = parser.parse_args()
    conn = store.connect(args.db) if args.db else store.connect()
    print(json.dumps(run(conn, args.genomes), indent=2)[:3000])
