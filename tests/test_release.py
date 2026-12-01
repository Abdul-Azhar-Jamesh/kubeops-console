import json
import unittest
from unittest.mock import patch

from dashboard.actions import release


class ReleaseTests(unittest.TestCase):
    def test_invalid_images_and_messages_never_call_cluster(self):
        for image, message in [("attacker:v1", "hello"), ("kubeops-utility:v2", ""), ("kubeops-utility:v1", "x" * 257)]:
            with self.subTest(image=image), patch("dashboard.actions.subprocess.run") as run:
                with self.assertRaises(ValueError):
                    release(image, message)
                run.assert_not_called()

    def test_atomic_template_patch_is_named_and_version_guarded(self):
        with patch("dashboard.actions.subprocess.run") as run:
            run.return_value.stdout = json.dumps({"metadata": {"resourceVersion": "42"}})
            release("kubeops-utility:v2", "new message")
        command = run.call_args.args[0]
        payload = json.loads(command[-1])
        self.assertIn("deployment/kubeops-utility", command)
        self.assertIn("--type=strategic", command)
        self.assertEqual(payload["metadata"]["resourceVersion"], "42")
        container = payload["spec"]["template"]["spec"]["containers"][0]
        self.assertEqual(container["name"], "utility")
        self.assertEqual(container["image"], "kubeops-utility:v2")
        self.assertEqual(container["env"], [{"name": "MESSAGE", "value": "new message"}])
