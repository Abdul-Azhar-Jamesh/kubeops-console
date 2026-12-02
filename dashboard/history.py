"""Retained, controller-owned Deployment release revisions."""

from html import escape


def revisions(deployment, replica_sets):
    uid = deployment.get("metadata", {}).get("uid")
    result = []
    for item in replica_sets:
        metadata = item.get("metadata") or {}
        if not uid or not any(o.get("uid") == uid and o.get("controller") is True and o.get("kind") == "Deployment"
                              for o in metadata.get("ownerReferences") or []):
            continue
        value = (metadata.get("annotations") or {}).get("deployment.kubernetes.io/revision", "")
        if not str(value).isdigit() or int(value) < 1:
            continue
        containers = item.get("spec", {}).get("template", {}).get("spec", {}).get("containers") or []
        container = next((c for c in containers if c.get("name") == "utility"), {})
        message = next((e.get("value") for e in container.get("env") or [] if e.get("name") == "MESSAGE"), None)
        result.append({"revision": int(value), "image": container.get("image", "Unknown"), "message": message})
    return sorted(result, key=lambda r: r["revision"], reverse=True)


def history_html(items, csrf):
    rows = "".join(
        f'<tr><td>{r["revision"]}</td><td>{escape(r["image"])}</td><td>{escape(str(r["message"]))}</td>'
        f'<td><form method="post" action="/actions"><input type="hidden" name="csrf" value="{csrf}">'
        f'<input type="hidden" name="action" value="rollback"><input type="hidden" name="revision" value="{r["revision"]}">'
        '<button>Restore image and message</button></form></td></tr>' for r in items
    )
    return '<h2>Release history</h2><p>Retained revisions of the current Deployment only. Restore changes image and MESSAGE, not replica counts or other settings.</p><table>' + (
        rows or '<tr><td>No retained revisions available.</td></tr>'
    ) + '</table>'
