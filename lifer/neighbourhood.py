"""Read the genes that sit on either side of a member protein.

AraC-type regulators usually sit beside the genes they control, so the
neighbours are evidence about what the sensor responds to.
"""
import os, re, tempfile
from . import sources

WINDOW = 5          # genes each side
VAGUE = re.compile(
    r"^(hypothetical protein|uncharacteri[sz]ed protein|conserved (hypothetical )?protein"
    r"|protein of unknown function.*|domain of unknown function.*|DUF\d+.*|putative protein)$",
    re.I,
)


def parse_embl(path):
    """Every CDS in an EMBL flat file, in genome order."""
    cds, cur, key = [], None, None
    with open(path, encoding="utf-8", errors="replace") as handle:
        for line in handle:
            if line.startswith("FT   CDS"):
                if cur:
                    cds.append(cur)
                cur = {"location": line[21:].strip(), "product": None,
                       "protein_id": None, "gene": None}
                key = None
            elif cur is not None and line.startswith("FT  "):
                body = line[21:].rstrip("\n")
                if body.startswith("/"):
                    key = body.split("=")[0][1:]
                    value = body.split("=", 1)[1].strip('"') if "=" in body else ""
                    if key in ("product", "gene"):
                        cur[key] = value
                    elif key == "protein_id":
                        cur["protein_id"] = value
                elif key == "product" and cur["product"] is not None:
                    cur["product"] += " " + body.strip('"')
            elif cur is not None and not line.startswith("FT"):
                cds.append(cur)
                cur = None
    if cur:
        cds.append(cur)
    return cds


def neighbours_of(embl_acc, protein_id, window=WINDOW, keep_file=None):
    """The products of the genes around one protein, nearest first."""
    path = keep_file or os.path.join(tempfile.gettempdir(), f"{embl_acc}.embl")
    if not os.path.exists(path):
        sources.genome_annotation(embl_acc, path)
    cds = parse_embl(path)
    index = next((i for i, c in enumerate(cds) if c["protein_id"] == protein_id), None)
    if index is None:
        return None
    found = []
    for offset in range(1, window + 1):
        for j in (index - offset, index + offset):
            if 0 <= j < len(cds):
                product = (cds[j]["product"] or "").strip()
                found.append({
                    "distance": offset,
                    "side": -1 if j < index else 1,
                    "product": product,
                    "informative": bool(product) and not VAGUE.match(product),
                    "protein_id": cds[j]["protein_id"],
                })
    # A background sample from the same genome, so enrichment can be measured
    # against this organism rather than against biology in general.
    import random
    rng = random.Random(f"{embl_acc}:{protein_id}")
    pool = [c for i, c in enumerate(cds) if abs(i - index) > window]
    background = []
    for c in rng.sample(pool, min(200, len(pool))):
        product = (c["product"] or "").strip()
        background.append({"product": product,
                           "informative": bool(product) and not VAGUE.match(product)})
    if not keep_file:
        try:
            os.remove(path)
        except OSError:
            pass
    return {"genome": embl_acc, "anchor": protein_id, "total_cds": len(cds),
            "neighbours": found, "background": background}


STOP = set("""protein family domain containing putative probable conserved
chain subunit type like related system component uncharacterized hypothetical
and of the a an with domain-containing containing-protein repeat-containing
superfamily-containing motif-containing fold-containing terminal""".split())


def signature(all_neighbours, top=25):
    """What the neighbourhoods have in common, as counted words."""
    from collections import Counter
    words, genomes = Counter(), {}
    for record in all_neighbours:
        seen = set()
        for item in record["neighbours"]:
            if not item["informative"]:
                continue
            for word in re.split(r"[^A-Za-z0-9-]+", item["product"].lower()):
                if len(word) < 4 or word in STOP or word.isdigit():
                    continue
                seen.add(word)
        for word in seen:
            words[word] += 1
            genomes.setdefault(word, set()).add(record["genome"])
    return [{"term": w, "genomes": len(genomes[w]), "share": len(genomes[w]) / max(1, len(all_neighbours))}
            for w, _ in words.most_common(top)]


def terms(product):
    """The words of a gene product worth counting."""
    out = set()
    for word in re.split(r"[^A-Za-z0-9-]+", (product or "").lower()):
        if len(word) >= 4 and word not in STOP and not word.isdigit():
            out.add(word)
    return out


def enrichment(records, min_genomes=3, top=30):
    """Terms commoner beside this domain than elsewhere in the same genomes.

    Rates are per gene, not per genome, because a 200-gene background sample
    has far more chances to contain a word than ten neighbouring genes do.
    A term must also appear beside the domain in several separate genomes, so
    one gene-dense organism cannot carry a result.
    """
    from collections import Counter
    near_hits, far_hits = Counter(), Counter()
    near_genomes = Counter()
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
        if near_genomes[word] < min_genomes:
            continue
        # Add-one smoothing, so a word unseen in the background is not infinitely enriched.
        background_rate = (far_hits.get(word, 0) + 1) / (far_total + 2) if far_total else 0.01
        observed_rate = hits / max(1, near_total)
        rows.append({
            "term": word,
            "genomes_near": near_genomes[word],
            "genomes_total": len(records),
            "genes_near": hits,
            "genes_read": near_total,
            "observed": round(observed_rate, 4),
            "background": round(background_rate, 4),
            "ratio": round(observed_rate / background_rate, 2) if background_rate else None,
            "p_value": round(binomial_tail(hits, max(1, near_total), background_rate), 8),
        })
    rows.sort(key=lambda r: (r["p_value"], -r["genomes_near"]))
    return rows[:top]


def binomial_tail(k, n, p):
    """P(X >= k) for X ~ Binomial(n, p).

    Worked in log space. The direct form overflows once the agent has read
    a few hundred genomes, because the binomial coefficient of a thousand
    genes outgrows a float long before the probability does.
    """
    from math import exp, lgamma, log
    if p <= 0:
        return 1.0 if k <= 0 else 0.0
    if p >= 1 or k <= 0:
        return 1.0
    if k > n:
        return 0.0
    log_p, log_q = log(p), log(1.0 - p) if p < 1 else float("-inf")
    total = 0.0
    for i in range(k, n + 1):
        term = (lgamma(n + 1) - lgamma(i + 1) - lgamma(n - i + 1)
                + i * log_p + (n - i) * log_q)
        if term < -745:                 # underflows to zero anyway
            if i > k:
                break
            continue
        total += exp(term)
    return min(1.0, total)
