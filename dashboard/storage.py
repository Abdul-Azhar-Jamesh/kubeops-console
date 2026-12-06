"""Fixed persistent-file StatefulSet and namespace storage inspection."""

import subprocess
from html import escape
from pathlib import Path

from dashboard.actions import OPERATOR


def deploy_storage():
    manifest = Path(__file__).resolve().parents[1] / "k8s" / "storage" / "stateful.yaml"
    subprocess.run([*OPERATOR, "create", "-f", str(manifest)], capture_output=True, check=True, timeout=20)


def storage_html(read, csrf):
    workloads = read("statefulsets", "-l", "kubeops.storage=demo")["items"]
    claims = read("pvc", "-l", "kubeops.storage=demo")["items"]
    rows = "".join(
        "<tr>" + "".join(f"<td>{escape(str(value))}</td>" for value in (
            p["metadata"]["name"], p.get("status", {}).get("phase", "Unknown"),
            p.get("spec", {}).get("storageClassName", "Default/unspecified"),
            p.get("spec", {}).get("resources", {}).get("requests", {}).get("storage", "Unknown"),
            p.get("spec", {}).get("volumeName", "Unbound"),
        )) + "</tr>" for p in claims
    )
    states = "".join(f"<p>{escape(p['metadata']['name'])}: {p.get('status', {}).get('readyReplicas', 0)} ready.</p>" for p in workloads)
    return f'''<h2>Persistent storage</h2><p>Fixed single-replica file service, headless Service and 1Gi ReadWriteOnce claim.</p>
<form method="post" action="/actions"><input type="hidden" name="csrf" value="{csrf}"><button name="action" value="storage-deploy">Deploy storage demo</button></form>
{states or '<p>No stateful workload.</p>'}<table><tr><th>Claim</th><th>Phase</th><th>StorageClass</th><th>Requested</th><th>Volume</th></tr>
{rows or '<tr><td colspan=5>No demo claims.</td></tr>'}</table>
<p>Claims are retained when the StatefulSet is removed. No storage deletion action is provided. Local cluster deletion can still destroy data.</p>'''
