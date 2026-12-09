# KubeOps Console

A localhost Kubernetes operations console built with Python's standard library and kubectl. Inspect a dedicated kind cluster, deploy and scale a fixed workload, update approved images, restore retained releases, run health-check tasks, and explore persistent storage and node placement.

The 10-day completion plan is complete. This is a local single-operator demonstration; see [security scope](SECURITY.md), the [demo walkthrough](docs/DEMO.md), and [v0.1.0 release notes](docs/RELEASE.md).

## Current features

| Page | What it does |
| --- | --- |
| Workload | Readiness, rollout conditions, bounded logs, related events, resource budgets, Service and EndpointSlice inspection; fixed deployment, scaling from 1-3 replicas, approved image/message updates |
| Release history | Inspect retained ReplicaSet revisions and restore the approved image/message with concurrency checks |
| Tasks | Run a fixed internal health-check Job; create, suspend or resume a preset UTC CronJob |
| Storage | Create the fixed StatefulSet and inspect its persistent volume claim |
| Nodes | Inspect node pools and taints, select placement presets, and deploy unprivileged identity agents |

## Start the complete project

Prerequisites: Python 3.12+, Docker Desktop running Linux containers, kind 0.33.0, and kubectl compatible with the configured Kubernetes 1.36 cluster. The host kubeconfig must permit impersonation. Run from the repository root. Three kind nodes need available Docker memory and disk space.

For a **new, dedicated cluster**:

```powershell
kind create cluster --name kubeops --config k8s/kind-multinode.yaml --wait 3m
docker build -t kubeops-utility:v1 workloads/utility
docker build --build-arg APP_VERSION=v2 -t kubeops-utility:v2 workloads/utility
kind load docker-image kubeops-utility:v1 kubeops-utility:v2 --name kubeops
kubectl --context kind-kubeops apply -k k8s
kubectl --context kind-kubeops -n kubeops-demo rollout status deployment/kubeops-utility --timeout=90s
$env:KUBEOPS_OPERATOR_TOKEN = python -c "import secrets; print(secrets.token_urlsafe(32))"
python -m dashboard.main
```

Check each command succeeds before continuing. Open http://127.0.0.1:8000/, use username `operator`, and enter the generated token as the password. To view it locally, use `$env:KUBEOPS_OPERATOR_TOKEN` in the same PowerShell session before starting the server. Keep the token outside Git and URLs. Stop with Ctrl+C. A restart with a newly generated token revokes the old token.

For an existing kubeops cluster, skip cluster creation; verify its context and node pools first. Reapplying the base manifests resets the utility image/message/replica settings. It does not create the optional storage, tasks or agents: use their pages. Never delete an existing cluster merely to refresh the setup; this can destroy persistent data.

## Validation and troubleshooting

```powershell
python -m unittest discover -s tests -v
kubectl kustomize k8s
```

The 57 tests include real local HTTP requests with mocked cluster operations. GitHub Actions separately builds/runs the container and exercises deployment, scaling, releases, rollback, tasks, persistent data through Pod replacement, and placement/agents on a disposable three-node kind cluster. [View CI runs](https://github.com/Abdul-Azhar-Jamesh/kubeops-console/actions).

| Symptom | Check |
| --- | --- |
| Startup rejects the token | Set a random printable ASCII token of at least 32 characters in the same shell |
| 401 or browser login repeats | Use `operator` and the current token; old browser credentials may be cached |
| 403 on an action | Open the exact localhost URL directly; submit the current page's form |
| 503 workload page | Check Docker, `kind get clusters`, `kubectl --context kind-kubeops get nodes`, and reapply RBAC if needed |
| Action returns 409 | Inspect rollout/events; a resource may already exist or a concurrent edit may require refreshing |
| ImagePullBackOff | Build and load both approved images into this kind cluster |
| Pending after choosing a pool | Verify pool labels, batch taint/toleration and available resources on Nodes |
| Storage claim stays Pending | Inspect `kubectl --context kind-kubeops get storageclass` and claim events; dynamic provisioning is required |

## Development history

The numbered parts below describe what each increment introduced. Early descriptions of read-only behavior and permissions apply to that stage; the current console also has the bounded operator actions listed above.

## Part 1: HTTP workload service

This first release contains the small application the dashboard will eventually deploy and inspect. It reports its version, hostname, optional Pod/node identity, and a configurable message. It also exposes health endpoints.

Part 2 adds a local Kubernetes deployment for this service. Part 3 adds its first read-only dashboard view.

### Run with Python

Requires Python 3.12 or later. There are no third-party Python dependencies.

```powershell
python workloads/utility/main.py
```

Open http://127.0.0.1:8080/ to view the JSON response. Stop the service with Ctrl+C.

| Endpoint | Response |
| --- | --- |
| `/` | Workload version, identity, and message |
| `/health/live` | Process is responding |
| `/health/ready` | Service can handle requests; there are no external dependencies |
| Other paths | HTTP 404 |

Optional environment variables: `APP_VERSION`, `MESSAGE`, `POD_NAME`, and `NODE_NAME`. The Kubernetes manifest populates Pod/node identity through the Downward API; these values remain null when not supplied.

### Run with Docker

```powershell
docker build -t kubeops-utility:v1 workloads/utility
docker run --rm -p 127.0.0.1:8080:8080 -e MESSAGE="hello from Docker" kubeops-utility:v1
```

The container runs with a non-root user ID. The image uses the Python 3.12 slim tag so it can receive patch updates on rebuild; builds are not digest-pinned yet.

### Test

```powershell
python -m unittest discover -s tests -v
```

Tests start a real HTTP server on a temporary localhost port and verify metadata, environment settings, health responses, and unknown paths. GitHub Actions also builds the container image.

This uses Python's standard-library HTTP server as a small local demonstration workload. It is not intended as a public production HTTP server.

## Part 2: deploy to Kubernetes

Requires Docker Desktop running Linux containers, [kind 0.33.0](https://kind.sigs.k8s.io/docs/user/quick-start/), and kubectl. Run from the repository root. Use a dedicated disposable cluster named `kubeops`; these commands do not deploy to your normal cluster context.

```powershell
kind create cluster --name kubeops --config k8s/kind-multinode.yaml --wait 3m
docker build -t kubeops-utility:v1 workloads/utility
kind load docker-image kubeops-utility:v1 --name kubeops
kubectl --context kind-kubeops apply -k k8s
kubectl --context kind-kubeops -n kubeops-demo rollout status deployment/kubeops-utility --timeout=90s
kubectl --context kind-kubeops -n kubeops-demo port-forward service/kubeops-utility 8080:8080
```

Open http://127.0.0.1:8080/. The response now includes actual Pod and node names. Stop any previously running local service on port 8080 first.

The manifests create a dedicated namespace, a one-replica Deployment, and an internal ClusterIP Service. The workload has CPU/memory requests and limits, startup/readiness/liveness probes, a non-root identity, a read-only root filesystem, and no mounted Kubernetes API token. The namespace enforces the restricted Pod Security standard.

The Service is internal to the cluster; port-forward provides temporary localhost access. It is not a test of load balancing across replicas. For a check using actual cluster DNS and Service routing, open another terminal and run:

```powershell
python scripts/kubernetes_smoke.py
```

The script creates a temporary in-cluster probe, verifies the JSON response and health endpoints, scales the Deployment to two ready replicas, and restores it to one. Run it only against this disposable demo, without concurrent manual scaling. CI runs this check on a real kind cluster as well as the original HTTP tests and container check.

Inspect and scale manually:

```powershell
kubectl --context kind-kubeops -n kubeops-demo get pods,services
kubectl --context kind-kubeops -n kubeops-demo scale deployment/kubeops-utility --replicas=2
kubectl --context kind-kubeops -n kubeops-demo logs deployment/kubeops-utility
```

Remove the demo resources with `kubectl --context kind-kubeops delete -k k8s`. This deletes the dedicated `kubeops-demo` namespace and everything inside it, so keep that namespace exclusive to this demo. Remove the disposable cluster with `kind delete cluster --name kubeops` when finished.

## Part 3: read-only dashboard

After completing the Part 2 setup, apply the updated manifests and start the local dashboard:

```powershell
kubectl --context kind-kubeops apply -k k8s
$env:KUBEOPS_OPERATOR_TOKEN = python -c "import secrets; print(secrets.token_urlsafe(32))"
python -m dashboard.main
```

Open http://127.0.0.1:8000/. It shows the image, ready/desired replicas, Service IP, and each Pod's phase, node, and restart count. Refresh the page to update the snapshot. Missing cluster access produces a helpful error instead of a blank page.

This first view uses Python's standard library and kubectl, with no new Python dependencies. It binds only to localhost and accepts localhost Host headers. Cluster-provided text is HTML-escaped. It has no mutation endpoints, arbitrary commands, kubeconfig upload, or remote access option.

Every Kubernetes read impersonates `system:serviceaccount:kubeops-demo:kubeops-viewer`. Its Role permits listing Pods and reading only the named demo Deployment and Service. It cannot change workloads or read Secrets. The local kind administrator credentials must allow impersonating this identity; these credentials remain on the host, so this is not a credential-isolated production deployment. Do not expose this development server publicly.

CI checks the rendered page against a live cluster and verifies that the viewer cannot patch Deployments or read Secrets. Unit tests cover Pending Pods, escaped text, the restricted read command, and unavailable-cluster/Host handling.

## Part 4: Pod readiness and diagnostics

The dashboard now separates Pod phase from readiness: a `Running` Pod is not necessarily ready to serve traffic. The Ready column shows `Yes`, `No`, or `Unknown` from the Pod's Ready condition. Missing status is not treated as success.

The Reason column shows Kubernetes-reported scheduling and current container/init-container issues, such as `Unschedulable`, `ImagePullBackOff`, `CrashLoopBackOff`, or `OOMKilled`, with their messages below the row. Pods being deleted are marked `Terminating`. These are reported statuses, not an automatic root-cause diagnosis. A previous container failure is not displayed as a current failure after the container recovers; the restart count remains visible.

No permissions or dependencies were added. Messages remain HTML-escaped. Tests cover missing status, Running-but-unready Pods, image/crash/memory/init failures, scheduling failures, termination, recovered containers, and escaped messages. CI checks the expanded page on the existing live cluster.

## Part 5: bounded Pod logs

Click **Logs** beside a Pod to view its current `utility` container output. Each snapshot requests at most 200 lines and 65,536 bytes, with timestamps. Empty output and unavailable/replaced Pods have explicit messages. There is no live streaming or previous-container selection yet.

Apply the updated manifests before restarting the dashboard: `kubectl --context kind-kubeops apply -k k8s`. The viewer now has Pod get/list and Pod-log get permissions in the dedicated demo namespace. It still cannot change workloads, execute commands in containers, or read Secrets. Kubernetes RBAC grants namespace-wide Pod-log reads; the application narrows selection to Pods matching `app=kubeops-utility`. Keep this namespace exclusive to the demo.

The handler checks selection against the current demo Pod list before calling kubectl, uses a fixed container and limits, and displays output as escaped HTML. Logs are not saved by the dashboard. Logs can contain application data, so the dashboard remains localhost-only. Tests cover rejected selections, fixed limits, UTF-8 handling, escaped output, and unavailable logs; CI reads actual Pod logs using the viewer identity.

## Part 6: related Kubernetes events

The workload page now shows the latest 50 retained events for the current demo Deployment, Service, and Pods. Events are matched by resource UID, so unrelated objects and old objects with reused names are excluded. Each row includes type, object, reason, occurrence count, last-observed time, and a message capped at 2,000 characters. Messages are HTML-escaped.

Reapply the manifests before restarting the dashboard: `kubectl --context kind-kubeops apply -k k8s`. The viewer gains only namespace-scoped event-list permissions. Kubernetes RBAC does not restrict this list by object UID; filtering happens in the application. No event creation or workload mutation is available through the dashboard.

This is a snapshot of events Kubernetes still retains, not a durable audit history. Events for removed Pods and ReplicaSets are not included in this version. An empty state means no matching events were returned, not that the workload has never had a problem. The display is capped; the namespace event list is still fetched in full for this small demo.

## Part 7: resource requests and limits

The workload page now shows CPU and memory requests and limits per application/init container. Deployment template settings and actual Pod specifications have separate rows, so admission defaults and rollout differences are not hidden. Quantity strings such as `100m`, `0.5`, and `64Mi` are preserved as Kubernetes returns them; missing values show `Not set`, not zero.

These are configured per-container budgets, not measured consumption or aggregate Pod scheduling totals. No Metrics Server, new permissions, dependencies, or additional API reads are needed. All displayed values are HTML-escaped. Tests cover missing settings, multiple containers, init containers, quantity preservation, template/Pod differences, and escaped output. CI verifies the deployed demo's budgets in the rendered page.

## Part 8: Pod quality of service

The Pod table now displays the Kubernetes-reported `status.qosClass`: Guaranteed, Burstable, or BestEffort. Missing status shows Unknown. The dashboard does not infer a class from the Deployment template or treat it as a health rating. No extra API calls, permissions, or dependencies are required.

## Part 9: Deployment rollout conditions

The page now shows reported Deployment conditions, including status, reason, message, and transition time. Desired and observed generations are displayed separately, with Unknown for missing status. A stale controller observation is marked No; conditions are not interpreted as a guarantee of completed rollout. Messages are HTML-escaped. No permissions, dependencies, or API calls were added.

## Part 10: Service ports and selectors

The workload page now shows the Service type, sorted selectors, and each port with its protocol and numeric or named target. Missing selectors show None. These settings do not establish endpoint readiness or successful connectivity. No additional API reads, permissions, or dependencies were added.

## Part 11: Service endpoint inspection

Day 1 of the 10-day completion plan adds EndpointSlice addresses, address family, ports, and ready/serving/terminating conditions. Slices are selected by Service label and checked against the current Service owner UID. Missing conditions show Unknown; endpoint conditions do not prove network connectivity. Reapply `kubectl --context kind-kubeops apply -k k8s` for the new namespace-scoped EndpointSlice list permission.

## Part 12: local operator authentication

The dashboard now requires an explicitly configured random ASCII token of at least 32 characters. Startup fails if it is absent or too short. Set it as shown in the startup command above and save it outside Git. In the browser login prompt, enter username `operator` and your token as the password. View the generated value locally with `$env:KUBEOPS_OPERATOR_TOKEN`; never paste it into a URL or commit it. Browser Basic credentials may be cached until the browser session ends. Restarting with a new token revokes the old one.

Automated requests can use an Authorization Bearer header. Missing or invalid credentials receive 401 before any cluster read. Tokens are checked with constant-time comparison and never included in dashboard responses. This remains a localhost HTTP development server, not a public authentication service.

Reapply the manifests for the separate `kubeops-operator` service account. It has the viewer permissions plus get/patch on only `deployments/scale` for `kubeops-utility` in the demo namespace. It cannot read Secrets, exec into Pods, or patch the full Deployment. The dashboard still uses the viewer identity for reads; no mutation endpoint is enabled in this release. Host kubeconfig impersonation privileges remain a development prerequisite.

## Part 13: deployment and scaling controls 

The authenticated workload page now has a fixed-template Deploy action and a Scale action limited to 1-3 replicas. Both target only `kubeops-utility` in `kubeops-demo`. Deploy creates a missing Deployment using the repository template; it does not replace an existing object. Namespace, Service, identities and locally loaded image remain setup prerequisites. If the Deployment is absent, controls also appear on the unavailable-workload page.

Reapply `kubectl --context kind-kubeops apply -k k8s` to enable operator Deployment creation. RBAC can restrict scale patches to a name, but cannot restrict create by name: creation permission is namespace-wide, with the fixed template enforced by the application. Keep the demo namespace dedicated. Reads still use the viewer identity. No arbitrary manifests, images, names, deletes or container commands are accepted.

Mutations require authentication, an exact same-origin header, a secret-bound CSRF form token, a small form body, and validated inputs. Successful submission redirects to inspection; it does not claim the rollout has finished. Cluster failures return an explicit error without backend details.

## Part 14: approved releases and configuration 

The update form changes only the utility container image and its non-sensitive MESSAGE setting in one Deployment template patch. Images are limited to `kubeops-utility:v1` and `kubeops-utility:v2`; messages must contain 1-256 characters. Other environment entries, including Pod/node identity, are preserved by strategic merge. A resourceVersion guard rejects concurrent edits instead of silently overwriting them. The existing authenticated, same-origin, CSRF-protected action route is reused.

Build and load v2 before selecting it:

```powershell
docker build --build-arg APP_VERSION=v2 -t kubeops-utility:v2 workloads/utility
kind load docker-image kubeops-utility:v2 --name kubeops
kubectl --context kind-kubeops apply -k k8s
```

Operator RBAC now permits patching the named demo Deployment. Kubernetes RBAC cannot restrict individual patch fields: the image/message restrictions are application validation, not a field-level RBAC boundary. Configuration is stored in the versioned Pod template, not a separate ConfigMap or Secret. Submission does not guarantee a healthy rollout; inspect its conditions. Reapplying the base manifest resets the demo image/message to its defaults.

## Part 15: release history and rollback

The authenticated Release history page lists retained ReplicaSet revisions owned by the current Deployment UID. Restore validates the revision, approved image, and literal MESSAGE, then atomically updates those two supported fields with a Deployment UID/resourceVersion guard. Replica count, resource settings, and other fields are preserved. Missing or ambiguous revisions are rejected. Reapply the manifests for namespace-scoped ReplicaSet list access. History is subject to Kubernetes revision retention; it is not a permanent audit log. Existing same-origin, authentication and CSRF protections apply.

## Part 16: health-check Jobs and CronJobs

Tasks runs a fixed, non-redirecting check of the demo readiness endpoint, or creates the named kubeops-health CronJob (every five minutes or hourly, UTC). Suspend/resume affects future schedule execution, not existing Jobs. Creating an already-existing schedule returns a conflict. Status and bounded checker logs are available on the authenticated Tasks page.

Reapply the manifests for batch permissions. Job creation is namespace-wide in RBAC; fixed images, commands, destination and schedules are enforced by the application. Jobs have one retry, a 60-second deadline, and a 10-minute completion TTL. CronJobs use Forbid concurrency and retain two successful/failed Jobs. This is a local single-operator demo, not a general task platform; repeated manual submissions are not globally rate-limited. No arbitrary URLs or commands are accepted.

## Part 17: persistent stateful demo

Reapply the RBAC manifests, then open Storage and deploy the fixed single-replica persistent-file service. It creates a headless Service and StatefulSet with a 1Gi ReadWriteOnce volumeClaimTemplate using the cluster default StorageClass. The viewer shows claim binding, class, requested size and volume name. A default dynamic storage provisioner is required; a Pending claim does not indicate successful provisioning.

The demo initializes /data/value only when absent and serves it internally. It is a persistence demonstration, not a database. Claims are explicitly retained on StatefulSet deletion/scaling, and no dashboard delete action is provided. Deleting the namespace/cluster can still destroy local storage. Repeated Deploy returns a conflict; if creation partially fails, inspect both resources and repair with administrator kubectl rather than assuming atomicity. RBAC creation permissions are namespace-wide; the fixed template is enforced by application code.

Inspect with `kubectl --context kind-kubeops -n kubeops-demo get statefulsets,pvc`. Optional localhost access: `kubectl --context kind-kubeops -n kubeops-demo port-forward pod/kubeops-storage-0 8081:8080`. Do not use this demo for sensitive files or production data.

## Part 18: node pools and diagnostic agents

Nodes shows readiness, approved pool labels, taints, and diagnostic DaemonSet coverage. Placement choices are any, general, and batch. Required node affinity selects the pool; batch also adds its NoSchedule toleration. Any clears the managed affinity/tolerations. These fields replace any previous custom placement on the demo Deployment; they do not move nodes or bypass other scheduling constraints. Updates use a resourceVersion guard. No node mutation permission is granted.

The provided multi-node kind profile has one control-plane and two workers, labeled general/batch; batch is tainted. It is used for fresh setup and CI. Existing clusters are not automatically rebuilt: deleting a cluster can destroy the persistent demo data. Back up needed data before recreating a cluster. On a cluster without these pools, selecting one can leave the demo Pending.

Reapply the base manifests for read-only cluster-wide node listing and namespace DaemonSet permissions. Deploy agents from Nodes: the fixed non-root workload runs only on labeled worker pools, tolerates the batch taint, uses no host mounts/tokens/privileges, and reports its own Downward API identity. It is not a host monitoring agent. Repeated create returns a conflict. CI verifies batch placement, two ready agents, and placement reset.

## Part 19: HTTP regression checks and security review

Day 9 adds an HTTP journey from Basic authentication and CSRF form extraction to a successful action redirect, plus negative tests for duplicate fields, unexpected fields, foreign origins, invalid credentials and content types. Request framing now rejects Transfer-Encoding, duplicate Content-Length and incomplete bodies. Token configuration rejects control characters. These HTTP tests mock cluster operations; the existing CI workflow separately exercises real Kubernetes actions on disposable kind nodes.

Navigation now has a semantic label, wrapping links, keyboard focus indicators, consistent form controls and smaller-screen spacing. The page header describes the operator console accurately. See [SECURITY.md](SECURITY.md) for the reviewed trust boundary and remaining limitations. No interactive browser accessibility audit was performed.

## Part 20: completion and v0.1.0

Day 10 completes the agreed plan with a current setup guide, feature summary, troubleshooting, a reproducible demo walkthrough and release notes. The separate original implementation remains outside this publishing history. Future work is optional; the delivered scope and remaining limits are recorded in [the release notes](docs/RELEASE.md).
