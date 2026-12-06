import unittest
from unittest.mock import patch

from dashboard.storage import deploy_storage, storage_html


class StorageTests(unittest.TestCase):
    def test_deploy_uses_only_fixed_manifest_and_operator_identity(self):
        with patch("dashboard.storage.subprocess.run") as run:
            deploy_storage()
        command = run.call_args.args[0]
        self.assertIn("--as=system:serviceaccount:kubeops-demo:kubeops-operator", command)
        self.assertEqual(command[-3:-1], ["create", "-f"])
        self.assertTrue(command[-1].endswith("stateful.yaml"))
        self.assertTrue(run.call_args.kwargs["check"])

    def test_empty_state_and_pending_claim_are_not_success(self):
        with patch("dashboard.main.read", return_value={"items": []}) as read:
            html = storage_html(read, "csrf")
        self.assertIn("No demo claims", html)
        with patch("dashboard.main.read", side_effect=[{"items": []}, {"items": [{"metadata": {"name": "<script>"}, "status": {"phase": "Pending"}, "spec": {}}]}]) as read:
            html = storage_html(read, "csrf")
        self.assertIn("Pending", html)
        self.assertIn("Unbound", html)
        self.assertIn("&lt;script&gt;", html)
        self.assertNotIn("<script>", html)
