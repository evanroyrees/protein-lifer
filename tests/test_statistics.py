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


if __name__ == "__main__":
    unittest.main()
