"""Approved pool placement and an unprivileged diagnostic DaemonSet."""

import json
import subprocess
from html import escape
from pathlib import Path

from dashboard.actions import OPERATOR


def placement_patch(pool):
    if pool not in {"any", "general", "batch"}:
        raise ValueError("Unknown pool")
    affinity = None if pool == "any" else {"nodeAffinity": {"requiredDuringSchedulingIgnoredDuringExecution": {
        "nodeSelectorTerms": [{"matchExpressions": [{"key": "kubeops.example/pool", "operator": "In", "values": [pool]}]}],
    }}}
    tolerations = [{"key": "kubeops.example/pool", "operator": "Equal", "value": "batch", "effect": "NoSchedule"}] if pool == "batch" else []
    return {"spec": {"template": {"spec": {"affinity": affinity, "tolerations": tolerations}}}}


def placement_action(pool):
    body = placement_patch(pool)
    result = subprocess.run([*OPERATOR, "get", "deployment/kubeops-utility", "-o", "json"],
                            capture_output=True, text=True, check=True, timeout=15)
    body["metadata"] = {"resourceVersion": json.loads(result.stdout)["metadata"]["resourceVersion"]}
    subprocess.run([*OPERATOR, "patch", "deployment/kubeops-utility", "--type=merge", "-p", json.dumps(body)],
                   capture_output=True, check=True, timeout=15)


def deploy_agent():
    manifest = Path(__file__).resolve().parents[1] / "k8s" / "diagnostics.json"
    subprocess.run([*OPERATOR, "create", "-f", str(manifest)], capture_output=True, check=True, timeout=15)


def nodes_html(read, csrf):
    nodes = read("nodes")["items"]
    agents = read("daemonsets", "-l", "app=kubeops-diagnostics")["items"]
    rows = "".join("<tr>" + "".join(f"<td>{escape(str(value))}</td>" for value in (
        n["metadata"]["name"], n["metadata"].get("labels", {}).get("kubeops.example/pool", "Unassigned"),
        next((c["status"] for c in n.get("status", {}).get("conditions", []) if c["type"] == "Ready"), "Unknown"),
        n.get("spec", {}).get("taints", []),
    )) + "</tr>" for n in nodes)
    status = "".join(f"<p>Agents ready: {a.get('status', {}).get('numberReady', 0)} / {a.get('status', {}).get('desiredNumberScheduled', 0)}</p>" for a in agents)
    return f'''<h2>Nodes and placement</h2><table><tr><th>Node</th><th>Pool</th><th>Ready</th><th>Taints</th></tr>{rows}</table>
<form method="post" action="/actions"><input type="hidden" name="csrf" value="{csrf}"><input type="hidden" name="action" value="placement">
<select name="pool"><option>any</option><option>general</option><option>batch</option></select><button>Place demo workload</button></form>
<form method="post" action="/actions"><input type="hidden" name="csrf" value="{csrf}"><button name="action" value="agent-deploy">Deploy identity agents</button></form>
{status or '<p>No diagnostic agents.</p>'}<p>Agents report their own Pod/node identity; no host mounts or privileged access. Placement replaces the demo affinity/tolerations preset. Missing pools can leave Pods Pending.</p>'''
