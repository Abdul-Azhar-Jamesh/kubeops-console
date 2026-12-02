"""Bounded mutations of the fixed demo Deployment."""

import hashlib
import hmac
import json
import subprocess
from pathlib import Path

from dashboard.history import revisions

OPERATOR = ["kubectl", "--context", "kind-kubeops", "-n", "kubeops-demo",
            "--as=system:serviceaccount:kubeops-demo:kubeops-operator", "--request-timeout=5s"]


def csrf_token(token):
    return hmac.new(token.encode(), b"kubeops-actions", hashlib.sha256).hexdigest()


def release(image, message, expected_uid=None):
    if image not in {"kubeops-utility:v1", "kubeops-utility:v2"} or not isinstance(message, str) or not 1 <= len(message) <= 256:
        raise ValueError("Choose an approved image and a message of 1-256 characters")
    result = subprocess.run([*OPERATOR, "get", "deployment/kubeops-utility", "-o", "json"],
                            capture_output=True, text=True, check=True, timeout=15)
    current = json.loads(result.stdout)
    if expected_uid is not None and current["metadata"].get("uid") != expected_uid:
        raise ValueError("Deployment was replaced; refresh history")
    patch = {"metadata": {"resourceVersion": current["metadata"]["resourceVersion"]}, "spec": {"template": {"spec": {
        "containers": [{"name": "utility", "image": image, "env": [{"name": "MESSAGE", "value": message}]}],
    }}}}
    subprocess.run([*OPERATOR, "patch", "deployment/kubeops-utility", "--type=strategic", "-p", json.dumps(patch)],
                   capture_output=True, check=True, timeout=15)


def rollback(revision):
    if type(revision) is not int or revision < 1:
        raise ValueError("Invalid revision")
    def get(*args):
        result = subprocess.run([*OPERATOR, "get", *args, "-o", "json"], capture_output=True, text=True, check=True, timeout=15)
        return json.loads(result.stdout)
    deployment = get("deployment/kubeops-utility")
    items = revisions(deployment, get("replicasets", "-l", "app=kubeops-utility")["items"])
    matches = [item for item in items if item["revision"] == revision]
    if len(matches) != 1:
        raise ValueError("Revision missing or ambiguous; refresh history")
    release(matches[0]["image"], matches[0]["message"], expected_uid=deployment["metadata"]["uid"])


def mutate(action, replicas):
    if action not in {"deploy", "scale"} or type(replicas) is not int or not 1 <= replicas <= 3:
        raise ValueError("Choose deploy or scale and 1-3 replicas")
    if action == "scale":
        command = [*OPERATOR, "patch", "deployment/kubeops-utility", "--subresource=scale", "--type=merge",
                   "-p", json.dumps({"spec": {"replicas": replicas}})]
        subprocess.run(command, capture_output=True, check=True, timeout=15)
    else:
        manifest = Path(__file__).resolve().parents[1] / "k8s" / "deployment.yaml"
        result = subprocess.run([*OPERATOR, "create", "--dry-run=client", "-f", str(manifest), "-o", "json"],
                                capture_output=True, text=True, check=True, timeout=15)
        resource = json.loads(result.stdout)
        resource["metadata"]["namespace"] = "kubeops-demo"
        resource["spec"]["replicas"] = replicas
        subprocess.run([*OPERATOR, "create", "-f", "-"], input=json.dumps(resource), text=True,
                       capture_output=True, check=True, timeout=15)


def controls(token):
    csrf = csrf_token(token)
    return f'''<section><h2>Deployment controls</h2><p>Only kubeops-utility in kubeops-demo. Deploy creates a missing Deployment; it does not overwrite one.</p>
<form method="post" action="/actions"><input type="hidden" name="csrf" value="{csrf}">
<label>Replicas (1-3) <input type="number" name="replicas" min="1" max="3" value="1" required></label>
<button name="action" value="deploy">Deploy fixed template</button><button name="action" value="scale">Scale demo</button>
</form><h3>Update image and message</h3><form method="post" action="/actions">
<input type="hidden" name="csrf" value="{csrf}"><input type="hidden" name="action" value="release">
<label>Approved image <select name="image"><option>kubeops-utility:v1</option><option>kubeops-utility:v2</option></select></label>
<label>Message <input name="message" maxlength="256" value="hello from Kubernetes" required></label>
<button>Submit update</button></form></section>'''
