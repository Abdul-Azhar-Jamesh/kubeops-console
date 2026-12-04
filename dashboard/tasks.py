"""Fixed, bounded health-check Jobs and CronJobs."""

import json
import subprocess
from html import escape
from urllib.parse import urlencode

from dashboard.actions import OPERATOR

LABELS = {"kubeops.task": "health"}


def job_spec():
    code = """import urllib.request
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs): return None
with urllib.request.build_opener(NoRedirect).open('http://kubeops-utility:8080/health/ready', timeout=10) as response:
    assert response.status == 200
    print('Demo health check passed', flush=True)
"""
    return {"backoffLimit": 1, "activeDeadlineSeconds": 60, "ttlSecondsAfterFinished": 600,
            "template": {"metadata": {"labels": LABELS}, "spec": {
                "restartPolicy": "Never", "automountServiceAccountToken": False,
                "securityContext": {"runAsNonRoot": True, "runAsUser": 10001, "seccompProfile": {"type": "RuntimeDefault"}},
                "containers": [{"name": "checker", "image": "kubeops-utility:v1", "imagePullPolicy": "IfNotPresent",
                                "command": ["python", "-c", code],
                                "resources": {"requests": {"cpu": "50m", "memory": "32Mi"}, "limits": {"cpu": "250m", "memory": "64Mi"}},
                                "securityContext": {"allowPrivilegeEscalation": False, "readOnlyRootFilesystem": True,
                                                    "capabilities": {"drop": ["ALL"]}}}],
            }}}


def task_resource(action, schedule):
    if action == "task-run" and schedule == "none":
        return {"apiVersion": "batch/v1", "kind": "Job", "metadata": {
            "generateName": "kubeops-health-", "namespace": "kubeops-demo", "labels": LABELS}, "spec": job_spec()}
    if action != "task-schedule" or schedule not in {"*/5 * * * *", "0 * * * *"}:
        raise ValueError("Unsupported health-check action or schedule")
    return {"apiVersion": "batch/v1", "kind": "CronJob", "metadata": {
        "name": "kubeops-health", "namespace": "kubeops-demo", "labels": LABELS}, "spec": {
            "schedule": schedule, "timeZone": "Etc/UTC", "concurrencyPolicy": "Forbid", "startingDeadlineSeconds": 60,
            "successfulJobsHistoryLimit": 2, "failedJobsHistoryLimit": 2, "jobTemplate": {"spec": job_spec()},
        }}


def task_action(action, schedule):
    if action in {"task-suspend", "task-resume"}:
        if schedule != "none":
            raise ValueError("Unexpected schedule")
        result = subprocess.run([*OPERATOR, "get", "cronjob/kubeops-health", "-o", "json"],
                                capture_output=True, text=True, check=True, timeout=15)
        current = json.loads(result.stdout)
        if current["metadata"].get("labels", {}).get("kubeops.task") != "health":
            raise ValueError("Unmanaged schedule")
        body = {"metadata": {"resourceVersion": current["metadata"]["resourceVersion"]}, "spec": {"suspend": action == "task-suspend"}}
        subprocess.run([*OPERATOR, "patch", "cronjob/kubeops-health", "--type=merge", "-p", json.dumps(body)],
                       capture_output=True, check=True, timeout=15)
    else:
        resource = task_resource(action, schedule)
        subprocess.run([*OPERATOR, "create", "-f", "-"], input=json.dumps(resource), text=True,
                       capture_output=True, check=True, timeout=15)


def tasks_html(read, csrf):
    jobs = read("jobs", "-l", "kubeops.task=health")["items"]
    schedules = read("cronjobs", "-l", "kubeops.task=health")["items"]
    pods = read("pods", "-l", "kubeops.task=health")["items"]
    rows = "".join(f"<tr><td>{escape(j['metadata']['name'])}</td><td>{escape(str(j.get('status', {})))}</td></tr>" for j in jobs[-20:])
    cron = "".join(f"<p>{escape(c['metadata']['name'])}: {escape(c['spec']['schedule'])} UTC; suspended: {c['spec'].get('suspend', False)}</p>" for c in schedules)
    links = "".join(f'<p><a href="/tasklogs?{escape(urlencode({"pod": p["metadata"]["name"]}))}">{escape(p["metadata"]["name"])} logs</a></p>' for p in pods[-20:])
    return f'''<h2>Health-check tasks</h2><p>Fixed internal readiness endpoint only. Job status is reported by Kubernetes.</p>
<form method="post" action="/actions"><input type="hidden" name="csrf" value="{csrf}"><input type="hidden" name="schedule" value="none">
<button name="action" value="task-run">Run once</button><button name="action" value="task-suspend">Suspend schedule</button><button name="action" value="task-resume">Resume schedule</button></form>
<form method="post" action="/actions"><input type="hidden" name="csrf" value="{csrf}"><input type="hidden" name="action" value="task-schedule">
<select name="schedule"><option value="*/5 * * * *">Every five minutes</option><option value="0 * * * *">Hourly</option></select><button>Create schedule</button></form>
{cron or '<p>No schedule.</p>'}<table>{rows or '<tr><td>No retained Jobs.</td></tr>'}</table>{links}'''
