"""Does the method work? Run it where the answer is already known.

The agent's claim about DUF6597 rests entirely on one assumption: that an
AraC-type regulator sits beside the genes it controls, so the neighbours
say what the sensor responds to. That assumption is either true enough to
build on or it is not, and arguing about it is pointless when it can be
tested.

So the same pipeline, unchanged, is pointed at a sensor domain whose ligand
has been known for decades. The expected answer is written down here before
the run, in `expect`, and the run either recovers it or it does not. A
failure here invalidates the DUF6597 claim, and the agent says so on its
own page.

    python3 -m lifer.control --genomes 24

PF02311 is the effector-binding domain of AraC and its relatives. In the
UniProt members the agent draws, the family is dominated by the rhamnose
regulators RhaR and RhaS, whose ligand is L-rhamnose and whose operon is
rhaBAD: rhamnulokinase, L-rhamnose isomerase, rhamnulose-1-phosphate
aldolase. If the neighbourhood argument holds, those genes must come back
near the top without anyone having named them to the code.
"""
import argparse, json, os

CONTROLS = {
    "PF02311": {
        "name": "AraC_binding, the effector-binding domain of AraC and RhaR/RhaS",
        "known": "L-rhamnose, in the members this draws; L-arabinose in AraC itself",
        "expect": ["rhamnulokinase", "rhamnose", "aldolase", "isomerase",
                   "arabinose", "rhamnulose-1-phosphate"],
        "why": "The ligand of these regulators has been known since the 1970s and "
               "the operon they control sits beside them.",
    },
}


def run(pfam="PF02311", genomes=24, db=None):
    os.environ["LIFER_PFAM"] = pfam
    os.environ["LIFER_NAMES"] = pfam
    db = db or f"control-{pfam}.sqlite"
    from . import daily, independence, neighbourhood, store

    conn = store.connect(db)
    while store.counts(conn)["genomes_read"] < genomes:
        before = store.counts(conn)["genomes_read"]
        daily.run(conn, genomes=min(12, genomes - before))
        if store.counts(conn)["genomes_read"] == before:
            break

    records = store.all_neighbourhoods(conn)
    table = independence.check(records, neighbourhood.enrichment(records))
    spec = CONTROLS.get(pfam, {})
    expect = [e.lower() for e in spec.get("expect", [])]

    hits = [r for r in table[:15]
            if any(e in r["term"].lower() or r["term"].lower() in e for e in expect)]
    verdict = ("recovered" if hits else "did not recover")
    return {
        "pfam": pfam,
        "about": spec.get("name", pfam),
        "known_answer": spec.get("known", ""),
        "genomes_read": len(records),
        "expected_terms": spec.get("expect", []),
        "recovered": [{"term": r["term"], "genomes_near": r["genomes_near"],
                       "clades_near": r["clades_near"], "ratio": r["ratio"],
                       "p_value": r["p_value"]} for r in hits],
        "top_terms": [r["term"] for r in table[:10]],
        "verdict": verdict,
        "meaning": ("The method names a known ligand from gene neighbours alone, so the "
                    "same reasoning applied to DUF6597 is worth something."
                    if hits else
                    "The method failed on a family whose answer is known. Until that is "
                    "explained, the DUF6597 claim should not be believed."),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pfam", default="PF02311")
    parser.add_argument("--genomes", type=int, default=24)
    parser.add_argument("--db")
    args = parser.parse_args()
    print(json.dumps(run(args.pfam, args.genomes, args.db), indent=2))
