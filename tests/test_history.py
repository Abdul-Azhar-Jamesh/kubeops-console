import unittest
from unittest.mock import patch

from dashboard.actions import rollback
from dashboard.history import history_html, revisions


class HistoryTests(unittest.TestCase):
    def test_filters_replaced_deployments_and_orders_revisions(self):
        def item(uid, revision):
            return {"metadata": {"ownerReferences": [{"uid": uid, "kind": "Deployment", "controller": True}],
                                 "annotations": {"deployment.kubernetes.io/revision": revision}}}
        result = revisions({"metadata": {"uid": "current"}}, [item("old", "8"), item("current", "1"), item("current", "2"), item("current", "bad")])
        self.assertEqual([r["revision"] for r in result], [2, 1])

    def test_history_escapes_configuration(self):
        html = history_html([{"revision": 1, "image": "<script>", "message": "<img>"}], "csrf")
        self.assertIn("&lt;script&gt;", html)
        self.assertNotIn("<img>", html)

    def test_invalid_revision_does_not_contact_cluster(self):
        with patch("dashboard.actions.subprocess.run") as run:
            with self.assertRaises(ValueError):
                rollback(0)
            run.assert_not_called()
