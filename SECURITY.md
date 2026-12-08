# Security scope

KubeOps Console is a localhost, single-operator development project. Keep it bound to 127.0.0.1. It has no TLS, multi-user isolation, durable audit log, or global task rate limit. Do not expose it through a public tunnel or use it for production or sensitive data.

Configure a random printable ASCII token of at least 32 characters outside Git. Basic and Bearer authentication share this token. Rotate it by restarting with a new value; browser credentials can remain cached. Mutations require an exact localhost Origin, a secret-bound CSRF value, bounded form fields, and one explicit Content-Length. Chunked, duplicate-length, and truncated bodies are rejected.

Reads impersonate the viewer; supported mutations impersonate the operator. The host kubeconfig must allow impersonation and is part of the trust boundary. RBAC restricts named patches, but create permissions are namespace-wide and patch permissions cannot restrict individual fields. Fixed templates, names, images and validation are enforced by application code. Keep kubeops-demo dedicated to this project. Neither identity should read Secrets, exec into Pods, or mutate Nodes.

Tests cover HTTP authentication, CSRF, request framing, input validation and escaping. CI additionally exercises the supported operations in a disposable multi-node kind cluster. These checks are not a penetration test. Kubernetes administrators and anyone with access to the host credentials remain trusted. Deleting the cluster or namespace can destroy persistent data.

If you discover a vulnerability, avoid posting credentials or sensitive cluster output in a public issue. Use GitHub private vulnerability reporting if enabled; otherwise contact the repository owner privately before sharing exploit details.
