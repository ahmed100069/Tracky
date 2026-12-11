import unittest

from app.models import convert_weight, estimate_one_rep_max


class LiftMathTests(unittest.TestCase):
    def test_weight_conversion_is_reversible_with_rounding(self):
        pounds = convert_weight(100, "kg", "lbs")
        self.assertEqual(pounds, 220.46)
        self.assertEqual(convert_weight(pounds, "lbs", "kg"), 100.0)

    def test_same_unit_conversion_does_not_change_weight(self):
        self.assertEqual(convert_weight(72.5, "kg", "kg"), 72.5)

    def test_estimated_one_rep_max_handles_zero_reps(self):
        self.assertEqual(estimate_one_rep_max(80, 0), 80)
        self.assertEqual(estimate_one_rep_max(100, 10), 133.33)

    def test_unknown_unit_is_rejected(self):
        with self.assertRaises(ValueError):
            convert_weight(10, "stone", "kg")


if __name__ == "__main__":
    unittest.main()
