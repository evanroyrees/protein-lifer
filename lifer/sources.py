"""Public data sources. All keyless."""
import json, re, time, urllib.parse, urllib.request

UA = "protein-lifer/0.1 (research agent; contact via repository)"
EBI = "https://www.ebi.ac.uk"
UNIPROT = "https://rest.uniprot.org"
AF = "https://alphafold.ebi.ac.uk"


def _get(url, as_json=True, timeout=120, tries=4, with_headers=False):
    last = None
    for attempt in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            resp = urllib.request.urlopen(req, timeout=timeout)
            body = resp.read().decode("utf-8", "replace")
            out = json.loads(body) if as_json else body
            return (out, dict(resp.headers)) if with_headers else out
        except Exception as exc:          # noqa: BLE001 - network is flaky by nature
            last = exc
            time.sleep(2 * (attempt + 1))
    raise last


def family(pfam_acc):
    """Current InterPro record: description and the counters we watch."""
    url = f"{EBI}/interpro/api/entry/pfam/{pfam_acc}/?extra_fields=counters,description"
    meta = _get(url)["metadata"]
    name = meta["name"]
    counters = meta["counters"]
    return {
        "accession": meta["accession"],
        "short": name["short"] if isinstance(name, dict) else name,
        "name": name["name"] if isinstance(name, dict) else name,
        "description": _strip_tags(meta["description"][0]["text"]) if meta.get("description") else "",
        "proteins": counters.get("proteins", 0),
        "taxa": counters.get("taxa", 0),
        "proteomes": counters.get("proteomes", 0),
        "alphafold_models": (counters.get("structural_models") or {}).get("alphafold", 0),
        "experimental_structures": counters.get("structures", 0),
        "interactions": counters.get("interactions", 0),
        "pathways": counters.get("pathways", 0),
        "domain_architectures": counters.get("domain_architectures", 0),
    }


def architectures(pfam_acc, limit=20):
    """Which other domains sit in the same protein, and how often."""
    data = _get(f"{EBI}/interpro/api/entry/pfam/{pfam_acc}/?ida&page_size={limit}")
    out = []
    for row in data.get("results", []):
        partners = []
        for dom in row["representative"]["domains"]:
            if dom["accession"].startswith("PF") and dom["accession"] != pfam_acc:
                partners.append(dom["name"])
        out.append({"partners": partners, "proteins": row.get("unique_proteins", 0)})
    return out


def members(pfam_acc, size=100, cursor=None, return_cursor=False):
    """Member proteins, with the genome records they came from.

    UniProt pages with an opaque cursor carried in the Link header. Without
    following it the agent would re-read the same first page every day and
    never see past the first few hundred of 13,470 proteins.
    """
    query = urllib.parse.quote(f"xref:pfam-{pfam_acc}")
    fields = "accession,protein_name,organism_name,xref_embl,sequence"
    url = f"{UNIPROT}/uniprotkb/search?query={query}&size={size}&fields={fields}"
    if cursor:
        url += f"&cursor={cursor}"
    data, headers = _get(url, with_headers=True)
    link = headers.get("Link") or headers.get("link") or ""
    match = re.search(r'[?&]cursor=([^&>]+)[^>]*>;\s*rel="next"', link)
    next_cursor = match.group(1) if match else None
    out = []
    for rec in data.get("results", []):
        embl = [
            (x["id"], {p["key"]: p["value"] for p in x.get("properties", [])})
            for x in rec.get("uniProtKBCrossReferences", [])
            if x["database"] == "EMBL"
        ]
        desc = rec.get("proteinDescription", {})
        named = desc.get("recommendedName") or (desc.get("submissionNames") or [{}])[0]
        out.append({
            "accession": rec["primaryAccession"],
            "organism": rec.get("organism", {}).get("scientificName", ""),
            "lineage": rec.get("organism", {}).get("lineage", []),
            "name": (named.get("fullName") or {}).get("value", ""),
            "embl": embl,
            "length": (rec.get("sequence") or {}).get("length"),
        })
    return (out, next_cursor) if return_cursor else out


def literature(terms, page_size=25):
    """Papers that mention the family by any of its names."""
    query = urllib.parse.quote(" OR ".join(f'"{t}"' for t in terms))
    url = (f"{EBI}/europepmc/webservices/rest/search?query={query}"
           f"&format=json&pageSize={page_size}&resultType=core")
    data = _get(url)
    out = []
    for rec in data.get("resultList", {}).get("result", []):
        out.append({
            "id": rec.get("id"),
            "doi": rec.get("doi"),
            "title": rec.get("title"),
            "year": rec.get("pubYear"),
            "journal": (rec.get("journalInfo") or {}).get("journal", {}).get("title"),
            "abstract": (rec.get("abstractText") or "")[:4000],
        })
    return out


def alphafold(uniprot_acc):
    """Predicted structure, if there is one."""
    try:
        data = _get(f"{AF}/api/prediction/{uniprot_acc}")
    except Exception:                     # noqa: BLE001 - absence is a normal answer
        return None
    if not data:
        return None
    rec = data[0]
    return {
        "uniprot": uniprot_acc,
        "model_url": rec.get("pdbUrl"),
        "mean_plddt": rec.get("globalMetricValue"),
        "version": rec.get("latestVersion"),
    }


def genome_annotation(embl_acc, path, timeout=120, tries=2):
    """Annotation only, without the sequence, written to disk.

    The timeout used to be 600 seconds with four tries. One unlucky genome
    could therefore sit for forty minutes and outlast the whole daily
    automation, taking the day's work with it. A genome that will not
    answer in two minutes is better skipped and tried again tomorrow.
    """
    url = f"{EBI}/ena/browser/api/embl/{embl_acc}?annotationOnly=true"
    text = _get(url, as_json=False, timeout=timeout, tries=tries)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)
    return path


def _strip_tags(text):
    out, depth = [], 0
    for char in text:
        if char == "<":
            depth += 1
        elif char == ">":
            depth -= 1
        elif depth == 0:
            out.append(char)
    return "".join(out).strip()
