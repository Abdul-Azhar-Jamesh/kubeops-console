"""Local read-only view of the Part 2 workload. Requires kubectl and kind-kubeops."""

import json
import subprocess
from datetime import datetime
from hmac import compare_digest
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlencode, urlsplit

from dashboard.actions import controls, csrf_token, mutate, release, rollback
from dashboard.auth import authorized, load_token
from dashboard.history import history_html, revisions
from dashboard.placement import deploy_agent, nodes_html, placement_action
from dashboard.storage import deploy_storage, storage_html
from dashboard.tasks import task_action, tasks_html

KUBECTL = [
    "kubectl", "--context", "kind-kubeops", "--namespace", "kubeops-demo",
    "--as=system:serviceaccount:kubeops-demo:kubeops-viewer", "--request-timeout=5s",
]


def read(*args):
    result = subprocess.run([*KUBECTL, "get", *args, "-o", "json"], capture_output=True, text=True, check=True, timeout=10)
    return json.loads(result.stdout)


class PodNotFound(Exception):
    pass


def pod_logs(name, task=False):
    pods = read("pods", "-l", "kubeops.task=health" if task else "app=kubeops-utility")["items"]
    if not any(p["metadata"]["name"] == name for p in pods):
        raise PodNotFound("Demo Pod not found")
    result = subprocess.run(
        [*KUBECTL, "logs", f"pod/{name}", "--container=checker" if task else "--container=utility", "--tail=200", "--limit-bytes=65536", "--timestamps=true"],
        capture_output=True, check=True, timeout=10,
    )
    return result.stdout[:65536].decode("utf-8", errors="replace")


def pod_summary(pod):
    status = pod.get("status") or {}
    conditions = status.get("conditions") or []
    readiness = next((c.get("status") for c in conditions if c.get("type") == "Ready"), "Unknown")
    containers = status.get("containerStatuses") or []
    issues = []
    if status.get("reason"):
        issues.append((status["reason"], status.get("message", "")))
    for container in [*(status.get("initContainerStatuses") or []), *containers]:
        state = container.get("state") or {}
        failure = state.get("waiting") or state.get("terminated") or {}
        if failure.get("reason") and failure["reason"] != "Completed":
            issues.append((f"{container['name']}: {failure['reason']}", failure.get("message", "")))
    if not issues:
        issues = [(c["reason"], c.get("message", "")) for c in conditions if c.get("status") == "False" and c.get("reason")]
    if pod["metadata"].get("deletionTimestamp"):
        readiness, issues = "False", [("Terminating", "Pod deletion has been requested.")]
    return {
        "name": pod["metadata"]["name"],
        "phase": status.get("phase", "Unknown"),
        "ready": {"True": "Yes", "False": "No"}.get(readiness, "Unknown"),
        "node": pod.get("spec", {}).get("nodeName", "Unscheduled"),
        "qos": status.get("qosClass") or "Unknown",
        "restarts": sum(c.get("restartCount", 0) for c in containers),
        "reason": "; ".join(reason for reason, _ in issues) or "No reported issue",
        "message": "\n".join(message for _, message in issues if message),
    }


def related_events(resources):
    names = {obj["metadata"]["uid"]: f"{kind}/{obj['metadata']['name']}"
             for kind, obj in resources if obj.get("metadata", {}).get("uid")}
    result = []
    for event in read("events")["items"]:
        reference = event.get("involvedObject") or event.get("regarding") or {}
        if reference.get("uid") not in names:
            continue
        series = event.get("series") or {}
        result.append({
            "object": names[reference["uid"]],
            "type": event.get("type", "Unknown"),
            "reason": event.get("reason", "Unknown"),
            "count": series.get("count") or event.get("count") or 1,
            "time": series.get("lastObservedTime") or event.get("lastTimestamp") or event.get("eventTime")
                    or event.get("metadata", {}).get("creationTimestamp") or "Unknown",
            "message": (event.get("message") or event.get("note") or "")[:2000],
        })

    def observed(event):
        try:
            return datetime.fromisoformat(event["time"]).timestamp()
        except (ValueError, OverflowError, OSError):
            return 0

    return sorted(result, key=observed, reverse=True)[:50]


def resource_rows(spec, source):
    rows = []
    for kind, containers in (("App", spec.get("containers") or []), ("Init", spec.get("initContainers") or [])):
        for container in containers:
            resources = container.get("resources") or {}
            requests = resources.get("requests") or {}
            limits = resources.get("limits") or {}
            rows.append({
                "source": source, "container": container.get("name", "Unknown"), "kind": kind,
                "cpu_request": requests.get("cpu", "Not set"), "cpu_limit": limits.get("cpu", "Not set"),
                "memory_request": requests.get("memory", "Not set"), "memory_limit": limits.get("memory", "Not set"),
            })
    return rows


def rollout_summary(deployment):
    status = deployment.get("status") or {}
    generation = deployment.get("metadata", {}).get("generation")
    observed = status.get("observedGeneration")
    return {
        "generation": generation if generation is not None else "Unknown",
        "observed": observed if observed is not None else "Unknown",
        "fresh": "Unknown" if generation is None or observed is None else ("Yes" if observed >= generation else "No"),
        "conditions": [{key: condition.get(key) or "Unknown" for key in (
            "type", "status", "reason", "message", "lastTransitionTime",
        )} for condition in status.get("conditions") or []],
    }


def service_summary(service):
    spec = service.get("spec") or {}
    return {
        "type": spec.get("type") or "Unknown",
        "selectors": ", ".join(f"{key}={value}" for key, value in sorted((spec.get("selector") or {}).items())) or "None",
        "ports": [{
            "name": port.get("name") or "Unnamed",
            "protocol": port.get("protocol") or "TCP",
            "port": port.get("port", "Unknown"),
            "target": port.get("targetPort", port.get("port", "Unknown")),
        } for port in spec.get("ports") or []],
    }


def endpoint_rows(service, slices):
    rows = []
    for item in slices:
        owners = item.get("metadata", {}).get("ownerReferences") or []
        uid = service.get("metadata", {}).get("uid")
        if not uid or not any(owner.get("uid") == uid and owner.get("kind") == "Service" for owner in owners):
            continue
        ports = ", ".join(f"{p.get('port') or 'Unresolved'}/{p.get('protocol', 'TCP')}" for p in item.get("ports") or []) or "None"
        for endpoint in item.get("endpoints") or []:
            conditions = endpoint.get("conditions") or {}
            rows.append({
                "slice": item["metadata"]["name"], "addresses": ", ".join(endpoint.get("addresses") or []),
                "family": item.get("addressType", "Unknown"), "ports": ports,
                **{key: {True: "Yes", False: "No"}.get(conditions.get(key), "Unknown")
                   for key in ("ready", "serving", "terminating")},
            })
    return rows


def snapshot():
    deployment = read("deployment", "kubeops-utility")
    pods = read("pods", "-l", "app=kubeops-utility")["items"]
    service = read("service", "kubeops-utility")
    return {
        "image": deployment["spec"]["template"]["spec"]["containers"][0]["image"],
        "desired": deployment["spec"].get("replicas", 1),
        "ready": deployment.get("status", {}).get("readyReplicas", 0),
        "rollout": rollout_summary(deployment),
        "service": service["spec"].get("clusterIP", "Pending"),
        "service_details": service_summary(service),
        "pods": [pod_summary(p) for p in pods],
        "events": related_events([("Deployment", deployment), ("Service", service), *[("Pod", p) for p in pods]]),
        "resources": resource_rows(deployment["spec"]["template"]["spec"], "Deployment template")
                     + [row for p in pods for row in resource_rows(p.get("spec") or {}, f"Pod/{p['metadata']['name']}")],
        "endpoints": endpoint_rows(service, read("endpointslices.discovery.k8s.io", "-l", "kubernetes.io/service-name=kubeops-utility")["items"]),
    }


def page(data=None, error=None, logs=None, history=None):
    rows = "" if data is None else "".join(
        "<tr>" + "".join(f"<td>{escape(str(p[key]))}</td>" for key in ("name", "phase", "ready", "node", "restarts", "reason"))
        + f'<td>{escape(str(p.get("qos", "Unknown")))}</td>'
        + f'<td><a href="/logs?{escape(urlencode({"pod": p["name"]}))}">Logs</a></td></tr>'
        + (f'<tr><td colspan="8"><pre>{escape(p["message"])}</pre></td></tr>' if p["message"] else "")
        for p in data["pods"]
    )
    if error:
        content = f'<p role="alert">{escape(error)}</p>'
    elif history is not None:
        content = history
    elif logs is not None:
        content = (
            f"<h2>Logs: {escape(logs[0])}</h2><p>Latest 200 lines, capped at 64 KiB. Current selected container only.</p>"
            f"<pre>{escape(logs[1]) if logs[1] else 'No log output available.'}</pre>"
        )
    else:
        endpoints = "".join(
            "<tr>" + "".join(f"<td>{escape(str(endpoint[key]))}</td>" for key in (
                "slice", "addresses", "family", "ports", "ready", "serving", "terminating",
            )) + "</tr>" for endpoint in data.get("endpoints", [])
        )
        service = data.get("service_details") or {}
        ports = "".join(
            "<tr>" + "".join(f"<td>{escape(str(port[key]))}</td>" for key in ("name", "protocol", "port", "target"))
            + "</tr>" for port in service.get("ports", [])
        )
        rollout = data.get("rollout") or {}
        conditions = "".join(
            "<tr>" + "".join(f"<td>{escape(str(condition[key]))}</td>" for key in (
                "type", "status", "reason", "message", "lastTransitionTime",
            )) + "</tr>" for condition in rollout.get("conditions", [])
        )
        budgets = "".join(
            "<tr>" + "".join(f"<td>{escape(str(row[key]))}</td>" for key in (
                "source", "container", "kind", "cpu_request", "cpu_limit", "memory_request", "memory_limit",
            )) + "</tr>" for row in data.get("resources", [])
        )
        event_rows = "".join(
            "<tr>" + "".join(f"<td>{escape(str(event[key]))}</td>" for key in ("type", "object", "reason", "count", "time", "message"))
            + "</tr>" for event in data.get("events", [])
        )
        content = (
            f"<p>Image: {escape(data['image'])}</p><p>Ready replicas: {data['ready']} / {data['desired']}</p>"
            f"<p>ClusterIP: {escape(data['service'])}</p>"
            '<h2>Service ports and selectors</h2>'
            f"<p>Type: {escape(str(service.get('type', 'Unknown')))}; selectors: {escape(str(service.get('selectors', 'None')))}.</p>"
            '<p>Configuration only: matching selectors do not prove endpoint readiness or connectivity.</p>'
            '<table><thead><tr><th>Name</th><th>Protocol</th><th>Service port</th><th>Target port</th></tr></thead>'
            f"<tbody>{ports or '<tr><td colspan=4>No Service ports returned.</td></tr>'}</tbody></table>"
            '<h2>Service endpoints</h2><p>Reported EndpointSlice conditions, not a connectivity test. Missing conditions show Unknown.</p>'
            '<table><thead><tr><th>Slice</th><th>Addresses</th><th>Family</th><th>Ports</th><th>Ready</th><th>Serving</th><th>Terminating</th></tr></thead>'
            f"<tbody>{endpoints or '<tr><td colspan=7>No endpoints reported for the current Service.</td></tr>'}</tbody></table>"
            '<h2>Deployment rollout conditions</h2>'
            f"<p>Generation: {escape(str(rollout.get('generation', 'Unknown')))}; "
            f"observed: {escape(str(rollout.get('observed', 'Unknown')))}; "
            f"controller observed current generation: {escape(str(rollout.get('fresh', 'Unknown')))}.</p>"
            '<p>Reported conditions may describe an older generation. Progressing=True alone does not mean rollout complete.</p>'
            '<table><thead><tr><th>Condition</th><th>Status</th><th>Reason</th><th>Message</th><th>Last transition</th></tr></thead>'
            f"<tbody>{conditions or '<tr><td colspan=5>No rollout conditions reported.</td></tr>'}</tbody></table>"
            '<table><thead><tr><th>Pod</th><th>Phase</th><th>Ready</th><th>Node</th><th>Restarts</th><th>Reason</th><th>QoS</th><th>Logs</th></tr></thead>'
            f"<tbody>{rows or '<tr><td colspan=8>No Pods yet.</td></tr>'}</tbody></table>"
            '<h2>Resource requests and limits</h2><p>Per-container configured budgets, not live usage or Pod totals. '
            'Template and actual Pod values are shown separately; Not set means no value was returned.</p>'
            '<table><thead><tr><th>Source</th><th>Container</th><th>Kind</th><th>CPU request</th><th>CPU limit</th>'
            '<th>Memory request</th><th>Memory limit</th></tr></thead>'
            f"<tbody>{budgets or '<tr><td colspan=7>No container resource configuration returned.</td></tr>'}</tbody></table>"
            '<h2>Related events</h2><p>Latest 50 retained events for the current demo objects; messages capped at 2,000 characters.</p>'
            '<table><thead><tr><th>Type</th><th>Object</th><th>Reason</th><th>Count</th><th>Last observed</th><th>Message</th></tr></thead>'
            f"<tbody>{event_rows or '<tr><td colspan=6>No related events retained.</td></tr>'}</tbody></table>"
        )
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>KubeOps Console</title><style>
body{{font:16px system-ui;margin:3rem auto;padding:0 1rem;max-width:1000px;background:#f5f7fb;color:#18263a}}
main{{background:white;padding:2rem;border:1px solid #dce2ec;border-radius:12px;overflow-x:auto}}
table{{border-collapse:collapse;width:100%}}th,td{{padding:.7rem;text-align:left;border-bottom:1px solid #dce2ec}}
a{{color:#1753ad}}p{{line-height:1.6}}pre{{white-space:pre-wrap;overflow-wrap:anywhere}}
nav{{display:flex;flex-wrap:wrap;gap:1rem;margin:1rem 0}}button,input,select{{font:inherit;padding:.45rem;margin:.25rem}}
:focus-visible{{outline:3px solid #1753ad;outline-offset:3px}}form{{margin:1rem 0}}th{{background:#eef2f8}}
@media(max-width:600px){{body{{margin:1rem auto}}main{{padding:1rem}}}}
</style></head><body><main><h1>KubeOps Console</h1>
<p>Local operator console · kind-kubeops / kubeops-demo / kubeops-utility</p>
<nav aria-label="Console pages"><a href="/">Refresh workload</a><a href="/history">Release history</a><a href="/tasks">Tasks</a><a href="/storage">Storage</a><a href="/nodes">Nodes</a></nav>{content}
<p>This is a point-in-time snapshot. Refresh to see changes.</p></main></body></html>"""


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        self.connection.settimeout(5)
        try:
            if self.headers.get("Transfer-Encoding") is not None or len(self.headers.get_all("Content-Length") or []) != 1:
                raise ValueError("Ambiguous request framing")
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 4096:
                raise ValueError("Invalid body size")
            raw_body = self.rfile.read(length)
            if len(raw_body) != length:
                raise ValueError("Incomplete body")
        except (ValueError, OSError):
            self.send_error(400, "Invalid or incomplete request body")
            return
        token = getattr(self.server, "operator_token", None)
        host = self.headers.get("Host")
        if host not in {"127.0.0.1:8000", "localhost:8000"} or self.headers.get("Origin") != f"http://{host}":
            self.send_error(403, "Same-origin requests required")
            return
        if not authorized(self.headers.get("Authorization"), token):
            self.send_error(401)
            return
        if self.path != "/actions":
            self.send_error(404)
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 4096 or self.headers.get("Content-Type") != "application/x-www-form-urlencoded":
                raise ValueError("Invalid form")
            fields = parse_qs(raw_body.decode(), strict_parsing=True, keep_blank_values=True, max_num_fields=4)
            expected = {"csrf", "action", "image", "message"} if fields.get("action") == ["release"] else {"csrf", "action", "replicas"}
            if fields.get("action", [""])[0] in {"task-run", "task-schedule", "task-suspend", "task-resume"}:
                expected = {"csrf", "action", "schedule"}
            if fields.get("action") == ["placement"]:
                expected = {"csrf", "action", "pool"}
            if fields.get("action") in (["storage-deploy"], ["agent-deploy"]):
                expected = {"csrf", "action"}
            if fields.get("action") == ["rollback"]:
                expected = {"csrf", "action", "revision"}
            if set(fields) != expected or any(len(v) != 1 for v in fields.values()):
                raise ValueError("Invalid fields")
            if not compare_digest(fields["csrf"][0].encode(), csrf_token(token).encode()):
                self.send_error(403, "Invalid CSRF token")
                return
            if fields["action"][0] == "placement":
                placement_action(fields["pool"][0])
            elif fields["action"][0] == "agent-deploy":
                deploy_agent()
            elif fields["action"][0] == "storage-deploy":
                deploy_storage()
            elif fields["action"][0].startswith("task-"):
                task_action(fields["action"][0], fields["schedule"][0])
            elif fields["action"][0] == "rollback":
                rollback(int(fields["revision"][0]))
            elif fields["action"][0] == "release":
                release(fields["image"][0], fields["message"][0])
            else:
                mutate(fields["action"][0], int(fields["replicas"][0]))
        except (ValueError, UnicodeError):
            self.send_error(400, "Invalid action, replica count, image, or message")
            return
        except (OSError, subprocess.SubprocessError):
            self.send_error(409, "Action failed. Check cluster access and workload state; concurrent changes require a fresh retry.")
            return
        self.send_response(303)
        self.send_header("Location", "/")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self):
        if self.headers.get("Host") not in {"127.0.0.1:8000", "localhost:8000"}:
            self.send_error(403, "Localhost access only")
            return
        token = getattr(self.server, "operator_token", None)
        if token is None:
            self.send_error(503, "Operator authentication is not configured")
            return
        if not authorized(self.headers.get("Authorization"), token):
            self.send_response(401)
            self.send_header("WWW-Authenticate", 'Basic realm="KubeOps Console", charset="UTF-8"')
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        try:
            route = urlsplit(self.path)
        except ValueError:
            self.send_error(400, "Invalid request path")
            return
        if route.path not in {"/", "/logs", "/history", "/tasks", "/tasklogs", "/storage", "/nodes"}:
            self.send_error(404)
            return
        try:
            if route.path == "/nodes":
                body = page(history=nodes_html(read, csrf_token(token))).encode()
            elif route.path == "/storage":
                body = page(history=storage_html(read, csrf_token(token))).encode()
            elif route.path == "/tasks":
                body = page(history=tasks_html(read, csrf_token(token))).encode()
            elif route.path == "/history":
                deployment = read("deployment", "kubeops-utility")
                items = revisions(deployment, read("replicasets", "-l", "app=kubeops-utility")["items"])
                body = page(history=history_html(items, csrf_token(token))).encode()
            elif route.path in {"/logs", "/tasklogs"}:
                try:
                    query = parse_qs(route.query, keep_blank_values=True, strict_parsing=True, max_num_fields=1)
                except ValueError:
                    self.send_error(400, "Specify one demo Pod")
                    return
                if set(query) != {"pod"} or len(query["pod"]) != 1 or not query["pod"][0]:
                    self.send_error(400, "Specify one demo Pod")
                    return
                name = query["pod"][0]
                body = page(logs=(name, pod_logs(name, task=True) if route.path == "/tasklogs" else pod_logs(name))).encode()
            else:
                body = page(snapshot()).encode()
            status = 200
        except PodNotFound:
            body, status = page(error="Demo Pod not found. Refresh the workload and select a current Pod.").encode(), 404
        except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
            message = "Cannot read Pod logs. The container may not have started or the Pod may have been replaced." if route.path == "/logs" else (
                "Cannot read the demo workload. Check kubectl, the kind-kubeops context, and apply -k k8s."
            )
            body = page(error=message).encode()
            status = 503
        if route.path == "/":
            body = body.replace(b"</main>", controls(token).encode() + b"</main>")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    token = load_token()
    with ThreadingHTTPServer(("127.0.0.1", 8000), Handler) as server:
        server.operator_token = token
        print("KubeOps Console: http://127.0.0.1:8000", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
