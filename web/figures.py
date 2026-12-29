"""Figures for the case file, drawn as inline SVG with no build step.

Two of them, because two things on this page are hard to believe from a
table alone.

The first is the evidence itself. "A domain is enriched among neighbouring
genes" is an abstraction; the gene map is the thing the abstraction is made
of, and a reader can see in a second whether the arrangement repeats across
unrelated organisms or whether it is one lineage copied out several times.

The second is the enrichment, drawn so that the terms which fail the clade
check sit in the same picture as the ones that pass, visibly failing. A
chart that quietly dropped them would be a nicer chart and a worse one.

Colours are the first two slots of a validated categorical palette, checked
against both of this page's surfaces with the all-pairs rule. Orange sits
below 3:1 on the light surface, so every mark that uses it carries a direct
label, and the tables above are the table view.
"""
import html

# Categorical slot 2 (anchor) and slot 1 (the domain under test).
ANCHOR = "var(--fig-anchor)"
HIT = "var(--fig-hit)"
OTHER = "var(--fig-other)"

CSS = """
:root{--fig-anchor:#f47230;--fig-hit:#257de0;--fig-other:#cfc6b2;
 --fig-ink:#17150f;--fig-mute:#6b6355;--fig-rule:#ddd4c2}
@media(prefers-color-scheme:dark){:root{--fig-anchor:#e76624;--fig-hit:#338ced;
 --fig-other:#564e3b;--fig-ink:#e8e2d4;--fig-mute:#938a77;--fig-rule:#4a4335}}
.fig{width:100%;min-width:30rem;height:auto;display:block;margin:.6rem 0 0}
.fig text{font:11px/1.3 ui-monospace,Menlo,monospace;fill:var(--fig-mute)}
.fig text.name{font:12px/1.3 "Iowan Old Style",Palatino,Georgia,serif;fill:var(--fig-ink)}
.fig text.lab{font-weight:600;fill:var(--fig-ink)}
.fig .key{font:11px/1.3 ui-monospace,Menlo,monospace}
.figwrap,.tablewrap{overflow-x:auto;-webkit-overflow-scrolling:touch}
.tablewrap table{min-width:30rem}
/* On a narrow screen these scroll sideways. Say so, or a reader takes the
   cut-off edge for the whole table. */
.swipe{display:none}
@media(max-width:35.5rem){.swipe{display:block;font-size:.74rem;
 color:var(--fig-mute);margin:.3rem 0 0}}
.legend{display:flex;flex-wrap:wrap;gap:1rem;margin:.7rem 0 0;font-size:.74rem;
 color:var(--muted);align-items:center}
.legend i{display:inline-block;width:.75rem;height:.6rem;border-radius:2px;
 margin-right:.35rem;vertical-align:-1px}
"""


def _esc(text):
    return html.escape(str(text or ""), quote=True)


def _arrow(x, y, w, h, strand, fill, stroke, title):
    """One gene.

    Pointed only when `strand` says which way it is read. An unknown strand
    is drawn as a plain rounded box, because a nose on it would tell the
    reader something the record does not contain.
    """
    tip = min(13, w * 0.4)
    r = 3
    if strand is None:
        d = (f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" '
             f'fill="{fill}" stroke="{stroke}" stroke-width="2">'
             f'<title>{_esc(title)}</title></rect>')
        return d
    if strand == -1:
        d = (f"M{x+w-r},{y} L{x+tip},{y} L{x},{y+h/2} L{x+tip},{y+h} "
             f"L{x+w-r},{y+h} Q{x+w},{y+h} {x+w},{y+h-r} "
             f"L{x+w},{y+r} Q{x+w},{y} {x+w-r},{y} Z")
    else:
        d = (f"M{x+r},{y} L{x+w-tip},{y} L{x+w},{y+h/2} L{x+w-tip},{y+h} "
             f"L{x+r},{y+h} Q{x},{y+h} {x},{y+h-r} "
             f"L{x},{y+r} Q{x},{y} {x+r},{y} Z")
    return (f'<path d="{d}" fill="{fill}" stroke="{stroke}" stroke-width="2">'
            f'<title>{_esc(title)}</title></path>')


def neighbourhood(records, carries, anchor_label, hit_label, rows=8, width=760):
    """A gene map of the neighbourhoods, one genome per row.

    `carries` answers, for a neighbour's accession, whether it holds the
    domain under test. Genomes are chosen from as many different genera as
    possible, because the point of the picture is that the arrangement
    repeats in organisms that are not close relatives.
    """
    withhit, without, seen = [], [], set()
    for rec in records:
        genus = (rec.get("organism") or "?").split()[0]
        if genus in seen:
            continue
        hits = [n for n in rec["neighbours"] if carries(n.get("protein_id"))]
        (withhit if hits else without).append(rec)
        seen.add(genus)
    chosen = withhit[:max(1, rows - 2)] + without[:2]
    if not chosen:
        return ""

    pad_l, gene_w, gap, gene_h, row_h, top = 104, 44, 6, 17, 30, 26
    height = top + row_h * len(chosen) + 10
    out = [f'<svg class="fig" viewBox="0 0 {width} {height}" role="img" '
           f'aria-label="Gene maps around {_esc(anchor_label)} in '
           f'{len(chosen)} genomes from different genera">']
    out.append(f'<text x="{pad_l}" y="14">five genes either side, '
               f'nearest the centre</text>')

    for i, rec in enumerate(chosen):
        y = top + i * row_h
        full = rec.get("organism") or rec["genome"]
        # Label by genus, not by an abbreviated species name. The caption
        # claims one genome per genus, and "S. iranensis" beside
        # "S. norvegicum" reads as one genus when it is two, which is the
        # doubt this figure exists to settle.
        label = full.split()[0] if full.split() else full
        if len(label) > 16:
            label = label[:15] + "\u2026"
        out.append(f'<text class="name" x="0" y="{y + gene_h - 4}">{_esc(label)}'
                   f'<title>{_esc(full)}</title></text>')
        by_distance = {}
        for n in rec["neighbours"]:
            by_distance.setdefault(n.get("distance"), []).append(n)
        def at(d, side):
            got = by_distance.get(d, [])
            # Newer records say which side of the anchor each gene sat on.
            # Older ones do not, so fall back to the order they were stored
            # in, which is left first.
            sided = [n for n in got if n.get("side") == side]
            if sided:
                return sided[0]
            if any(n.get("side") for n in got):
                return None
            i = 0 if side == -1 else 1
            return got[i] if len(got) > i else None

        slots = [at(d, -1) for d in (5, 4, 3, 2, 1)]
        slots.append("ANCHOR")
        slots += [at(d, 1) for d in (1, 2, 3, 4, 5)]
        for j, item in enumerate(slots):
            x = pad_l + j * (gene_w + gap)
            if item == "ANCHOR":
                out.append(_arrow(x, y, gene_w, gene_h, rec.get("anchor_strand"),
                                  ANCHOR, "none",
                                  f"{anchor_label} in {rec.get('organism') or rec['genome']}"))
                continue
            if item is None:
                out.append(f'<rect x="{x}" y="{y + gene_h / 2 - 1}" width="{gene_w}" '
                           f'height="2" fill="var(--fig-rule)"/>')
                continue
            hit = carries(item.get("protein_id"))
            # Point the gene only where the record says which way it reads.
            # Guessing from its position would put a claim in the picture
            # that is nowhere in the data.
            out.append(_arrow(x, y, gene_w, gene_h, item.get("strand"),
                              HIT if hit else "none",
                              "none" if hit else "var(--fig-other)",
                              item.get("product") or "unnamed gene"))
    out.append("</svg>")
    return "".join(out)


def enrichment(rows, width=760, top=9):
    """Ratio against the background, with the clade verdict kept in the picture."""
    rows = [r for r in rows if r.get("ratio")][:top]
    if not rows:
        return ""
    pad_l, pad_r, row_h, head = 188, 124, 28, 22
    height = head + row_h * len(rows) + 8
    span = width - pad_l - pad_r
    biggest = max(r["ratio"] for r in rows)
    # The axis has to reach past the largest mark, or the chart quietly
    # understates the very row a reader came to look at.
    top_v = next((m for m in (5, 10, 20, 25, 50, 100, 200) if m >= biggest), biggest)
    ticks = [t for t in (1, top_v / 4, top_v / 2, top_v) if t >= 1]
    ticks = sorted({round(t) if t >= 10 else round(t, 1) for t in ticks})
    scale = lambda v: pad_l + span * (v / top_v)

    out = [f'<svg class="fig" viewBox="0 0 {width} {height}" role="img" '
           f'aria-label="How much commoner each domain is beside this one '
           f'than in the same genomes at large">']
    for t in ticks:
        x = scale(t)
        out.append(f'<line x1="{x}" y1="{head - 8}" x2="{x}" y2="{height - 10}" '
                   f'stroke="var(--fig-rule)" stroke-width="1"/>')
        out.append(f'<text x="{x}" y="{head - 12}" text-anchor="middle">{t}\u00d7</text>')

    for i, r in enumerate(rows):
        y = head + i * row_h + row_h / 2
        label = r.get("name") or r.get("pfam") or r.get("term")
        if len(str(label)) > 24:
            label = str(label)[:23] + "\u2026"
        clades = r.get("clades_near") or 0
        # Three genera is the floor the agent's own judgement uses; below it
        # a term is drawn hollow, so a reader sees it failing rather than
        # not seeing it at all.
        weak = clades < 3
        out.append(f'<text class="name" x="0" y="{y + 4}">{_esc(label)}</text>')
        out.append(f'<line x1="{pad_l}" y1="{y}" x2="{scale(r["ratio"])}" y2="{y}" '
                   f'stroke="{HIT if not weak else "var(--fig-other)"}" stroke-width="2"/>')
        out.append(
            f'<circle cx="{scale(r["ratio"])}" cy="{y}" r="5.5" '
            f'fill="{"none" if weak else HIT}" stroke="{HIT if not weak else "var(--fig-other)"}" '
            f'stroke-width="2"><title>{_esc(label)}: {r["ratio"]} times the background '
            f'rate, in {r.get("genomes_near")} genomes over {clades} genera</title></circle>')
        out.append(f'<text class="lab" x="{width - pad_r + 12}" y="{y}">'
                   f'{r["ratio"]}\u00d7</text>')
        out.append(f'<text x="{width - pad_r + 12}" y="{y + 13}">'
                   f'{clades} {"genus" if clades == 1 else "genera"}'
                   f'{"" if not weak else " only"}</text>')
    out.append("</svg>")
    return "".join(out)
