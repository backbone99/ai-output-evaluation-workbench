"""Unit tests for app.stats, checked against hand-computed values."""

import unittest

from app import stats


class TestBasicSummaries(unittest.TestCase):
    def test_mean(self):
        self.assertEqual(stats.mean([1, 2, 3, 4, 5]), 3.0)
        self.assertAlmostEqual(stats.mean([5, 4, 4]), 13 / 3)

    def test_mean_empty(self):
        self.assertIsNone(stats.mean([]))

    def test_median_odd_and_even(self):
        self.assertEqual(stats.median([3, 1, 2]), 2.0)
        self.assertEqual(stats.median([1, 2, 3, 4]), 2.5)
        self.assertIsNone(stats.median([]))

    def test_stdev_population(self):
        # Values 2,4,4,4,5,5,7,9 have mean 5 and population stdev 2.
        self.assertAlmostEqual(stats.stdev([2, 4, 4, 4, 5, 5, 7, 9]), 2.0)
        self.assertEqual(stats.stdev([4]), 0.0)
        self.assertIsNone(stats.stdev([]))

    def test_distribution_includes_zero_buckets(self):
        self.assertEqual(
            stats.score_distribution([5, 5, 3]),
            {"1": 0, "2": 0, "3": 1, "4": 0, "5": 2},
        )
        self.assertEqual(
            stats.score_distribution([]),
            {"1": 0, "2": 0, "3": 0, "4": 0, "5": 0},
        )

    def test_summarise_scores(self):
        summary = stats.summarise_scores([5, 4, 4, 3])
        self.assertEqual(summary["count"], 4)
        self.assertEqual(summary["mean"], 4.0)
        self.assertEqual(summary["median"], 4.0)
        self.assertEqual(summary["min"], 3)
        self.assertEqual(summary["max"], 5)

    def test_summarise_empty(self):
        summary = stats.summarise_scores([])
        self.assertEqual(summary["count"], 0)
        self.assertIsNone(summary["mean"])
        self.assertIsNone(summary["median"])


class TestPairwise(unittest.TestCase):
    def test_win_rates_include_ties_in_denominator(self):
        summary = stats.pairwise_summary(["A", "A", "B", "tie", None])
        self.assertEqual(summary["total"], 4)
        self.assertEqual(summary["wins_a"], 2)
        self.assertEqual(summary["wins_b"], 1)
        self.assertEqual(summary["ties"], 1)
        self.assertEqual(summary["win_rate_a"], 0.5)
        self.assertEqual(summary["win_rate_b"], 0.25)
        self.assertEqual(summary["tie_rate"], 0.25)
        self.assertAlmostEqual(summary["decisive_win_rate_a"], 2 / 3, places=4)

    def test_pairwise_empty(self):
        summary = stats.pairwise_summary([None, None])
        self.assertEqual(summary["total"], 0)
        self.assertIsNone(summary["win_rate_a"])
        self.assertIsNone(summary["decisive_win_rate_a"])

    def test_pairwise_all_ties(self):
        summary = stats.pairwise_summary(["tie", "tie"])
        self.assertEqual(summary["tie_rate"], 1.0)
        self.assertIsNone(summary["decisive_win_rate_a"])


class TestAgreement(unittest.TestCase):
    def test_percent_agreement(self):
        pairs = [("A", "A"), ("B", "A"), ("tie", "tie"), ("A", "B")]
        self.assertEqual(stats.percent_agreement(pairs), 0.5)
        self.assertIsNone(stats.percent_agreement([]))

    def test_kappa_perfect_agreement(self):
        pairs = [("A", "A"), ("B", "B"), ("tie", "tie"), ("A", "A")]
        self.assertEqual(stats.cohens_kappa(pairs), 1.0)

    def test_kappa_chance_agreement_is_zero(self):
        # Both raters split 50/50 independently: observed 0.5, expected 0.5.
        pairs = [("A", "A"), ("A", "B"), ("B", "A"), ("B", "B")]
        self.assertEqual(stats.cohens_kappa(pairs), 0.0)

    def test_kappa_known_value(self):
        # Classic textbook-style table: 20 items, agreement on 15.
        # Rater 1: 12x A, 8x B. Rater 2: 11x A, 9x B.
        # observed = 15/20 = 0.75
        # expected = (12/20)(11/20) + (8/20)(9/20) = 0.33 + 0.18 = 0.51
        # kappa = (0.75 - 0.51) / (1 - 0.51) = 0.24 / 0.49 ~= 0.4898
        pairs = (
            [("A", "A")] * 9
            + [("A", "B")] * 3
            + [("B", "A")] * 2
            + [("B", "B")] * 6
        )
        self.assertAlmostEqual(stats.cohens_kappa(pairs), 0.4898, places=4)

    def test_kappa_single_label_edge_case(self):
        # Both raters always say "A": expected agreement is 1.0, kappa is
        # undefined mathematically; the implementation reports 1.0.
        pairs = [("A", "A")] * 5
        self.assertEqual(stats.cohens_kappa(pairs), 1.0)
        self.assertEqual(stats.percent_agreement(pairs), 1.0)

    def test_kappa_worse_than_chance_is_negative(self):
        pairs = [("A", "B"), ("B", "A"), ("A", "B"), ("B", "A")]
        self.assertLess(stats.cohens_kappa(pairs), 0)

    def test_kappa_empty(self):
        self.assertIsNone(stats.cohens_kappa([]))

    def test_kappa_numeric_scores(self):
        pairs = [(5, 5), (4, 4), (3, 4), (5, 4), (2, 2)]
        summary = stats.agreement_summary(pairs)
        self.assertEqual(summary["pairs"], 5)
        self.assertEqual(summary["percent_agreement"], 0.6)
        self.assertIsNotNone(summary["cohens_kappa"])

    def test_mean_absolute_difference(self):
        self.assertEqual(
            stats.mean_absolute_difference([(5, 4), (3, 3), (1, 5)]),
            round((1 + 0 + 4) / 3, 4),
        )
        self.assertIsNone(stats.mean_absolute_difference([]))


class TestProgress(unittest.TestCase):
    def test_completion_progress(self):
        progress = stats.completion_progress(12, 5)
        self.assertEqual(progress["total_items"], 12)
        self.assertEqual(progress["evaluated_items"], 5)
        self.assertEqual(progress["remaining_items"], 7)
        self.assertEqual(progress["percent_complete"], 41.7)

    def test_completion_progress_no_items(self):
        progress = stats.completion_progress(0, 0)
        self.assertIsNone(progress["percent_complete"])
        self.assertEqual(progress["remaining_items"], 0)


if __name__ == "__main__":
    unittest.main()
