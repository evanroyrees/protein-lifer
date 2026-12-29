"""Gene neighbourhoods from UniProt genomic coordinates.

The ENA route in neighbourhood.py reads an EMBL flat file and walks the CDS
list. It works for finished genomes, but ENA will not serve an individual
contig of a whole-genome-shotgun set: it answers with the set's master
record, which carries no features at all. Most bacterial genomes in UniProt
are WGS sets, so that route silently loses about three of every five
members.

This module takes the other road. Every UniProt entry on the same contig
carries a genomic start position, so the gene order can be rebuilt from
coordinates alone, with no genome download. It covers WGS and finished
genomes alike, and the gene names are UniProt's rather than the submitter's.

What it cannot do is see genes that are not in UniProt. In practice that is
a small fraction of a bacterial proteome, but it is a real difference from
the ENA route and the reason both are kept: a neighbourhood is recorded with
the source that produced it, so the two can be compared later.
"""
import json, urllib.parse, urllib.request

from .sources import UA, _get, UNIPROT

PROTEINS = "https://www.ebi.ac.uk/proteins/api"
BATCH = 20


def _name(entry):
    protein = entry.get("protein") or {}
    rec = protein.get("recommendedName")
    if not rec:
        submitted = protein.get("submittedName") or []
        rec = submitted[0] if submitted else {}
    full = rec.get("fullName")
    if isinstance(full, dict):
        return full.get("value", "")
    return full or ""


def contig_accessions(contig, limit=1200):
    """Every UniProt accession encoded on one contig, in no order."""
    out, cursor = [], None
    while len(out) < limit:
        url = (f"{UNIPROT}/uniprotkb/search?query="
               f"{urllib.parse.quote(f'xref:embl-{contig}')}&size=500&fields=accession")
        if cursor:
            url += f"&cursor={cursor}"
        data, headers = _get(url, with_headers=True)
        out += [r["primaryAccession"] for r in data.get("results", [])]
        import re
        match = re.search(r'[?&]cursor=([^&>]+)[^>]*>;\s*rel="next"',
                          headers.get("Link") or headers.get("link") or "")
        cursor = match.group(1) if match else None
        if not cursor:
            break
    return out[:limit]


def _chunk(chunk):
    return _get(f"{PROTEINS}/coordinates?accession={','.join(chunk)}&format=json")


def gene_coordinates(accessions, workers=8):
    """Start position, contig and name for each accession.

    A bacterial contig holds a thousand genes and the API takes twenty
    accessions at a time, so the batches are fetched side by side. Without
    that a single genome costs the best part of a minute.
    """
    from concurrent.futures import ThreadPoolExecutor
    chunks = [accessions[i:i + BATCH] for i in range(0, len(accessions), BATCH)]
    rows = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for data in pool.map(_chunk, chunks):
            for entry in data if isinstance(data, list) else []:
                for coord in entry.get("gnCoordinate", []):
                    loc = coord.get("genomicLocation") or {}
                    if loc.get("start") is None:
                        continue
                    rows.append({
                        "accession": entry.get("accession"),
                        "contig": (loc.get("nucleotideId") or "").split(".")[0],
                        "start": loc["start"],
                        "strand": -1 if loc.get("reverseStrand") else 1,
                        "product": _name(entry),
                    })
                    break
    return rows


def neighbours_of(contig, uniprot_acc, window=5, background_size=200):
    """The same record shape as neighbourhood.neighbours_of, built from coordinates."""
    from .neighbourhood import VAGUE

    accessions = contig_accessions(contig)
    if uniprot_acc not in accessions:
        accessions.append(uniprot_acc)
    genes = [g for g in gene_coordinates(accessions) if g["contig"] == contig.split(".")[0]]
    if len(genes) < 2 * window + 2:
        return None
    genes.sort(key=lambda g: g["start"])
    index = next((i for i, g in enumerate(genes) if g["accession"] == uniprot_acc), None)
    if index is None:
        return None

    def shaped(gene, distance=None, side=None):
        product = (gene["product"] or "").strip()
        item = {"product": product,
                "informative": bool(product) and not VAGUE.match(product),
                "protein_id": gene["accession"],
                "strand": gene.get("strand")}
        if distance is not None:
            item["distance"] = distance
        if side is not None:
            item["side"] = side
        return item

    found = []
    for offset in range(1, window + 1):
        for j in (index - offset, index + offset):
            if 0 <= j < len(genes):
                found.append(shaped(genes[j], offset, -1 if j < index else 1))

    import random
    rng = random.Random(f"{contig}:{uniprot_acc}")
    pool = [g for i, g in enumerate(genes) if abs(i - index) > window]
    background = [shaped(g) for g in rng.sample(pool, min(background_size, len(pool)))]

    return {"genome": contig, "anchor": uniprot_acc, "total_cds": len(genes),
            "anchor_strand": genes[index].get("strand"),
            "neighbours": found, "background": background, "source": "uniprot-coordinates"}
