import unittest
from datetime import date

import numpy as np

from my_farm_advisor_metrics import cumulative_gdd_after_frost, last_spring_frost, max_rolling_window


class StorylineMetricsTests(unittest.TestCase):
    def test_last_spring_frost_uses_latest_spring_day_at_or_below_threshold(self):
        dates = [date(2023, 3, 20), date(2023, 4, 2), date(2023, 4, 20), date(2023, 7, 1)]
        tmin = np.array([-3.0, -0.5, 1.0, 3.0])
        self.assertEqual(last_spring_frost(dates, tmin, threshold_c=0.0, cutoff_month=6), date(2023, 4, 2))

    def test_cumulative_gdd_starts_after_last_spring_frost(self):
        dates = [date(2023, 4, 1), date(2023, 4, 2), date(2023, 4, 3)]
        tmax = np.array([18.0, 20.0, 22.0])
        tmin = np.array([8.0, 10.0, 12.0])
        cumulative = cumulative_gdd_after_frost(dates, tmax, tmin, date(2023, 4, 2), base_c=10.0)
        self.assertTrue(np.allclose(cumulative, [0.0, 0.0, 7.0]))

    def test_max_rolling_window_returns_seven_day_peak_and_dates(self):
        dates = [date(2023, 1, i) for i in range(1, 11)]
        values = np.array([1.0, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 1.0, 1.0, 1.0])
        total, start, end = max_rolling_window(dates, values, window_days=7)
        self.assertEqual(total, 22.0)
        self.assertEqual(start, date(2023, 1, 1))
        self.assertEqual(end, date(2023, 1, 7))



if __name__ == "__main__":
    unittest.main()
