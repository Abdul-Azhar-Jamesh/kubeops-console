import json
import unittest
from unittest.mock import patch

from dashboard.tasks import task_action, task_resource


class TaskTests(unittest.TestCase):
    def test_fixed_job_is_bounded_and_unprivileged(self):
        job = task_resource("task-run", "none")
        self.assertEqual(job["spec"]["activeDeadlineSeconds"], 60)
        self.assertEqual(job["spec"]["backoffLimit"], 1)
        pod = job["spec"]["template"]["spec"]
        self.assertFalse(pod["automountServiceAccountToken"])
        self.assertEqual(pod["containers"][0]["image"], "kubeops-utility:v1")
        self.assertIn("http://kubeops-utility:8080/health/ready", pod["containers"][0]["command"][-1])

    def test_schedule_presets_and_concurrency(self):
        resource = task_resource("task-schedule", "*/5 * * * *")
        self.assertEqual(resource["spec"]["timeZone"], "Etc/UTC")
        self.assertEqual(resource["spec"]["concurrencyPolicy"], "Forbid")
        for action, schedule in [("task-schedule", "* * * * *"), ("exec", "none"), ("task-run", "hourly")]:
            with self.subTest(action=action), self.assertRaises(ValueError):
                task_resource(action, schedule)

    def test_unmanaged_schedule_cannot_be_patched(self):
        with patch("dashboard.tasks.subprocess.run") as run:
            run.return_value.stdout = json.dumps({"metadata": {"labels": {}}})
            with self.assertRaises(ValueError):
                task_action("task-suspend", "none")
            self.assertEqual(run.call_count, 1)

    def test_resume_is_named_and_version_guarded(self):
        with patch("dashboard.tasks.subprocess.run") as run:
            run.return_value.stdout = json.dumps({"metadata": {"labels": {"kubeops.task": "health"}, "resourceVersion": "3"}})
            task_action("task-resume", "none")
        command = run.call_args.args[0]
        self.assertIn("cronjob/kubeops-health", command)
        self.assertEqual(json.loads(command[-1]), {"metadata": {"resourceVersion": "3"}, "spec": {"suspend": False}})
