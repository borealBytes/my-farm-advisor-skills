from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from scoring import component_scores, soil_health_score


class SoilScoreTests(unittest.TestCase):
    def test_complete_score_is_bounded_and_explainable(self) -> None:
        soil = {
            "avg_om_pct": 3.0,
            "avg_ph": 6.5,
            "total_aws_inches": 3.0,
            "avg_cec": 15.0,
            "drainage_class": "Well drained",
        }
        score = soil_health_score(soil)
        self.assertIsNotNone(score)
        self.assertGreaterEqual(score, 0)
        self.assertLessEqual(score, 100)
        self.assertEqual(component_scores(soil)["ph"], 100)

    def test_missing_data_does_not_become_zero(self) -> None:
        self.assertIsNone(soil_health_score({}))
        partial = soil_health_score({"avg_ph": 6.5})
        self.assertEqual(partial, 100)

    def test_ph_distance_reduces_score(self) -> None:
        self.assertGreater(soil_health_score({"avg_ph": 6.5}), soil_health_score({"avg_ph": 5.0}))


if __name__ == "__main__":
    unittest.main()
