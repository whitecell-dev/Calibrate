"""Scoring golden vectors.

- p=0.8, o=1 -> Brier 0.04
- market p=0.6, o=1 -> baseline 0.16
- BSS 1 - 0.04/0.16 = 0.75
- constant p=0.5 on balanced outcomes -> Brier 0.25
- zero-market-baseline case does not divide by zero
"""

from __future__ import annotations

import unittest

from calibrate.scoring import brier, bss, brier_mean, calibration_buckets, market_baseline


class TestScoring(unittest.TestCase):
    def test_brier_single(self):
        self.assertAlmostEqual(brier(0.8, 1), 0.04)

    def test_market_baseline(self):
        self.assertAlmostEqual(market_baseline(0.6, 1), 0.16)

    def test_bss(self):
        self.assertAlmostEqual(bss(0.8, 1, 0.6), 1 - 0.04 / 0.16, places=6)
        self.assertAlmostEqual(bss(0.8, 1, 0.6), 0.75)

    def test_brier_constant_half_balanced(self):
        # constant p=0.5 on balanced outcomes -> Brier 0.25
        forecasts = [(0.5, 0), (0.5, 1)]
        self.assertAlmostEqual(brier_mean(forecasts), 0.25)

    def test_zero_market_baseline_guard(self):
        # market probability equals outcome -> baseline 0 -> BSS is undefined (None)
        self.assertIsNone(bss(0.8, 1, 1.0))
        self.assertIsNone(bss(0.2, 0, 0.0))
        # underlying Brier scores remain available
        self.assertAlmostEqual(brier(0.8, 1), 0.04)
        self.assertAlmostEqual(market_baseline(1.0, 1), 0.0)

    def test_calibration_buckets(self):
        forecasts = [(0.05, 0), (0.95, 1)]
        buckets = calibration_buckets(forecasts, n_buckets=10)
        self.assertEqual(len(buckets), 2)
        self.assertEqual(buckets[0]["count"], 1)
        self.assertEqual(buckets[0]["sample_label"], "n=1")
        self.assertEqual(buckets[1]["count"], 1)


if __name__ == "__main__":
    unittest.main()
