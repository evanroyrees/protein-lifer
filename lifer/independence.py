"""Is the signal real, or is it one clade seen many times?

Enrichment counted over genomes treats every genome as a separate piece of
evidence. Genomes are not independent. If forty of the genomes read are
Pseudomonas, and Pseudomonas happens to carry this domain next to a
particular enzyme, the count will look overwhelming while the evidence is a
single evolutionary event seen forty times.

So every term is also counted after collapsing each genus to one genome.
A term that survives that collapse is present in lineages that separated
long ago, which is the only version of the claim worth publishing. A term
that does not survive is reported as what it is: a clade habit.
"""
from collections import defaultdict

from .neighbourhood import binomial_tail, terms


def clade_of(record, rank="genus"):
    """The clade a genome belongs to, from UniProt lineage or the organism name."""
    lineage = record.get("lineage") or []
    if rank == "genus":
        organism = (record.get("organism") or "").strip()
        if organism:
            return organism.split()[0]
        return lineage[-1] if lineage else record.get("genome", "?")
    # Anything above genus has to come from the stored lineage.
    if not lineage:
        return None
    wanted = {"phylum": 1, "class": 2, "order": 3, "family": 4}.get(rank, 4)
    return lineage[wanted] if len(lineage) > wanted else lineage[-1]


def by_clade(records, rank="genus"):
    """Group the genomes read by clade."""
    groups = defaultdict(list)
    for record in records:
        groups[clade_of(record, rank) or "unknown"].append(record)
    return groups


def collapse(records, rank="genus", seed=0):
    """One genome per clade, chosen deterministically."""
    chosen = []
    for clade, members in sorted(by_clade(records, rank).items()):
        members = sorted(members, key=lambda r: r["genome"])
        chosen.append(members[seed % len(members)])
    return chosen


def check(records, table, rank="genus"):
    """For each enriched term, how many separate clades carry it.

    Returns the enrichment table with three columns added, and a verdict
    saying whether the term still stands once each clade counts once.
    """
    groups = by_clade(records, rank)
    clades_total = len(groups)

    near_clades = defaultdict(set)
    for record in records:
        clade = clade_of(record, rank) or "unknown"
        for item in record["neighbours"]:
            if not item["informative"]:
                continue
            for word in terms(item["product"]):
                near_clades[word].add(clade)

    collapsed = collapse(records, rank)
    rebuilt = {row["term"]: row for row in _enrich(collapsed)}

    out = []
    for row in table:
        term = row["term"]
        after = rebuilt.get(term)
        row = dict(row)
        row["clades_near"] = len(near_clades.get(term, ()))
        row["clades_total"] = clades_total
        row["p_value_one_per_clade"] = after["p_value"] if after else None
        if row["clades_near"] <= 1:
            row["verdict"] = "one clade only: a habit of that lineage, not evidence about the domain"
        elif after is None:
            row["verdict"] = "does not survive collapsing each clade to one genome"
        elif after["p_value"] < 0.01:
            row["verdict"] = f"holds across {row['clades_near']} clades with each counted once"
        else:
            row["verdict"] = (f"present in {row['clades_near']} clades but not significant "
                              f"once each counts once")
        out.append(row)
    return out


def _enrich(records):
    """The same statistic as neighbourhood.enrichment, with no genome-count floor.

    The floor is dropped here because the collapsed set is small by design;
    the clade count is what guards against a single-lineage result.
    """
    from collections import Counter
    near_hits, far_hits, near_genomes = Counter(), Counter(), Counter()
    near_total = far_total = 0
    for record in records:
        genome_terms = set()
        for item in record["neighbours"]:
            if not item["informative"]:
                continue
            near_total += 1
            words = terms(item["product"])
            for word in words:
                near_hits[word] += 1
            genome_terms |= words
        for word in genome_terms:
            near_genomes[word] += 1
        for item in record.get("background", []):
            if not item["informative"]:
                continue
            far_total += 1
            for word in terms(item["product"]):
                far_hits[word] += 1
    rows = []
    for word, hits in near_hits.items():
        background_rate = (far_hits.get(word, 0) + 1) / (far_total + 2) if far_total else 0.01
        rows.append({
            "term": word,
            "genomes_near": near_genomes[word],
            "genomes_total": len(records),
            "p_value": round(binomial_tail(hits, max(1, near_total), background_rate), 8),
        })
    return rows
