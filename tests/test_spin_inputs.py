"""Guard the spin estimator against invalid sensor data."""

import unittest

from openflight.spin_estimate import calculated_spin_rpm


class SpinInputs(unittest.TestCase):
    def test_invalid_readings(self):
        for value in (float("nan"), float("inf"), -float("inf"), None):
            with self.subTest(value=value):
                self.assertIsNone(calculated_spin_rpm(value, 20))
                self.assertIsNone(calculated_spin_rpm(120, value))

    def test_reference_shot(self):
        self.assertAlmostEqual(calculated_spin_rpm(134.38, 22.33), 7152.24412, places=4)
