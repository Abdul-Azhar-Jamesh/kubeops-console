# v0.1.0 — local operator console

Release date: 9 December 2026. This release completes the agreed ten-day implementation plan.

## Delivered

- Fixed utility Deployment and ClusterIP Service, probes, resource budgets and restricted Pod security.
- Authenticated localhost console with escaped cluster output, bounded logs, related events, rollout and Service/EndpointSlice inspection.
- Fixed-template deployment, scaling from 1-3 replicas, approved v1/v2 image and literal message updates, retained release history and guarded rollback.
- Fixed health-check Jobs and UTC CronJob presets with suspend/resume controls.
- Optional persistent-file StatefulSet with a retained 1Gi claim.
- Multi-node kind profile, placement presets and unprivileged diagnostic identity DaemonSet.
- Separate viewer/operator identities, same-origin and CSRF checks, strict request framing and input validation.
- Setup, troubleshooting, [demo instructions](DEMO.md) and [security scope](../SECURITY.md).

## Validation

The release review runs the 57-test standard-library suite, Ruff, manifest rendering and Git whitespace checks. The commit's GitHub Actions run builds the container and tests the supported workflow on a fresh three-node kind cluster, including data persistence through Pod replacement. Check the [release commit's CI result](https://github.com/Abdul-Azhar-Jamesh/kubeops-console/actions) before using the tag. Manual browser accessibility testing and a fresh local Docker demo are outside this review; CI provides the live cluster verification.

## Limits and concept coverage

This release targets a dedicated local cluster with one trusted operator. It is not a production platform: there is no TLS, multi-user authorization, durable audit log, live metrics, automatic diagnosis or arbitrary workload editor. Host kubeconfig privileges remain trusted. Create permissions are namespace-wide; field and template restrictions are enforced in application code. Container base tags remain mutable.

Covered Kubernetes concepts include Pods, Deployments, ReplicaSets, Services, EndpointSlices, namespaces, probes, requests/limits, RBAC, Jobs, CronJobs, StatefulSets, dynamically provisioned volumes/PVCs, DaemonSets, node affinity, taints/tolerations and the Downward API. Configuration here uses literal environment values in the versioned Pod template. Separate ConfigMap/Secret management, Ingress, NetworkPolicy, autoscaling, Helm packaging and external production storage are not implemented. Completion refers to this agreed project scope, rather than every Kubernetes concept.

Persistent claims survive the demonstrated Pod replacement and are retained on StatefulSet deletion/scaling. Namespace or kind cluster deletion can still destroy data. Use only disposable, non-sensitive demo content.
