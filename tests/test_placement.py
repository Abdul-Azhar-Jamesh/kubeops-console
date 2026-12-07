import unittest

from dashboard.placement import placement_patch


class PlacementTests(unittest.TestCase):
    def test_batch_requires_pool_and_tolerates_its_taint(self):
        spec = placement_patch("batch")["spec"]["template"]["spec"]
        self.assertEqual(spec["tolerations"][0]["value"], "batch")
        terms = spec["affinity"]["nodeAffinity"]["requiredDuringSchedulingIgnoredDuringExecution"]["nodeSelectorTerms"]
        self.assertEqual(terms[0]["matchExpressions"][0]["values"], ["batch"])

    def test_reset_removes_managed_placement(self):
        spec = placement_patch("any")["spec"]["template"]["spec"]
        self.assertIsNone(spec["affinity"])
        self.assertEqual(spec["tolerations"], [])
        with self.assertRaises(ValueError):
            placement_patch("arbitrary-node")
