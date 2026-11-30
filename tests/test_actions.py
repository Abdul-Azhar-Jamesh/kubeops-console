import unittest
from unittest.mock import patch

from dashboard.actions import OPERATOR, csrf_token, mutate


class ActionTests(unittest.TestCase):
    def test_invalid_mutations_never_call_kubernetes(self):
        for action, replicas in [("delete", 1), ("scale", 0), ("scale", 4), ("scale", True)]:
            with self.subTest(action=action, replicas=replicas), patch("dashboard.actions.subprocess.run") as run:
                with self.assertRaises(ValueError):
                    mutate(action, replicas)
                run.assert_not_called()

    def test_scale_is_named_and_uses_only_scale_subresource(self):
        with patch("dashboard.actions.subprocess.run") as run:
            mutate("scale", 2)
        command = run.call_args.args[0]
        self.assertEqual(command[:len(OPERATOR)], OPERATOR)
        self.assertIn("deployment/kubeops-utility", command)
        self.assertIn("--subresource=scale", command)

    def test_csrf_is_secret_bound(self):
        self.assertNotEqual(csrf_token("one"), csrf_token("two"))
        self.assertEqual(len(csrf_token("one")), 64)
