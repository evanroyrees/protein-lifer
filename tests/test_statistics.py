"""The parts that decide what the agent claims, checked without a network.

These are the places where a quiet bug would turn into a false statement on
a public page, so they are the places with tests.
"""
import math, sys, os, unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from lifer.neighbourhood import binomial_tail, enrichment, terms, VAGUE
from lifer.independence import check


class BinomialTail(unittest.TestCase):
    def test_matches_the_direct_sum_on_small_inputs(self):
        for n, p in ((10, 0.3), (25, 0.05), (40, 0.5)):
            for k in range(0, n + 1):
                direct = sum(math.comb(n, i) * p ** i * (1 - p) ** (n - i)
                             for i in range(k, n + 1))
                self.assertAlmostEqual(binomial_tail(k, n, p), min(1.0, direct), places=10)

    def test_survives_the_sizes_the_agent_actually_reaches(self):
        # The direct form overflows here: comb(5000, 2500) is not a float.
        value = binomial_tail(60, 5000, 0.004)
        self.assertGreater(value, 0.0)
        self.assertLess(value, 1e-9)

    def test_edges(self):
        self.assertEqual(binomial_tail(0, 10, 0.3), 1.0)
        self.assertEqual(binomial_tail(11, 10, 0.3), 0.0)


def record(genome, organism, near, far):
    shape = lambda p: {"product": p, "informative": bool(p) and not VAGUE.match(p),
                       "protein_id": None}
    return {"genome": genome, "organism": organism, "anchor": "x",
            "neighbours": [dict(shape(p), distance=1) for p in near],
            "background": [shape(p) for p in far]}


class Enrichment(unittest.TestCase):
    def test_a_word_common_in_the_background_is_not_evidence(self):
        # "widget" sits beside the anchor and nowhere else; "ribosomal" sits
        # beside it just as often but fills the rest of the genome too.
        records = [record(f"g{i}", f"Genus{i} sp.", ["widget kinase", "ribosomal subunit"],
                          ["ribosomal subunit"] * 50) for i in range(5)]
        rows = {r["term"]: r for r in enrichment(records, min_genomes=1)}
        self.assertLess(rows["widget"]["p_value"], rows["ribosomal"]["p_value"])
        self.assertGreater(rows["widget"]["ratio"], rows["ribosomal"]["ratio"])

    def test_uninformative_names_are_not_counted(self):
        self.assertTrue(VAGUE.match("hypothetical protein"))
        self.assertTrue(VAGUE.match("DUF1234 domain-containing protein"))
        self.assertFalse(VAGUE.match("glyoxalase"))

    def test_boilerplate_words_are_dropped(self):
        self.assertNotIn("domain-containing", terms("VOC domain-containing protein"))
        self.assertIn("glyoxalase", terms("glyoxalase family protein"))


class CladeIndependence(unittest.TestCase):
    def test_one_genus_many_genomes_is_called_out(self):
        records = [record(f"g{i}", "Pseudomonas sp.", ["glyoxalase enzyme"],
                          ["filler protein"] * 50) for i in range(20)]
        rows = check(records, enrichment(records, min_genomes=1))
        got = next(r for r in rows if r["term"] == "glyoxalase")
        self.assertEqual(got["clades_near"], 1)
        self.assertIn("one clade only", got["verdict"])

    def test_the_same_count_spread_over_genera_survives(self):
        records = [record(f"g{i}", f"Genus{i} sp.", ["glyoxalase enzyme"],
                          ["filler protein"] * 50) for i in range(20)]
        rows = check(records, enrichment(records, min_genomes=1))
        got = next(r for r in rows if r["term"] == "glyoxalase")
        self.assertEqual(got["clades_near"], 20)
        self.assertTrue(got["verdict"].startswith("holds"))


class FailedLookupsAreNotAbsences(unittest.TestCase):
    """The bug that made a published number fall while evidence grew.

    A UniProt batch that fails returns nothing, which looks exactly like a
    neighbour with no Pfam domain. Counted that way, a bad minute on the
    network quietly lowers the figure on a public page.
    """

    def records(self, n=6):
        out = []
        for i in range(n):
            out.append({
                "genome": f"c{i}", "organism": f"Genus{i} sp.", "anchor": f"A{i}",
                "source": "uniprot-coordinates",
                "neighbours": [{"product": "x", "informative": True,
                                "protein_id": f"N{i}", "distance": 1}],
                "background": [{"product": "y", "informative": True,
                                "protein_id": f"B{i}{j}"} for j in range(20)],
            })
        return out

    def test_a_genome_whose_lookup_failed_leaves_the_denominator(self):
        from lifer import domains
        records = self.records()
        real = domains.pfam_of

        def fake(accessions, workers=6, conn=None):
            found = {a: ({"PF00001": "Thing"} if a.startswith("N") else {})
                     for a in accessions if not a.startswith("N0")}
            return found, {a for a in accessions if a.startswith("N0")}

        domains.pfam_of = fake
        try:
            out = domains.enrichment(records, min_genomes=1)
        finally:
            domains.pfam_of = real

        self.assertEqual(out["genomes_skipped"], 1)
        self.assertEqual(out["genomes"], 5)
        self.assertIn("not counted", out["note"])
        row = next(r for r in out["rows"] if r["pfam"] == "PF00001")
        # Five genomes looked up, five carry it: the failure is absent from
        # both halves rather than counted as five out of six.
        self.assertEqual((row["genomes_near"], row["genomes_total"]), (5, 5))


class FailureIsNotAbsence(unittest.TestCase):
    """A download that failed says nothing about whether the protein is there."""

    def setUp(self):
        from lifer import store
        self.store = store
        self.conn = store.connect(":memory:")
        self.conn.execute(
            "INSERT INTO member (accession,organism,name,embl,protein_id,seen_at)"
            " VALUES ('A','Genus sp.','p','E','P','now')")
        self.conn.commit()

    def state(self):
        return self.conn.execute(
            "SELECT state, attempts FROM member WHERE accession='A'").fetchone()

    def test_a_failure_leaves_the_genome_queued_until_it_has_had_a_fair_chance(self):
        self.store.note_attempt(self.conn, "A")
        self.assertEqual(self.state()["state"], "queued")
        self.store.note_attempt(self.conn, "A")
        self.assertEqual(self.state()["state"], "queued")
        self.store.note_attempt(self.conn, "A")
        self.assertEqual(self.state()["state"], "unreachable")

    def test_the_least_tried_genome_comes_first(self):
        self.conn.execute(
            "INSERT INTO member (accession,organism,name,embl,protein_id,seen_at)"
            " VALUES ('B','Other sp.','p','E2','P2','later')")
        self.conn.commit()
        self.store.note_attempt(self.conn, "A")
        self.assertEqual([r["accession"] for r in self.store.next_queued(self.conn, 2)],
                         ["B", "A"])

    def test_retired_genomes_come_back_exactly_once_and_wait_their_turn(self):
        self.conn.execute(
            "INSERT INTO member (accession,organism,name,embl,protein_id,seen_at)"
            " VALUES ('B','Other sp.','p','E2','P2','later')")
        self.conn.commit()
        self.store.mark(self.conn, "A", "absent")
        self.assertEqual(self.store.requeue_absent(self.conn), 1)
        self.assertEqual(self.state()["state"], "queued")
        # A is older, but it has been asked once already, so the genome
        # nobody has tried goes first and the agent reads something new.
        self.assertEqual([r["accession"] for r in self.store.next_queued(self.conn, 2)],
                         ["B", "A"])
        self.store.mark(self.conn, "A", "absent")
        self.assertEqual(self.store.requeue_absent(self.conn), 0)
        self.assertEqual(self.state()["state"], "absent")


if __name__ == "__main__":
    unittest.main()


class UnknownStrandIsNotDrawnAsAnArrow(unittest.TestCase):
    """The caption promises genes are pointed only where the strand is known.

    Nothing in the figure may imply a direction the record does not hold, so
    an unknown strand has to come out as a plain box with no nose.
    """

    def test_blunt_without_strand(self):
        from web import figures
        box = figures._arrow(0, 0, 40, 14, None, "#000", "none", "g")
        self.assertIn("<rect", box)
        self.assertNotIn("<path", box)

    def test_pointed_with_strand(self):
        from web import figures
        fwd = figures._arrow(0, 0, 40, 14, 1, "#000", "none", "g")
        rev = figures._arrow(0, 0, 40, 14, -1, "#000", "none", "g")
        self.assertIn("<path", fwd)
        self.assertIn("<path", rev)
        self.assertNotEqual(fwd, rev)

    def test_map_of_strandless_records_has_no_arrow_paths(self):
        from web import figures
        recs = [{"genome": "X1", "organism": "Fakeus one",
                 "neighbours": [{"distance": d, "side": s, "product": "p",
                                 "protein_id": f"A{d}{s}"}
                                for d in range(1, 6) for s in (-1, 1)]}]
        svg = figures.neighbourhood(recs, lambda a: False, "DUF", "Hit", rows=1)
        self.assertNotIn("<path", svg)
        self.assertEqual(svg.count("<rect"), 11)


class TheJournalSaysWhatItCouldNotRead(unittest.TestCase):
    """A day that drops a genome in silence lets the published denominator
    move with no explanation, which is the one thing this page may not do."""

    def _conn(self):
        from lifer import store
        conn = store.connect(":memory:")
        conn.execute(
            "INSERT INTO member (accession,organism,name,embl,protein_id,"
            "state,seen_at,lineage,attempts) VALUES "
            "('P1','Fakeus one','n','AB000001','CAA00001.1','queued','now','[]',0)")
        conn.commit()
        return conn

    def test_failure_is_reported_and_retried(self):
        from lifer import store
        conn = self._conn()
        self.assertEqual(store.note_attempt(conn, "P1"), 1)

    def test_third_failure_retires_the_genome(self):
        from lifer import store
        conn = self._conn()
        for _ in range(2):
            store.note_attempt(conn, "P1")
        self.assertEqual(store.note_attempt(conn, "P1"), 3)
        row = conn.execute(
            "SELECT state FROM member WHERE accession='P1'").fetchone()
        self.assertEqual(row["state"], "unreachable")

    def _row(self, acc):
        return {"accession": acc, "organism": "Fakeus one", "lineage": "[]"}

    def test_counts_each_outcome_from_a_real_days_results(self):
        from lifer import daily, store
        conn = self._conn()
        for acc in ("P2", "P3", "P4", "P5"):
            conn.execute(
                "INSERT INTO member (accession,organism,name,embl,protein_id,"
                "state,seen_at,lineage,attempts) VALUES "
                f"('{acc}','Fakeus one','n','AB1','CAA1','queued','now','[]',0)")
        # P1 has already failed twice, so today's failure is its last.
        store.note_attempt(conn, "P1")
        store.note_attempt(conn, "P1")
        record = {"genome": "AB1", "anchor": "P4", "neighbours": [],
                  "background": [], "source": "uniprot-coordinates"}
        counts = daily.record_results(conn, [
            (self._row("P1"), (None, "failed")),
            (self._row("P2"), (None, "failed")),
            (self._row("P5"), (None, "failed")),
            (self._row("P3"), (None, "absent")),
            (self._row("P4"), (record, "ok")),
        ])
        # Two ordinary failures against one retirement, so swapping the two
        # branches changes the numbers and the test notices.
        self.assertEqual(counts, {"read": 1, "failed": 2, "absent": 1,
                                  "retired": 1})
        state = dict(conn.execute(
            "SELECT accession, state FROM member").fetchall())
        self.assertEqual(state["P1"], "unreachable")
        self.assertEqual(state["P2"], "queued")
        self.assertEqual(state["P5"], "queued")
        self.assertEqual(state["P3"], "absent")
        self.assertEqual(state["P4"], "read")

    def test_a_retired_genome_is_not_described_as_one_to_retry(self):
        from lifer import daily
        lines = daily.reading_lines(
            {"read": 1, "failed": 0, "absent": 0, "retired": 2})
        joined = " ".join(lines)
        self.assertIn("will not be tried again", joined)
        self.assertNotIn("will be tried again, and are counted", joined)

    def test_a_silent_day_says_nothing_it_need_not(self):
        from lifer import daily
        lines = daily.reading_lines(
            {"read": 3, "failed": 0, "absent": 0, "retired": 0})
        self.assertEqual(len(lines), 1)
