"""The case file: one page, served from the Sprite, no build step.

The page is deliberately plain. Everything on it is either a number the
agent counted or a sentence the agent computed from those numbers, and the
two are kept visibly apart. Evidence is read from the day's stored tables
rather than recomputed, so opening the page costs nothing and shows exactly
what the agent believed when it last woke.
"""
import html, json, os, sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from lifer import neighbourhood, store                      # noqa: E402
from web import figures                                     # noqa: E402

PORT = int(os.environ.get("PORT", "8080"))

CSS = """
:root{--ink:#17150f;--paper:#f6f2e9;--rule:#d8cfbd;--accent:#8c3a1e;--muted:#6b6355;
 --good:#2f6b43;--warn:#8a6d1f;--card:rgba(140,58,30,.05)}
*{box-sizing:border-box}
body{margin:0;background:var(--paper);color:var(--ink);
 font:16px/1.6 "Iowan Old Style",Palatino,Georgia,serif}
main{max-width:48rem;margin:0 auto;padding:4rem 1.5rem 6rem}
h1{font-size:1.5rem;letter-spacing:.02em;margin:0 0 .2rem}
h2{font-size:.78rem;text-transform:uppercase;letter-spacing:.16em;color:var(--muted);
 margin:3.5rem 0 .9rem;font-weight:600}
.sub{color:var(--muted);margin:0 0 3rem;font-size:.95rem}
.claim{font-size:1.2rem;line-height:1.55}
.meter{height:3px;background:var(--rule);margin:1.3rem 0 .4rem}
.meter i{display:block;height:3px;background:var(--accent)}
.small{font-size:.82rem;color:var(--muted)}
.small b{color:var(--ink)}
table{border-collapse:collapse;width:100%;font-size:.86rem}
th{text-align:left;font-weight:600;font-size:.68rem;letter-spacing:.1em;
 text-transform:uppercase;color:var(--muted);padding:.4rem 0;border-bottom:1px solid var(--rule)}
td{padding:.42rem 0;border-bottom:1px solid rgba(216,207,189,.5);vertical-align:top}
th.n{text-align:right}
td.n,th.n{font-variant-numeric:tabular-nums;white-space:nowrap;padding-left:.8rem}
td.n{text-align:right}
.term{font-weight:600}
.pf{font:12px/1.5 ui-monospace,Menlo,monospace;color:var(--muted)}
.verdict{font-size:.76rem;color:var(--muted)}
.verdict.ok{color:var(--good)}
.verdict.no{color:var(--warn)}
.facts{display:grid;grid-template-columns:repeat(auto-fit,minmax(7.5rem,1fr));gap:1.3rem}
.facts div b{display:block;font-size:1.45rem;font-variant-numeric:tabular-nums;font-weight:600}
.facts div span{font-size:.72rem;text-transform:uppercase;letter-spacing:.09em;color:var(--muted)}
.box{background:var(--card);border-left:2px solid var(--accent);padding:1rem 1.2rem;margin:0}
.box p{margin:.4rem 0}
.day{border-top:1px solid var(--rule);padding:1.1rem 0}
.day h3{margin:0 0 .35rem;font-size:.8rem;letter-spacing:.09em;color:var(--accent);
 text-transform:uppercase;font-weight:600}
.day pre{margin:0;font:13px/1.65 ui-monospace,Menlo,monospace;white-space:pre-wrap;color:#3a352b}
footer{margin-top:4rem;border-top:1px solid var(--rule);padding-top:1rem;font-size:.78rem;
 color:var(--muted)}
a{color:var(--accent)}
@media(prefers-color-scheme:dark){
 :root{--ink:#e8e2d4;--paper:#14130f;--rule:#352f24;--accent:#d2794f;--muted:#938a77;
  --good:#7fb792;--warn:#cdab5c;--card:rgba(210,121,79,.07)}
 .day pre{color:#c3bcac}}
""" + figures.CSS


def _p(value):
    """A p value a reader can take in at a glance."""
    if value is None:
        return "&mdash;"
    if value == 0:
        return "&lt;1e-300"
    if value < 0.001:
        return f"{value:.0e}"
    return f"{value:.4f}"


def domain_table(evidence, esc):
    if not evidence or not evidence["dicts"]:
        return ("<p class=small>No domain-level evidence yet. It needs genomes read through "
                "the coordinate route, which is the only one that gives the neighbours "
                "accessions to look up.</p>")
    rows = "".join(
        f"<tr><td class='term'>{esc(str(r['name']))}<div class=pf>{esc(str(r['pfam']))}</div></td>"
        f"<td class=n>{r['genomes_near']} / {r['genomes_total']}</td>"
        f"<td class=n>{r['clades_near']} / {r['clades_total']}</td>"
        f"<td class=n>{r['ratio']}&times;</td>"
        f"<td class=n>{_p(r['p_value'])}</td></tr>"
        for r in evidence["dicts"][:12])
    return ("<div class=tablewrap><table>"
            "<tr><th>Pfam domain beside it</th><th class=n>Genomes</th>"
            "<th class=n>Genera</th><th class=n>Ratio</th><th class=n>p</th></tr>"
            f"{rows}</table>"
            "<p class=swipe>Scroll the table sideways for the rest of the "
            "columns.</p></div>")


def word_table(evidence, esc):
    if not evidence or not evidence["dicts"]:
        return "<p class=small>Not enough genomes read yet.</p>"
    out = []
    for r in evidence["dicts"][:12]:
        verdict = r.get("verdict") or ""
        css = "ok" if verdict.startswith("holds") else "no"
        out.append(
            f"<tr><td class='term'>{esc(str(r['term']))}"
            f"<div class='verdict {css}'>{esc(verdict)}</div></td>"
            f"<td class=n>{r['genomes_near']} / {r['genomes_total']}</td>"
            f"<td class=n>{r.get('clades_near','&mdash;')} / {r.get('clades_total','&mdash;')}</td>"
            f"<td class=n>{'&mdash;' if r['ratio'] is None else str(r['ratio']) + '&times;'}</td>"
            f"<td class=n>{_p(r['p_value'])}</td>"
            f"<td class=n>{_p(r.get('p_value_one_per_clade'))}</td></tr>")
    return ("<div class=tablewrap><table>"
            "<tr><th>Gene word nearby</th><th class=n>Genomes</th>"
            "<th class=n>Genera</th><th class=n>Ratio</th><th class=n>p</th>"
            "<th class=n>p, one per genus</th></tr>"
            + "".join(out) + "</table>"
            "<p class=swipe>Scroll the table sideways for the rest of the "
            "columns.</p></div>")


def control_box(controls, esc):
    if not controls:
        return ("<p class=small>The method has not been checked against a known answer yet. "
                "Until it has, nothing above should be believed.</p>")
    out = []
    for c in controls:
        ok = c["verdict"] == "recovered"
        found = ", ".join(
            f"{esc(h['term'])} ({h['ratio']}&times;, {h['clades_near']} genera)"
            for h in c["recovered"][:5]) or "nothing that was expected"
        out.append(
            f"<div class=box><p class=small><b>{esc(c['about'])}</b></p>"
            f"<p class=small>The known answer, written into the code before the run: "
            f"{esc(c['known_answer'])}.</p>"
            f"<p class=small>Over {c['genomes_read']} genomes the same code, unchanged, "
            f"returned: {found}.</p>"
            f"<p class='verdict {'ok' if ok else 'no'}'>{esc(c['meaning'])}</p></div>")
    return "".join(out)


def gene_maps(conn, by_domain, esc):
    """The evidence as a picture: the genes themselves, in genome order."""
    rows = (by_domain or {}).get("dicts") or []
    if not rows:
        return ""
    lead = rows[0]
    records = [r for r in store.all_neighbourhoods(conn)
               if r.get("source") == "uniprot-coordinates"]
    if not records:
        return ""
    wanted = {n.get("protein_id") for r in records for n in r["neighbours"]}
    known = store.cached_pfam(conn, [a for a in wanted if a])
    if not known:
        return ""

    def carries(accession):
        return bool(accession) and lead["pfam"] in (known.get(accession) or {})

    svg = figures.neighbourhood(records, carries, "the domain", lead["name"])
    if not svg:
        return ""
    # Say which it is rather than leave the reader to infer it from a picture
    # in which nothing happens to be pointed.
    any_strand = any(n.get("strand") for r in records for n in r["neighbours"])
    strand_note = (
        "Genes are pointed only where the record says which strand they are read "
        "from; the rest are drawn blunt rather than guessed at."
        if any_strand else
        "Every gene is drawn blunt, because the agent did not record which strand "
        "these genes are on when it read them. It records it now, so later "
        "genomes will be pointed and these will stay blunt until they are read "
        "again.")
    return f"""
<h2>The evidence, as genes</h2>
<p class=small>Each row is one genome, from a different genus, with the five genes
either side of this domain in the order they appear on the chromosome. A flat line
means nothing is annotated in that slot. Hovering a gene names it. {strand_note}
The last two rows are genomes where
{esc(lead['name'])} is <em>not</em> next door, because a picture that showed only
the agreeing cases would not be evidence of anything.</p>
<div class=figwrap>{svg}<p class=swipe>Scroll the map sideways to see every gene.</p></div>
<div class=legend>
<span><i style="background:var(--fig-anchor)"></i>this domain</span>
<span><i style="background:var(--fig-hit)"></i>{esc(lead['name'])} ({esc(lead['pfam'])})</span>
<span><i style="background:transparent;border:2px solid var(--fig-other)"></i>any other gene</span>
</div>"""


def page(conn):
    facts_row = conn.execute(
        "SELECT facts FROM snapshot ORDER BY day DESC LIMIT 1").fetchone()
    facts = json.loads(facts_row["facts"]) if facts_row else {}
    entries = store.journal_entries(conn)
    counts = store.counts(conn)
    latest = entries[0] if entries else None
    esc = html.escape

    by_domain = store.latest_evidence(conn, "domains")
    by_word = store.latest_evidence(conn, "enrichment")
    if not by_word:
        live = neighbourhood.enrichment(store.all_neighbourhoods(conn))
        by_word = {"dicts": [dict(r, verdict="") for r in live], "note": ""}

    journal = "".join(
        f"<div class='day'><h3>Day {len(entries)-i} &middot; {esc(e['day'])}</h3>"
        f"<pre>{esc(e['entry'])}</pre></div>"
        for i, e in enumerate(entries))

    confidence = (latest["confidence"] if latest else 0) or 0
    return f"""<!doctype html><html lang=en><meta charset=utf-8>
<meta name=viewport content="width=device-width,initial-scale=1">
<title>{esc(facts.get('short','DUF'))} &mdash; a protein nobody knows</title>
<style>{CSS}</style><main>
<h1>{esc(facts.get('short','?'))} &middot; {esc(facts.get('accession',''))}</h1>
<p class=sub>{esc(facts.get('description',''))}</p>

<h2>Day {counts['days']} on the job</h2>
<p class=claim>{esc(latest['hypothesis']) if latest else 'The agent has not woken yet.'}</p>
<div class=meter><i style="width:{round(confidence*100)}%"></i></div>
<p class=small>Confidence {confidence}. That is the agent's own estimate from its counts,
not a measurement of anything.</p>
<p class=small><b>What would change its mind:</b>
{esc(latest['falsifier']) if latest else '&mdash;'}</p>

<h2>Is the method any good?</h2>
<p class=small>The whole argument rests on one assumption: that a regulator of this kind
sits beside the genes it controls. So the same code is pointed at a sensor domain whose
ligand has been known for decades, and either it finds it or the claim above is worth
nothing.</p>
{control_box(store.controls(conn), esc)}

<h2>The evidence: domains beside it</h2>
<p class=small>Pfam domains carried by the genes within five genes of this one, counted
once per genome, against a background sample drawn from the same genome. Domains rather
than gene names, because the same protein fold reaches the agent under several names and
counting words splits one piece of evidence into three weak ones.</p>
{domain_table(by_domain, esc)}
<div class=figwrap>{figures.enrichment((by_domain or {}).get("dicts") or [])}<p class=swipe>Scroll the chart sideways to see the numbers.</p></div>
<p class=small>How much commoner each domain is beside this one than elsewhere in the
same genomes. A hollow mark is a domain seen in fewer than three genera, which the
agent does not count as evidence however large its ratio. They are drawn rather than
dropped.</p>
{gene_maps(conn, by_domain, esc)}

<h2>The evidence: words beside it</h2>
<p class=small>The same question asked of gene names, which cover more genomes but are not
a controlled vocabulary. The last column re-runs the test with every genus collapsed to a
single genome, so an over-sampled lineage cannot carry a result on its own.</p>
{word_table(by_word, esc)}

<h2>What is known for certain</h2>
<div class=facts>
<div><b>{facts.get('proteins',0):,}</b><span>proteins</span></div>
<div><b>{facts.get('taxa',0):,}</b><span>species</span></div>
<div><b>{facts.get('experimental_structures',0)}</b><span>solved structures</span></div>
<div><b>{counts['papers']}</b><span>papers naming it</span></div>
<div><b>{counts['genomes_read']:,}</b><span>genomes read</span></div>
<div><b>{counts['queued']:,}</b><span>still queued</span></div>
</div>

<h2>The journal</h2>{journal}
<footer>Evidence from InterPro, UniProt, AlphaFold, ENA and Europe PMC, all public and
none of it behind a key. The numbers on this page were counted by the agent; the
sentences around them were computed from those numbers. Nothing here is a finding.
<a href="/case.json">The same thing as JSON.</a></footer>
</main></html>"""


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):                                      # noqa: N802
        conn = store.connect()
        if self.path.startswith("/case.json"):
            body = json.dumps({
                "counts": store.counts(conn),
                "domains": (store.latest_evidence(conn, "domains") or {}).get("dicts", []),
                "words": (store.latest_evidence(conn, "enrichment") or {}).get("dicts", []),
                "controls": store.controls(conn),
                "journal": [dict(r) for r in store.journal_entries(conn, 60)],
            }, indent=1).encode()
            kind = "application/json"
        elif self.path.startswith("/health"):
            body, kind = b"ok", "text/plain"
        else:
            body = page(conn).encode()
            kind = "text/html; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
