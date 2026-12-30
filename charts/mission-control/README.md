# mission-control

![Version: 2.0.1](https://img.shields.io/badge/Version-2.0.1-informational?style=flat-square) ![AppVersion: 2.0.0](https://img.shields.io/badge/AppVersion-2.0.0-informational?style=flat-square)

Mission Control to deploy and manage Langsmith in EKS

A web console that runs **inside your Kubernetes cluster** to deploy and manage LangSmith (and peer LangChain Helm releases). Access is via `kubectl port-forward`  no ingress required.

## Install with the `kubectl langsmith` plugin

The simplest way to install Mission Control is the `kubectl langsmith` plugin. It installs this chart and opens the console in your browser. In **install mode** (the default) the console then walks you through installing LangSmith, with no `values.yaml` to write.

```bash
brew tap langchain-ai/tap
brew install --cask langchain-ai/tap/langsmith-mission-control

kubectl langsmith install --namespace langsmith
```

Use `kubectl langsmith install --mode manage` (Manage existing LangSmith) on a LangSmith that is already installed: the same console without the guided install, to upgrade it, change its license key and deploy changes. Use `kubectl langsmith install --mode observability` for a read-only console that only watches an existing Helm install of LangSmith. See [`examples/install-mode.yaml`](examples/install-mode.yaml) for the same setting with Helm (`config.mode`).

## Quick start

```bash
helm repo add langchain https://langchain-ai.github.io/helm/
helm repo update

helm upgrade --install mission-control langchain/mission-control \
  --namespace langsmith \
  --create-namespace \
  --atomic

kubectl port-forward svc/mission-control-frontend 3000:3000 -n langsmith
# → http://localhost:3000
```

On first install (when `auth.enabled: true`, the default), `helm install` prints a one-time setup token. Paste it into the Mission Control setup form to create the auth secret. The token secret is deleted automatically once setup completes.

## Upgrading to 2.0.1

The chart no longer grants cluster-wide Secret reads. If discovery needs Secrets in other namespaces, keep `config.discoverNamespaces` and add only the trusted namespaces to `config.secretReadNamespaces`. Each must already exist and allow the installer to create Roles and RoleBindings.

## Features

- **Configuration**  fetches the upstream chart's `values.yaml` from GitHub and renders every field as a typed form. Bidirectional YAML editor, draft auto-save, colour-coded diff before deploy.
- **Health Status**  node + pod metrics, networking topology, storage, events. Auto-refreshes.
- **Preflight Checks**  pre-deploy validation per product (LangSmith, LangGraph Cloud, LangGraph Dataplane, Auth Proxy, Observability, Hybrid).
- **Releases**  lists chart versions per product with GitHub release notes; highlights the deployed version.
- **Diagnostic Logs**  one-click bundle of pod logs + `kubectl describe` output as a zip.
- **Alerts**  configurable email + webhook notifications on cluster conditions.
- **Contention Insights**  detects resource contention across Redis, Postgres, ClickHouse, and worker pods so eval/backfill amplification cannot silently degrade production tracing. Optional background detector persists incidents as labelled K8s Secrets with debouncing and bounded retention. Disabled by default.
- **Chat Assistant**  in-app LangChain docs agent.

## Enterprise / compliance

All write operations and external egress are gated behind Helm feature flags. With every flag off, runtime RBAC is read-only. `config.strictReadOnly: true` forces all of them off in one switch instead of setting each individually - see below.

| Flag | Default | Controls |
|---|---|---|
| `features.fixIssue` | `true` | Pod deletion (Fix Issue button) |
| `features.adopt` | `true` | Helm ownership patching (Adopt button) |
| `features.alerts` | `true` | SMTP / webhook alert notifications |
| `features.chat` | `true` | Chat assistant  outbound egress to LangChain/LangGraph |
| `features.diagnostics` | `true` | Diagnostic log bundle download |
| `features.configSave` | `true` | Draft config persistence to a K8s Secret |
| `features.discover` | `true` | Infra discovery scan (connection strings, license keys) |
| `features.dbTools` | `true` | Support query execution against connected databases |
| `features.deploy` | `false` | In-UI `helm upgrade --install` (LangSmith + sibling charts) |
| `features.deployClusterScopedResources` | `false` | Opt-in deploy support for chart-rendered Namespaces, CRDs, ClusterRoles, and ClusterRoleBindings |
| `features.valuesOverride` | `true` | Operator-uploaded values.yaml overrides per product |
| `features.contention` | `false` | Contention Insights - live probes + optional background detector + incident persistence. Off by default; opt in to gain new RBAC verbs. |

Read-only console  zero write verbs, no external egress, no infra disclosure:

```bash
helm upgrade --install mission-control langchain/mission-control \
  --namespace langsmith \
  --set config.strictReadOnly=true
```

Equivalent to setting every flag above to `false` individually, but guaranteed not to miss one - a previous version of this recipe omitted `deploy` and `contention`, the two flags with the broadest RBAC grants.

## Examples

The `examples/` directory contains ready-to-use values overrides for common scenarios:

| File | Use case |
|---|---|
| `examples/minimal.yaml` | Custom namespace + image pull secret |
| `examples/ingress.yaml` | Expose via ingress controller instead of port-forward |
| `examples/persistence.yaml` | Retain diagnostic bundles across pod restarts |
| `examples/high-availability.yaml` | Multi-replica backend with JWT signing secret |
| `examples/install-mode.yaml` | Run the guided LangSmith install (`config.mode: install`) |

Apply an example with `-f`:

```bash
helm install mission-control langchain/mission-control -f examples/ingress.yaml
```

Multiple overrides can be layered:

```bash
helm install mission-control langchain/mission-control \
  -f examples/minimal.yaml \
  -f examples/persistence.yaml
```

## Values

| Key | Type | Default | Description |
|-----|------|---------|-------------|
| backend.extraEnv | list | `[]` | Additional environment variables passed to the backend container. |
| backend.podSecurityContext | object | `{"fsGroup":10001,"runAsGroup":10001,"runAsNonRoot":true,"runAsUser":10001,"seccompProfile":{"type":"RuntimeDefault"}}` | Pod-level security context. The defaults run the backend as a non-root user; `fsGroup` keeps the diagnostics volume writable for it. Set only the keys you want to change, they are merged with these. Set a key to `null` to remove it. |
| backend.priorityClassName | string | `""` | Optional priority class for the backend pod. |
| backend.rbac.create | bool | `true` | When true (default) the chart creates the ClusterRole and ClusterRoleBinding granting the backend ServiceAccount (see `serviceAccount` above) its permissions. Set to false for fully GitOps-managed RBAC: your own IaC pipeline grants the ServiceAccount named by `serviceAccount.name` the equivalent rules, reviewed and applied outside this chart's release. See templates/backend/cluster-role.yaml for the exact rule set to replicate (respects `strictReadOnly` and `config.features.*` the same way). |
| backend.replicas | int | `1` | Replica count. Every replica shares one session-signing key (see config.auth.jwtSecretKey). |
| backend.resources.limits.cpu | string | `"500m"` |  |
| backend.resources.limits.memory | string | `"512Mi"` |  |
| backend.resources.requests.cpu | string | `"250m"` |  |
| backend.resources.requests.memory | string | `"256Mi"` |  |
| backend.securityContext | object | `{"allowPrivilegeEscalation":false,"capabilities":{"drop":["ALL"]}}` | Container-level security context. Merged with these defaults key by key. |
| backend.service.port | int | `8000` |  |
| backend.service.type | string | `"ClusterIP"` | Internal Service type; port-forward is the default access path. |
| backend.serviceAccount.automountServiceAccountToken | bool | `true` | Whether to automatically mount the ServiceAccount token. |
| backend.serviceAccount.create | bool | `true` | When true (default) the chart creates the ServiceAccount object. Set to false to bring your own ServiceAccount - e.g. one your platform Terraform/IaC already annotated for IRSA or GKE Workload Identity - and supply its name via `name` below. This is independent of `rbac.create`: you can bring your own ServiceAccount while still letting this chart manage the ClusterRole/ClusterRoleBinding bound to it. |
| backend.serviceAccount.name | string | `""` | Name of the ServiceAccount to use. Required when `create: false`; optional override of the generated name otherwise. |
| commonAnnotations | object | `{}` | Annotations that will be applied to all resources created by the chart |
| commonLabels | object | `{}` | Labels that will be applied to all resources created by the chart |
| commonPodAnnotations | object | `{}` | Annotations that will be applied to all pods created by the chart |
| config.auth.allowedOrigins | string | `""` | Optional: comma-separated list of origins allowed to make credentialed requests. Required only when the backend and frontend are served from different hostnames. |
| config.auth.enabled | bool | `true` |  |
| config.auth.existingSecret | string | `"mission-control-auth"` | Pre-created Secret with username/password (and optionally JWT signing) keys. Leave as-is to use the first-run setup flow described above. Under `strictReadOnly: true` the chart never grants the backend an unscoped secrets:create verb, so this Secret must be pre-created (e.g. via your own GitOps secrets pipeline) before the first `helm install` - the first-run setup flow cannot create it for you in that mode. |
| config.auth.jwtSecretKey | string | `""` | Optional: key in `existingSecret` holding your own JWT signing secret (generate with: openssl rand -base64 32). Leave empty (default) and the chart generates a random key once and keeps it across upgrades, shared by every replica. Where the chart is rendered without cluster access (`helm template`, some GitOps tools), a new key is made on each render, which signs everyone out: set this there. |
| config.auth.passwordKey | string | `"password"` | Key in `existingSecret` holding the basic-auth password. |
| config.auth.usernameKey | string | `"username"` | Key in `existingSecret` holding the basic-auth username. |
| config.discoverNamespaces | string | `""` | Extra namespaces to scan for discovery (comma-separated). By default, discovery scans only Mission Control's namespace. This setting grants no RBAC. To discover Secrets in other namespaces, also list them in config.secretReadNamespaces. |
| config.features.adopt | bool | `true` | Adopt button: patches Helm ownership metadata onto existing resources. Grants secrets/configmaps/serviceaccounts/deployments/statefulsets:patch. |
| config.features.alerts | bool | `true` | Alert notifications (SMTP + webhook). Grants write access to alert-config secrets. Egress: outbound SMTP and webhook to the configured endpoints. |
| config.features.chat | bool | `true` | Chat assistant: floating widget that proxies to chat.langchain.com. Egress: outbound HTTPS to chat.langchain.com and *.us.langgraph.app. |
| config.features.configSave | bool | `true` | Persists working configuration to the draft Kubernetes Secret. Grants write access to the mission-control-draft secret. |
| config.features.contention | bool | `false` | Contention insights: live probe of Redis/Postgres/ClickHouse/workers plus a background detector that persists incidents as Secrets. Grants update/delete on the `mission-control-contention-config` ConfigMap and unscoped secrets:create,delete for incident storage (incident names carry per-second timestamps which cannot be enumerated up front). Defaults to false: existing installs upgrading the chart do not silently gain the new RBAC verbs. Set to true to enable the sidebar tab and the /api/contention/* endpoints. |
| config.features.dbTools | bool | `true` | Database detection, preflight checks, and support query execution. Adds no extra RBAC verbs; gates the /db/* endpoints at the application layer. |
| config.features.deploy | bool | `false` |  |
| config.features.deployClusterScopedResources | bool | `false` | Allow the deploy feature to create and manage cluster-scoped resources (Namespaces, ClusterRoles, ClusterRoleBindings, CRDs). When false (default) the deploy RBAC is namespace-scoped only (Role + RoleBinding); cluster-level write verbs are not granted. Set to true only when Mission Control needs to install charts that create cluster-level objects. |
| config.features.diagnostics | bool | `true` | Diagnostic bundle download (pod logs + resource manifests packaged as a zip). |
| config.features.discover | bool | `true` | Namespace-scoped infrastructure discovery via the /api/discover endpoint. Adds no extra RBAC verbs; gates the endpoint at the application layer. |
| config.features.fixIssue | bool | `true` | Fix Issue button: deletes pods stuck in CreateContainerConfigError. Grants pods:delete. |
| config.features.valuesOverride | bool | `true` | Operator-uploaded values.yaml overrides per product (airgapped support). Adds the settings pill in the topbar and grants update/delete on the `mission-control-values-overrides` Secret. Set to false to remove the pill and 403 the /api/values-overrides/* endpoints. |
| config.install.langsmithNamespace | string | `""` | Namespace LangSmith is installed into. Defaults to the Mission Control namespace. When it differs, the chart also creates the namespace-scoped Role and RoleBinding there. The namespace must already exist; this chart creates none. |
| config.install.registry | string | `""` | Image registry the install flow pre-fills for LangSmith images (the Mission Control images use `images.registry`). Empty = Docker Hub. |
| config.install.registryPullSecret | string | `""` | Name of an existing image pull Secret for that registry. |
| config.mode | string | `""` | Run mode. Leave empty (default) for the existing behaviour, where `strictReadOnly` and `features.*` decide everything. `manage` (Manage existing LangSmith) is for a LangSmith that is already installed: the same console as the default, which can upgrade it, change its license key and deploy, and it requires `auth.enabled: true`. `observability` is a read-only console, identical to `strictReadOnly: true`. `install` runs the guided install flow: `features.deploy`, `features.deployClusterScopedResources` and `features.configSave` are forced on. `install` cannot be combined with `strictReadOnly: true`. |
| config.secretReadNamespaces | string | `""` | Extra namespaces where Mission Control can get and list all Secrets (comma-separated). Applies in all modes, including strictReadOnly and observability. By default, access is limited to Mission Control's namespace and, in install mode, config.install.langsmithNamespace. Each extra namespace must exist and the Helm installer must be able to create Roles and RoleBindings there. |
| config.strictReadOnly | bool | `false` | Single switch for locked-down / GitOps installs. When true, every `config.features.*` flag below is treated as false regardless of its individual setting, so the rendered ClusterRole is reduced to its read-only base (get/list/watch on cluster resources, no secrets access) and the namespace-scoped Role grants only get/list on secrets in Mission Control's namespace (no create/update/delete/patch verbs anywhere). The backend 403s every write/disclosure endpoint (deploy, contention, discover, dbTools, adopt, fixIssue, alerts, configSave, valuesOverride, chat). Replaces manually setting each `features.*` flag to false, which is easy to get wrong (e.g. forgetting `deploy`, the single largest RBAC grant). Pair with `backend.serviceAccount.create=false` (and optionally `backend.rbac.create=false`) to bring your own ServiceAccount/RBAC provisioned by your own IaC pipeline instead of this chart's release. |
| diagnostics.persistence.accessMode | string | `"ReadWriteOnce"` |  |
| diagnostics.persistence.enabled | bool | `false` |  |
| diagnostics.persistence.size | string | `"1Gi"` |  |
| diagnostics.persistence.storageClass | string | `""` | Leave empty to use the cluster default StorageClass. |
| frontend.automountServiceAccountToken | bool | `false` | Controls whether the frontend pod automatically mounts a ServiceAccount token. The console never calls the Kubernetes API, so the default is false. |
| frontend.extraEnv | list | `[]` | Additional environment variables passed to the frontend container. |
| frontend.podSecurityContext | object | `{"runAsGroup":65532,"runAsNonRoot":true,"runAsUser":65532,"seccompProfile":{"type":"RuntimeDefault"}}` | Pod-level security context. The defaults run the frontend as a non-root user. Set only the keys you want to change, they are merged with these. Set a key to `null` to remove it. |
| frontend.priorityClassName | string | `""` |  |
| frontend.replicas | int | `1` | Replica count. |
| frontend.resources.limits.cpu | string | `"200m"` |  |
| frontend.resources.limits.memory | string | `"256Mi"` |  |
| frontend.resources.requests.cpu | string | `"100m"` |  |
| frontend.resources.requests.memory | string | `"128Mi"` |  |
| frontend.securityContext | object | `{"allowPrivilegeEscalation":false,"capabilities":{"drop":["ALL"]},"readOnlyRootFilesystem":true}` | Container-level security context. The frontend needs no writable filesystem. Merged with these defaults key by key. |
| frontend.service.port | int | `3000` |  |
| frontend.service.type | string | `"ClusterIP"` |  |
| fullnameOverride | string | `""` | String to fully override the chart's full name |
| images.backendImage.pullPolicy | string | `"IfNotPresent"` |  |
| images.backendImage.repository | string | `"langchain/mission-control-backend"` |  |
| images.backendImage.tag | string | `""` | Backend image tag. Empty (default) uses the chart's `appVersion`, so the image always matches the chart. Set a tag such as `2.0.0` to pin one, or `latest` to follow the moving tag. |
| images.frontendImage.pullPolicy | string | `"IfNotPresent"` |  |
| images.frontendImage.repository | string | `"langchain/mission-control-frontend"` |  |
| images.frontendImage.tag | string | `""` | Frontend image tag. Empty (default) uses the chart's `appVersion`, so the image always matches the chart. Set a tag such as `2.0.0` to pin one, or `latest` to follow the moving tag. |
| images.imagePullSecrets | list | `[{"name":"regcred"}]` | Image pull secrets used by all components. |
| images.registry | string | `""` | If supplied, all child <image>.repository values will be prepended with this registry name + `/` |
| ingress.annotations | object | `{}` | Controller-specific annotations (e.g. ALB/AGIC/nginx annotations, cert ARNs). Merged with commonAnnotations; these take precedence on key conflicts. |
| ingress.enabled | bool | `false` | Expose Mission Control through an ingress controller instead of port-forwarding. |
| ingress.host | string | `""` | Hostname for the Ingress rule, e.g. mission-control.example.com. Point a DNS CNAME/A record at your ingress controller's address once enabled. |
| ingress.ingressClassName | string | `""` | IngressClass to use (e.g. `nginx`, `alb`, `azure/application-gateway`). Leave empty to use the cluster's default IngressClass. |
| ingress.tls | list | `[]` | Optional TLS configuration, e.g.: tls:   - hosts: ["mission-control.example.com"]     secretName: mission-control-tls |
| nameOverride | string | `""` | Provide a name in place of `mission-control` |
| namespace | string | `""` | Namespace to install the chart into. If not set, will use the namespace of the current context. |

## Maintainers

| Name | Email | Url |
| ---- | ------ | --- |
| gethin-langchain | <gethin.dibben@langchain.dev> |  |

----------------------------------------------
Autogenerated from chart metadata using [helm-docs v1.14.2](https://github.com/norwoodj/helm-docs/releases/v1.14.2)
## Docs Generated by [helm-docs](https://github.com/norwoodj/helm-docs)
`helm-docs -t ./README.md.gotmpl`
