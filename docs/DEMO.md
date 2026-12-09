# KubeOps Console demo walkthrough

Use the complete setup at the top of [README](../README.md). Start with a dedicated disposable three-node cluster and both approved images loaded. Keep the dashboard running in one terminal; run inspection commands from another. This walkthrough changes only the demo namespace and the utility workload's settings. Optional resources should be absent on the first run; repeated creation returns a conflict.

## 1. Inspect the running workload

Log in at http://127.0.0.1:8000/ as `operator` with the configured token. Show the current image, desired/ready replica count, Pod readiness, configured CPU/memory, Service ports and EndpointSlices. Open a Pod's Logs, then return to the workload page. These are snapshots; refresh to see new state. Endpoint conditions alone do not establish connectivity.

In a second terminal:

```powershell
kubectl --context kind-kubeops -n kubeops-demo get pods,services,endpointslices -o wide
```

## 2. Scale and publish a release

Set Replicas to 2 and select **Scale demo**. Wait for two ready replicas. An action redirect means submission succeeded; it does not mean a rollout has completed.

```powershell
kubectl --context kind-kubeops -n kubeops-demo rollout status deployment/kubeops-utility --timeout=90s
```

Select `kubeops-utility:v2`, set Message to `demo release two`, and submit the update. Wait for rollout, then refresh. Open **Release history**, find the retained v1 revision, and restore it. Wait again and verify that the image/message were restored while the replica count remains 2. History depends on retained ReplicaSets; it is not a permanent audit trail. A separate port-forward can show the workload JSON:

```powershell
kubectl --context kind-kubeops -n kubeops-demo port-forward service/kubeops-utility 8080:8080
```

Open http://127.0.0.1:8080/. Stop the port-forward with Ctrl+C when finished.

## 3. Run a task and control its schedule

Open **Tasks**, select **Run once**, refresh, and inspect the Job status and checker logs. The fixed checker calls the internal utility readiness endpoint. Create the every-five-minutes schedule, suspend it, verify `suspended: True`, then resume. Suspension does not stop an already-running Job. Successful Jobs expire after ten minutes; retained logs may disappear with their Pods.

```powershell
kubectl --context kind-kubeops -n kubeops-demo get jobs,cronjobs
```

## 4. Demonstrate persistence

Open **Storage**, deploy the fixed storage workload once, and wait for its claim to show Bound and the StatefulSet to become ready:

```powershell
kubectl --context kind-kubeops -n kubeops-demo rollout status statefulset/kubeops-storage --timeout=180s
kubectl --context kind-kubeops -n kubeops-demo get pvc
```

The following optional commands use **host administrator credentials**, beyond dashboard permissions. Run only in this disposable demo. Write a marker, replace the Pod, wait for the replacement to exist and become ready, then read the marker:

```powershell
kubectl --context kind-kubeops -n kubeops-demo exec kubeops-storage-0 -- python -c "from pathlib import Path; Path('/data/value').write_text('saved during demo')"
kubectl --context kind-kubeops -n kubeops-demo delete pod kubeops-storage-0 --wait=true --timeout=90s
kubectl --context kind-kubeops -n kubeops-demo get pod kubeops-storage-0
# If NotFound is returned, repeat the get command until the replacement exists.
kubectl --context kind-kubeops -n kubeops-demo wait --for=condition=Ready pod/kubeops-storage-0 --timeout=180s
kubectl --context kind-kubeops -n kubeops-demo exec kubeops-storage-0 -- python -c "from pathlib import Path; print(Path('/data/value').read_text())"
```

Continue only after each command succeeds. The last command should print `saved during demo`. Pod replacement persistence does not establish survival of namespace or cluster deletion. Never use sensitive files here.

## 5. Show scheduling and DaemonSet coverage

Open **Nodes**, select `batch`, and submit placement. Wait for the utility rollout, then inspect its node assignments. The batch preset combines required node affinity with a matching toleration. Deploy identity agents once; wait for two ready agents on the labeled workers. They expose their own identity, without host mounts or privileges.

```powershell
kubectl --context kind-kubeops -n kubeops-demo rollout status deployment/kubeops-utility --timeout=120s
kubectl --context kind-kubeops -n kubeops-demo rollout status daemonset/kubeops-diagnostics --timeout=120s
kubectl --context kind-kubeops -n kubeops-demo get pods -o wide
```

Select `any` to clear the managed affinity/toleration preset, and scale back to 1. Refresh to confirm the final state. `any` still respects Kubernetes scheduling rules; it does not guarantee use of every node.

## 6. Explain the permission boundary

The viewer cannot mutate workloads. The operator can perform the supported actions; application validation narrows namespace-wide create permissions to fixed resources. Both rely on trusted host impersonation credentials. See [SECURITY.md](../SECURITY.md).

```powershell
kubectl --context kind-kubeops -n kubeops-demo auth can-i patch deployments --as=system:serviceaccount:kubeops-demo:kubeops-viewer
kubectl --context kind-kubeops -n kubeops-demo auth can-i get secrets --as=system:serviceaccount:kubeops-demo:kubeops-operator
```

Both should return `no` (kubectl may return a nonzero exit status for a denial).

## Optional cleanup

Stop the dashboard and port-forwards with Ctrl+C. If keeping the cluster, suspend the CronJob to stop future checks. Keep any needed persistent data backed up outside the cluster.

Only when all demo data is disposable, remove the dedicated cluster:

```powershell
kind delete cluster --name kubeops
Remove-Item Env:KUBEOPS_OPERATOR_TOKEN -ErrorAction SilentlyContinue
```

Cluster deletion removes the local storage. This is a manual cleanup step, never a prerequisite for restarting the dashboard.
