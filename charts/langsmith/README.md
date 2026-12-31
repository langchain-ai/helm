# langsmith

![Version: 0.19.0-rc.46](https://img.shields.io/badge/Version-0.19.0--rc.46-informational?style=flat-square) ![Type: application](https://img.shields.io/badge/Type-application-informational?style=flat-square) ![AppVersion: 0.19.15rc1](https://img.shields.io/badge/AppVersion-0.19.15rc1-informational?style=flat-square)

Helm chart to deploy the langsmith application and all services it depends on.

## Documentation

For information on how to use this chart, up-to-date release notes, and other guides please check out the [documentation.](https://docs.langchain.com/langsmith/kubernetes)

## Requirements

| Repository | Name | Version |
|------------|------|---------|
| file://../langsmith-sandbox | langsmith-sandbox | >=0.19.0-0 <0.20.0-0 |

## Managed Tools built-ins

The built-in tool server deploys by default, with or without Fleet, so Tool Gateway can offer built-in integrations. It adds only the tool server and its supporting resources; Fleet agents, triggers, and Fleet-specific databases stay disabled unless Fleet is enabled. Built-in calls go through the Managed Tools API. Provider credentials and outbound access to the providers are still required.

Set `fleetToolServer.enabled=false` to skip it, for example on air-gapped installs. Custom MCP servers do not require it.

**Upgrading:** installs that previously ran without Fleet or Agent Builder gain a `fleet-tool-server` Deployment, Service, and ServiceAccount (plus an HPA and PodDisruptionBudget if `fleetToolServer.autoscaling` or `fleetToolServer.pdb` is enabled). Set `fleetToolServer.enabled=false` before upgrading if you do not want it.

## Shared instance health snapshots

Instance health snapshot storage is opt-in. Enable it with a `ReadWriteMany` StorageClass that supports file locking, or supply an existing `ReadWriteMany` PVC in the queue namespace:

```yaml
queue:
  instanceHealth:
    persistence:
      enabled: true
      storageClassName: your-rwx-storage-class
      size: 1Gi
      # existingClaim: your-rwx-claim
```

The queue replicas must run with the same UID and be able to write to the mount root. The worker creates a private `snapshots` subdirectory and keeps a rolling file capped at 32 MiB regardless of claim size. This requires a LangSmith version that supports local instance health snapshots. Changes to the requested size of an existing claim require a StorageClass that supports expansion. Disabling the setting removes the mount and any chart-managed claim; it does not delete an existing claim you supplied.

## Sandboxes

Sandboxes support two deployment topologies:

- By default this chart deploys the sandbox runtime, `sandbox-host`, alongside LangSmith on dedicated KVM-capable nodes.
- With `sandboxes.external.enabled=true` the runtime is external: this release keeps the sandbox API and control plane but omits the runtime resources. Install the `langsmith-sandbox` chart in the sandbox cluster and give it an externally reachable LangSmith API endpoint plus a minimal existing Secret containing the shared sandbox service-auth key and callback-signing JWK.

When the clusters share a private network you trust, leave `sandboxes.external.hostIngressEndpoint` empty and allow the LangSmith cluster to reach sandbox node IPs on TCP port 19190; that traffic is plain HTTP and carries sandbox commands, files and credentials. Otherwise, enable the `langsmith-sandbox` chart's host ingress (`sandboxHost.ingress`) with TLS and set its `https://` origin as `sandboxes.external.hostIngressEndpoint`.

Copy the sandbox service-auth secret and the callback-signing JWK into the runtime chart's Secret, under the keys that chart's `serviceAuth.secretKey` (default `sandbox_service_auth_secret`) and `config.callbackSigningJwkSecretKey` name. With an external runtime the service-auth secret must be its own random value, never `api_key_salt`: that value also salts API keys and signs LangSmith's other service calls, so it must not leave this cluster, and the chart refuses to render without a dedicated secret. Generate one (for example with `openssl rand -base64 32`) and either set `sandboxes.serviceAuth.secret`, which the chart stores as `sandbox_service_auth_secret` in its managed Secret, or add it to `config.existingSecretName` under its own key and name that key in `sandboxes.serviceAuth.secretKey`. With the embedded runtime the secret still defaults to `api_key_salt`. To change the value of a running install, rotate it in three steps, and wait for both releases to finish rolling out after each one:

1. On both sides, add the new value as the previous secret: `sandboxes.serviceAuth.previousSecret` or `previousSecretKey` here, `serviceAuth.previousSecretKey` in the runtime chart.
2. On both sides, make the new value current and the old value the previous secret.
3. Remove the previous secret on both sides.

Kubernetes does not restart pods when data inside an existing Secret changes, so after editing one, restart the pods that read it (`kubectl rollout restart`). Restarting sandbox-host suspends its VMs.

Run exactly one `langsmith-sandbox` release per LangSmith install, and none while `sandboxes.external.enabled` is false. LangSmith accepts host reports from one runtime at a time and refuses any other: a refused runtime's hosts never join, and its elected `sandbox-host` pod turns not ready. To move from the embedded runtime, set `sandboxes.external.enabled=true` on this release, with its dedicated service-auth secret, first, then install `langsmith-sandbox` with the same secret. Set `sandboxes.clusterName` only at install time: renaming it hides existing sandboxes, private registries and hosts.

## Engine

LangSmith Engine is off by default. `engine.enabled=true` requires all of the following, and the chart refuses to render if any is missing:

| Setting | Why |
|---|---|
| `sandboxes.enabled=true` | Every Engine run executes in a sandbox. |
| `images.engineInsightsAgentImage.repository` = `docker.io/langchain/langsmith-insights-engine` | Engine needs the combined image serving both the `insights` and `engine` graphs. |
| `engine.encryptionKey` | Decrypts the payloads smith-go passes to the Engine. Must match smith-go's `ISSUES_AGENT_ENCRYPTION_KEY`. |
| `engine.usageSigningSecret` | Signs Engine usage reports sent to smith-go. Use at least 32 random characters. |
| `config.hostname` | Sandboxes run the `langsmith` CLI against your install from outside the cluster, so this must be externally reachable — not a loopback or in-cluster address. |

Things worth planning for before you enable it:

**LangSmith Intelligence.** `engine.intelligenceBaseUrl` defaults to `https://beacon.langchain.com/intelligence`, where Engine reports usage on your own model providers, authenticated with your license key. To also let Engine run on LangSmith Intelligence's models, set it to `https://beacon.aws.langchain.com/intelligence` and select LangSmith Intelligence under **Settings > Engine > Model providers**. Air-gapped installs with an offline license set it to `""`; Engine then runs only on your own model providers, and its usage goes out through **Settings > Usage export**.

**Sandbox nodes.** Sandboxes are Firecracker microVMs, so `sandboxes.sandboxHost.deployment.nodeSelector` must place host pods on KVM-capable nodes — bare-metal instances, or instance types with nested virtualization explicitly enabled. Sandbox hosts run on `linux/amd64` or `linux/arm64` nodes; to run both, see [Sandbox host pools](#sandbox-host-pools). A dedicated, tainted node pool is the usual arrangement, since rolling a sandbox-host pod suspends every microVM on it.

**Which workspace owns the sandboxes.** By default smith-go resolves the install's workspace, which works when there is exactly one non-personal organization. With more than one it declines rather than guess, and you must set `engine.sandboxTenantId` explicitly. Prefer a workspace reserved for the Engine: its sandboxes are visible to anyone with access to it.

## Ingest object spool

On S3-compatible blob storage (including bundled RustFS) or GCS, set `ingestQueue.s3Spool.enabled: true` to download frequently read objects once per ingest task rather than fetch individual ranges. Leave it off on Azure. This is independent of WAL batching and is off by default.

By default the worker mounts a writable, disk-backed `emptyDir` at `TMPDIR`. With default spool settings, the volume is 12 GiB (10 GiB spool budget plus a 2 GiB buffer); the worker requests 12 GiB and limits ephemeral storage to 14 GiB. Setting either ephemeral-storage field disables the chart defaults for both fields. Size custom resources for the volume, logs, and the container writable layer. The chart does not set `fsGroup`; for custom volumes, use a pod security context that can write to the mount. To keep your own writable `TMPDIR` mount and resource sizing, set `ingestQueue.tempStorage.managed: false`.

## Observability dashboards

For tabbed Datadog and Grafana dashboards and component collection examples, see the [LangSmith observability bundle](examples/langsmith-observability/README.md). Import these definitions into your own monitoring instance. The standalone Classic-format SmithDB Grafana dashboard is available in the same bundle. All dashboard downloads now live in this bundle.

## Sandbox quotas

When `sandboxes.enabled=true`, configure limits under `sandboxes.quotas`: `maxSandboxes` (default 1000), `maxCpuCores` (200), and `maxMemoryGb` (400 GiB). These limits do not provision cluster capacity.

**Compatibility:** Configured sandbox quotas now apply to authenticated requests. Review existing Helm and organization-level quota overrides before upgrading.

## Sandbox host pools

`sandboxes.sandboxHost` runs one host Deployment, the default pool. Add a pool under `sandboxes.sandboxHost.pools` for each other kind of sandbox node: arm64 nodes beside amd64 ones, or a newer CPU generation beside the current one. An all-arm64 cluster needs no pool: put the default hosts on arm64 nodes with `sandboxes.sandboxHost.deployment.nodeSelector` and set `sandboxes.guestArchitecture: arm64`. This keeps amd64 hosts as the default pool and adds an arm64 pool and a pool for a newer amd64 generation:

```yaml
sandboxes:
  guestArchitecture: amd64
  sandboxHost:
    deployment:
      nodeSelector:
        sandbox.langsmith.com/host: "true"
        kubernetes.io/arch: amd64
    pools:
      arm64:
        enabled: true
        deployment:
          nodeSelector:
            sandbox.langsmith.com/host: "true"
            kubernetes.io/arch: arm64
      amd64-next:
        enabled: true
```

Give each pool nodes that no other pool's node selector, the default's included, matches: `amd64-next` takes its default node selector, `sandbox.langsmith.com/host-pool: amd64-next`, so its nodes carry that label and not `sandbox.langsmith.com/host=true`. Saved memory resumes only on a host with the same CPU model, so a sandbox stopped on one generation resumes on a ready host of it, or boots from its disks when none is ready. `sandboxes.guestArchitecture` names the default pool's architecture, and is required once a pool is enabled: sandboxes that name no architecture, and snapshot builds, run on hosts of it. A pool inherits the default's `deployment` and `autoscaling` settings and overrides what it sets (maps merge key by key; lists and scalars, including `nodeSelector`, replace), takes its own `cacheDirs` for the JuiceFS cache, and runs as `<release-fullname>-<sandboxHost.name>-<pool>`. `sandboxes.sandboxHost.pdb` covers every pool with one budget. Mirror the sandbox-host image with every platform (`crane copy --all-platforms`), enable a pool only after every existing host runs a release that supports pools, and never delete a pool's Deployment with `--cascade=orphan`, which lets the default Deployment adopt its ReplicaSet. The `langsmith-sandbox` chart takes the same settings under `sandboxHost.pools` for a separate sandbox cluster.

## SmithDB resource tiers

`smithdb.resourceTier` sets per-replica CPU, memory, and cache size for SmithDB components. The default is `small`. Query and ingestion mount a volume named `cache` at `/data`; compaction worker and the migration Job mount it at `/tmp` for scratch files. Each is a per-pod [generic ephemeral volume](https://kubernetes.io/docs/concepts/storage/ephemeral-volumes/#generic-ephemeral-volumes) on `smithdb.cache.storageClassName`, or the cluster default StorageClass when empty. Provision that StorageClass with at least 7000 IOPS and 1000 MiB/s. The migration Job's volume is 100Gi in every tier.

Explicit component `resources` or `volumes` replace the tier values. Cache overrides must be named `cache` and use an `emptyDir` or inline ephemeral PVC; existing PVCs are unsupported. To cache on local SSD, set matching `emptyDir.sizeLimit` and `ephemeral-storage` requests and limits.

The query disk cache limit is set automatically from the PVC storage request or, for `emptyDir`, the container's `ephemeral-storage` limit. Enabled `mutations`, `runRules`, `statsQuery`, and `exportQuery` use the query tier. Replica counts and autoscaling are configured per component.

| Component | Small | Medium | Large |
|---|---|---|---|
| Query | 4 CPU, 8Gi memory, 200Gi cache | 28 CPU, 48Gi memory, 200Gi cache | 28 CPU, 50Gi memory, 1000Gi cache |
| Ingestion | 4 CPU, 8Gi memory, 100Gi cache | 16 CPU, 32Gi memory, 100Gi cache | 56 CPU, 150Gi memory, 1000Gi cache |
| Compaction | 2 CPU, 4Gi memory | 4 CPU, 8Gi memory | 8 CPU, 16Gi memory |
| Compaction worker | 8 CPU, 16Gi memory, 100Gi cache | 16 CPU, 32Gi memory, 100Gi cache | 28 CPU, 50Gi memory, 300Gi cache |
| Cluster manager | 250m CPU, 256Mi memory | 250m CPU, 256Mi memory | 2 CPU, 2Gi memory |

### Unified topology

`smithdb.topology: unified` replaces the components above with one `smithdb all` pod: no cluster manager, no compaction workers, and one cache volume. The process splits the volume between the query cache and ingestion staging, and mounts it at `/tmp` for compaction scratch. Memory and disk shares come from the pod's limits. `mutations`, `runRules`, `statsQuery`, and `exportQuery` are not supported in this topology. The pod runs one replica; use `cluster` when SmithDB needs to scale out.

| Tier | Small | Medium | Large |
|---|---|---|---|
| Unified | 4 CPU, 16Gi memory, 100Gi cache | 16 CPU, 64Gi memory, 300Gi cache | 32 CPU, 128Gi memory, 1000Gi cache |

**0.17 upgrade:** default caches switch from `emptyDir` to per-pod PVCs. Configure local SSD overrides before upgrading and rename custom volume and mount references from `local-ssd-storage` to `cache`.

## Trajectory backend

Online evaluations on trajectories use an internal gRPC listener in `platformBackend` on port `8086`, enabled when both `smithdb.enabled` and `smithdb.langsmith.query.enabled` are true. Otherwise, no trajectory listener, Service, or endpoint is configured. It shares the HTTP backend's SmithDB routing, resources, and scaling; readiness uses `/ready` while active.

The trajectory Service is cluster-internal; no public route is added. Trajectory processing can be memory intensive, consider setting [GOMEMLIMIT](https://pkg.go.dev/runtime#hdr-Environment_Variables) relative to your memory limit to mitigate OOMKilled errors for this service. If setting `GOMEMLIMIT` through `platformBackend.deployment.extraEnv`, account for the combined HTTP and trajectory workload and leave headroom below the container memory limit.

## WAL batching (opt-in)

The platform backend can buffer eligible run writes in a local write-ahead log (WAL), upload one object per batch, and enqueue `persist_s3_batch` for the ingest workers. Use S3-compatible blob storage or GCS and SmithDB-only ingestion (`smithdb.enabled: true`, `smithdb.langsmith.ingestion.enabled: true`, `clickhouse.enabled: false`). Azure is not supported. Use a backend image that supports both the WAL and its queue handler.

1. Set `ingestQueue.enabled: true` and `ingestQueue.walWorker.enabled: true`, then wait for all ingest workers to roll out.
2. Set `platformBackend.walBatching.enabled: true` and `platformBackend.walBatching.enabledTenants: ["<tenant UUID>"]`. Check `/ready`, queue backlog and persisted runs before expanding the list. `["*"]` opts in all tenants. The object spool (`ingestQueue.s3Spool.enabled`) is independent.
3. To roll back, disable the writer or remove the canary tenant while leaving the worker preparation enabled until old writers have drained and pending WAL tasks have finished.

**Durability.** A write can be acknowledged before it reaches object storage. An eviction, node loss or forced shutdown can lose every unuploaded batch on a pod's default `emptyDir`, not just the currently open batch. The chart switches writer readiness to `/ready` (startup and liveness are unchanged); it budgets at least 330 seconds for shutdown by default, and accounts for the preStop hook, `SHUTDOWN_TIMEOUT_SEC` (30 seconds by default), `drainTimeoutSec` (180), and 10 seconds of margin. Set `preStopBudgetSec` to cover custom hooks if they take longer than 10 seconds. A longer deployment grace period is preserved.

**Object lifecycle.** The worker deletes successfully persisted batches; add a lifecycle rule scoped to the writer's `tmpBatchPrefix` (default `ttl_1d/wal-batches`) to clean up orphans. Retain objects longer than the normal queue retry/downtime window and Redis run-state expiry. The chart does not configure lifecycle on the bundled RustFS bucket; configure and verify it yourself or choose a managed bucket before enabling WAL.

**Local disk.** The default WAL volume is 12 GiB (`maxDiskGB` + `volume.sizeLimitBufferGB`) with a 14 GiB ephemeral-storage request and limit including overhead. Setting either ephemeral-storage field disables the chart defaults for both fields; size custom resources for the volume, logs, and container writable layer. For a persistent volume, use `volume.override` and ensure each writer pod owns a writable, unshared WAL directory and can recover that volume after replacement. Use an explicit pod security context if your volume requires one.

**Worker disk.** WAL workers also spool each batch to `TMPDIR`, even with object spooling disabled. The managed temp volume defaults to 10 GiB for WAL alone, or 20 GiB with the default object spool; the request covers the volume and the limit adds 2 GiB. The chart adds `ingestQueue.walWorker.diskBudgetGi` to any object-spool budget before adding the temp storage buffer. Keep the WAL allocation large enough for up to 512 MiB per concurrent WAL task (8 GiB at the stock 2-CPU worker's maximum of 16 tasks). If you reduce the WAL allocation, reduce worker concurrency or the CPU limit accordingly; older images do not enforce a process-wide disk cap on WAL downloads. See [Ingest object spool](#ingest-object-spool) for custom mounts.

Worker images that account for WAL downloads in `SPOOL_LIMIT_GB` use one process-wide cap. With WAL alone, the chart defaults it to `walWorker.diskBudgetGi`; with both features on, it uses `s3Spool.diskLimitGB` (10 GiB application default). The chart still sizes the volume additively for older images. If you set `SPOOL_LIMIT_GB` directly, keep it positive and within the usable capacity of your temp volume; zero rejects nonempty WAL downloads on images with the shared cap.

## Deployments operator scope

With `config.deployment.enabled=true`, the operator creates and updates the Deployments, StatefulSets, Services, and other resources that run each LangSmith Deployment. It manages:

- the namespaces in `operator.watchNamespaces`, or the chart's namespace when that is empty, and
- every namespace in `config.deployment.namespaces`.

The chart grants the operator a Role and RoleBinding in each of these namespaces and no cluster-wide access. The chart's listener places deployments only in the chart's namespace and in `config.deployment.namespaces`, so the default covers every deployment it creates.

Set `operator.watchNamespaces` only if deployments run in other namespaces, for example through listener permissions you added yourself:

```yaml
operator:
  watchNamespaces: "langsmith,agents"
```

Use your own namespace names, separated by commas without spaces. Each listed namespace must exist before you install or upgrade. Without Gateway API or Istio, the operator also updates the shared Ingress in the LangSmith namespace, so include that namespace in the list. Do not let two operators manage the same namespace.

Earlier chart versions gave the operator access to every namespace when `operator.watchNamespaces` was empty. Before upgrading, list any namespace that has deployments and is neither the chart's namespace nor in `config.deployment.namespaces`; the operator stops reconciling deployments in namespaces it does not manage.

An operator that can create Deployments in a namespace can run them as any ServiceAccount in that namespace. Keep privileged ServiceAccounts out of the namespaces it manages, and use admission policies to limit which ServiceAccounts and pod settings deployments can use. By default the operator manages the chart's namespace, which also holds the listener's ServiceAccount and the LangSmith Secrets: a Deployment created there can run as that ServiceAccount or mount those Secrets, so protect the operator's token as you would those Secrets. With `operator.rbac.create=false`, the chart still sets which namespaces the operator watches but grants no permissions, so grant them yourself in those namespaces.

## Extra manifests

`config.deployment.extraManifestsEnabled` defaults to `false`. Set it to `true` to let standalone self-hosted deployments declare extra ServiceAccounts and SecretProviderClasses. It needs `config.deployment.enabled=true` and the operator. The chart passes `LGP_EXTRA_MANIFESTS_ENABLED` to the operator and, through the shared ConfigMap, to the host backend, listener, and platform backend. Deployments on a remote listener are unsupported. Do not override the flag through environment values.

**Coordinated upgrade required:** enable it only with operator, host backend, listener, and platform backend images that support the feature, together with this chart's LGP CRD. This chart does not change image tags.

The API and the operator validate every manifest and return the reason for a rejection. In summary: only `v1/ServiceAccount` and `secrets-store.csi.x-k8s.io/v1/SecretProviderClass` are allowed, up to 16 objects. Each name must start with the deployment's resource name followed by `-`; the UI shows the prefix. SecretProviderClasses must use pod workload identity. A deployment cannot reference another deployment's objects; the operator reports `ReferenceForbidden`.

Manifests are stored in plaintext in the LangSmith database and in the deployment's custom resource. Do not put credentials in them.

Enabling the feature grants the operator ServiceAccount and SecretProviderClass `get`, `create`, `patch`, and `delete`. Without the feature, the operator gets no ServiceAccount permissions. It adds no Secret or RBAC permissions. With `operator.rbac.create=false`, provision these permissions yourself.

Scope each workload identity's federation to the namespace and the full prefixed ServiceAccount name. For Azure Key Vault, install the Secrets Store CSI driver and Azure provider, and configure Azure Workload Identity and the federated identity credential. This chart does not install those prerequisites.

The operator deletes removed objects only after the deployment's rollout completes and no pod or Deployment template still references them. It reports progress in the LGP `ExtraManifestsReady` condition. Turning the flag off freezes the objects and the stored configuration. Clear resources while the flag is on. Deleting a deployment garbage-collects its objects through owner references.

## Fleet agent access tokens

`fleet.agentAccessToken.enabled` defaults to `false`. Set it to `true` to give Fleet's pods agent access tokens: short-lived signed tokens that name the agent and the user it acts for. Each Fleet pod trades its own Kubernetes service account token for them at the platform backend, so no API key is involved. It needs `fleet.enabled=true`, `config.hostname`, and an RSA key in `config.signingJwks`.

**Coordinated upgrade required:** enable it only with platform backend and Fleet images that support agent access tokens. This chart does not change image tags.

The tokens are signed by the first RSA key after key 0 in `config.signingJwks`. Key 0 must be an Ed25519 key: it signs LangSmith's own tokens.

If you don't set `config.signingJwks` yet, create a key set with both keys. One way, with Node.js:

```bash
node -e 'const c=require("node:crypto"); const jwk=(k,extra)=>({...k.export({format:"jwk"}),kid:c.randomUUID(),use:"sig",...extra}); const ed=c.generateKeyPairSync("ed25519").privateKey; const rsa=c.generateKeyPairSync("rsa",{modulusLength:3072}).privateKey; process.stdout.write(JSON.stringify({keys:[jwk(ed,{alg:"EdDSA"}),jwk(rsa,{alg:"RS256"})]}))' > signing-jwks.json
```

If you already set it and it has no RSA key after key 0, append one:

```bash
node -e 'const c=require("node:crypto"); const jwks=JSON.parse(require("node:fs").readFileSync(0,"utf8")); const {privateKey}=c.generateKeyPairSync("rsa",{modulusLength:3072}); jwks.keys.push({...privateKey.export({format:"jwk"}),kid:c.randomUUID(),alg:"RS256",use:"sig"}); process.stdout.write(JSON.stringify(jwks))' < signing-jwks.json > signing-jwks-with-rsa.json
```

Pass the result with `--set-file config.signingJwks=<file>`, and never commit the file. With `config.existingSecretName` or `config.disableSecretCreation`, put it in your Secret under `langsmith_signing_jwks` instead. Setting `config.signingJwks` also turns on the OAuth authorization server and the remote MCP server, and its first RSA key also signs the workload identity tokens that sandboxes use with cloud providers.

If a release candidate of this chart had you set `fleet.agentAccessToken.signingJwks`, move that RSA key into `config.signingJwks` after key 0, and unset `fleet.agentAccessToken.signingJwks`; the chart refuses to render while it is set. If you kept the key in your own Secret under `agent_access_token_signing_jwks`, move it into `langsmith_signing_jwks` after key 0. With no key set yet, create one with the first command, then replace its RSA key with yours.

When the feature is on, the chart:

- mounts a service account token in the Fleet api-server and queue pods. Its audience is `https://<config.hostname>[/<config.basePath>]/api/v1/agent-auth`. It lasts 10 minutes, and the kubelet renews it before it expires.
- tells the platform backend which service accounts belong to Fleet. They map to one deployment ID, derived from the release name and namespace, so it stays the same across upgrades. Fleet names the same ID when its sandboxes ask for tokens.
- creates a ClusterRole and a ClusterRoleBinding for the platform backend. With them, the platform backend checks each pod token's signature against the cluster's service account keys (`/openid/v1/jwks`), then asks the Kubernetes API server to confirm the token with a TokenReview.
- creates a Role and a RoleBinding in the release namespace. With them, the platform backend reads the pod each token names, then its ReplicaSet and its Deployment, and accepts the token only when Fleet's own Deployment runs that pod. A pod that merely runs as a Fleet service account gets no token.
- sets the Tool Gateway's audience to the platform backend's in-cluster URL plus `/v1/managed-tools`, the audience Fleet asks for, so the gateway checks the tokens Fleet sends it.

If the cluster does not serve `/openid/v1/jwks`, the platform backend relies on the TokenReview alone and logs a warning.

To grant that access yourself, set `platformBackend.rbac.create=false`. Then give the platform backend's service account `create` on `tokenreviews` in the `authentication.k8s.io` API group and `get` on the non-resource URL `/openid/v1/jwks` across the cluster, and `get` on `pods`, and on `replicasets` and `deployments` in the `apps` API group, in the release namespace.

Each Fleet pod needs a service account of its own, because the platform backend accepts each account's tokens from one Deployment only: keep `fleet.apiServer.serviceAccount.create` and `fleet.queue.serviceAccount.create` at `true`, or name a different account you created for each. The platform backend needs one too while the chart creates its ClusterRoleBinding, and it must keep `platformBackend.serviceAccount.automountServiceAccountToken=true`. The chart refuses to render otherwise.

Systems that check the tokens, such as an egress gateway, fetch the public keys from `https://<config.hostname>[/<config.basePath>]/api/v1/agent-auth/.well-known/jwks.json`. They should check each token's issuer (`https://<config.hostname>[/<config.basePath>]/api/v1/agent-auth`), its `typ` header (`at+jwt`) and its audience. Set `fleet.agentAccessToken.egressAudience` to the audience your gateway expects. Fleet then sends a token for that audience on its model and tool requests.

To rotate the RSA key, append the new key after the old one and upgrade: it is published but does not sign yet. Once the systems that check the tokens have fetched it, move it before the old one and upgrade again; the first RSA key after key 0 signs. Remove the old key once the last tokens it signed have expired; tokens last 5 minutes. With the chart's managed Secret, an upgrade restarts the platform backend. With your own Secret, restart it yourself (`kubectl rollout restart`).

## Pod identity for LangSmith Deployments

`config.deployment.podIdentityEnabled` defaults to `false`. Set it to `true` to give each standalone LangSmith Deployment its own service account and pod token. The platform backend checks the pod token with the Kubernetes TokenReview API and trades it for short-lived agent access tokens.

**Coordinated upgrade required:** turn it on only with a platform backend image that reviews the pod tokens of any LangSmith Deployment, not only Fleet's.

It needs `config.deployment.enabled=true`, `operator.enabled=true`, `config.deployment.extraManifestsEnabled=true`, `config.hostname` and an RSA key after key 0 in `config.signingJwks`. The platform backend needs a service account of its own. Deployments must run in the release namespace, because the platform backend gives no tokens to pods in other namespaces. So the chart refuses `config.deployment.namespaces` entries outside it. From langgraph-api 0.19.0, an Agent Server checks its token when a run starts.

The chart creates the same platform backend roles as for Fleet's tokens. To grant them yourself, set `platformBackend.rbac.create=false` and grant the permissions listed in the Fleet section above.

A deployment gets its service account and pod token at its next deploy, so redeploy existing deployments after you turn this on.

## General parameters

| Key | Type | Default | Description |
|-----|------|---------|-------------|
| askEngine.apiServer.autoscaling.enabled | bool | `false` |  |
| askEngine.apiServer.autoscaling.keda.cooldownPeriod | int | `300` |  |
| askEngine.apiServer.autoscaling.keda.enabled | bool | `false` |  |
| askEngine.apiServer.autoscaling.keda.pollingInterval | int | `30` |  |
| askEngine.apiServer.autoscaling.keda.scaleDownStabilizationWindowSeconds | int | `300` |  |
| askEngine.apiServer.autoscaling.maxReplicas | int | `5` |  |
| askEngine.apiServer.autoscaling.minReplicas | int | `1` |  |
| askEngine.apiServer.autoscaling.targetCPUUtilizationPercentage | int | `80` |  |
| askEngine.apiServer.containerPort | int | `8000` |  |
| askEngine.apiServer.deployment.affinity | object | `{}` |  |
| askEngine.apiServer.deployment.annotations | object | `{}` |  |
| askEngine.apiServer.deployment.envFrom | list | `[]` |  |
| askEngine.apiServer.deployment.extraEnv | list | `[]` |  |
| askEngine.apiServer.deployment.initContainers | list | `[]` |  |
| askEngine.apiServer.deployment.labels | object | `{}` |  |
| askEngine.apiServer.deployment.lifecycle | object | `{}` |  |
| askEngine.apiServer.deployment.livenessProbe.failureThreshold | int | `6` |  |
| askEngine.apiServer.deployment.livenessProbe.httpGet.path | string | `"/ok?check_db=0"` |  |
| askEngine.apiServer.deployment.livenessProbe.httpGet.port | int | `8000` |  |
| askEngine.apiServer.deployment.livenessProbe.periodSeconds | int | `10` |  |
| askEngine.apiServer.deployment.livenessProbe.timeoutSeconds | int | `1` |  |
| askEngine.apiServer.deployment.nodeSelector | object | `{}` |  |
| askEngine.apiServer.deployment.podSecurityContext | object | `{}` |  |
| askEngine.apiServer.deployment.priorityClassName | string | `""` |  |
| askEngine.apiServer.deployment.readinessProbe.failureThreshold | int | `3` |  |
| askEngine.apiServer.deployment.readinessProbe.httpGet.path | string | `"/ok?check_db=0"` |  |
| askEngine.apiServer.deployment.readinessProbe.httpGet.port | int | `8000` |  |
| askEngine.apiServer.deployment.readinessProbe.periodSeconds | int | `10` |  |
| askEngine.apiServer.deployment.readinessProbe.timeoutSeconds | int | `1` |  |
| askEngine.apiServer.deployment.replicaCount | int | `1` |  |
| askEngine.apiServer.deployment.resources | object | `{}` |  |
| askEngine.apiServer.deployment.securityContext | object | `{}` |  |
| askEngine.apiServer.deployment.sidecars | list | `[]` |  |
| askEngine.apiServer.deployment.startupProbe.failureThreshold | int | `6` |  |
| askEngine.apiServer.deployment.startupProbe.httpGet.path | string | `"/ok?check_db=1"` |  |
| askEngine.apiServer.deployment.startupProbe.httpGet.port | int | `8000` |  |
| askEngine.apiServer.deployment.startupProbe.periodSeconds | int | `10` |  |
| askEngine.apiServer.deployment.startupProbe.timeoutSeconds | int | `1` |  |
| askEngine.apiServer.deployment.terminationGracePeriodSeconds | int | `30` |  |
| askEngine.apiServer.deployment.tolerations | list | `[]` |  |
| askEngine.apiServer.deployment.volumeMounts | list | `[]` |  |
| askEngine.apiServer.deployment.volumes | list | `[]` |  |
| askEngine.apiServer.name | string | `"api-server"` |  |
| askEngine.apiServer.pdb.enabled | bool | `false` |  |
| askEngine.apiServer.pdb.minAvailable | int | `1` |  |
| askEngine.apiServer.service.annotations | object | `{}` |  |
| askEngine.apiServer.service.httpPort | int | `80` |  |
| askEngine.apiServer.service.labels | object | `{}` |  |
| askEngine.apiServer.service.type | string | `"ClusterIP"` |  |
| askEngine.apiServer.serviceAccount.annotations | object | `{}` |  |
| askEngine.apiServer.serviceAccount.automountServiceAccountToken | bool | `true` |  |
| askEngine.apiServer.serviceAccount.create | bool | `true` |  |
| askEngine.apiServer.serviceAccount.labels | object | `{}` |  |
| askEngine.apiServer.serviceAccount.name | string | `""` |  |
| askEngine.enabled | bool | `false` | Runs LangSmith Chat (ask-engine). Needs config.hostname and polly.encryptionKey. |
| askEngine.namePrefix | string | `"ask-engine"` |  |
| askEngine.postgres.containerPort | int | `5432` |  |
| askEngine.postgres.external.connectionUrl | string | `""` |  |
| askEngine.postgres.external.database | string | `"postgres"` |  |
| askEngine.postgres.external.enabled | bool | `false` |  |
| askEngine.postgres.external.existingSecretName | string | `""` |  |
| askEngine.postgres.external.host | string | `""` |  |
| askEngine.postgres.external.iamProvider | string | `""` |  |
| askEngine.postgres.external.password | string | `"postgres"` |  |
| askEngine.postgres.external.port | string | `"5432"` |  |
| askEngine.postgres.external.schema | string | `"public"` |  |
| askEngine.postgres.external.user | string | `"postgres"` |  |
| askEngine.postgres.name | string | `"postgres"` |  |
| askEngine.postgres.pdb.enabled | bool | `false` |  |
| askEngine.postgres.pdb.minAvailable | int | `1` |  |
| askEngine.postgres.service.annotations | object | `{}` |  |
| askEngine.postgres.service.labels | object | `{}` |  |
| askEngine.postgres.service.port | int | `5432` |  |
| askEngine.postgres.service.type | string | `"ClusterIP"` |  |
| askEngine.postgres.serviceAccount.annotations | object | `{}` |  |
| askEngine.postgres.serviceAccount.automountServiceAccountToken | bool | `true` |  |
| askEngine.postgres.serviceAccount.create | bool | `true` |  |
| askEngine.postgres.serviceAccount.labels | object | `{}` |  |
| askEngine.postgres.serviceAccount.name | string | `""` |  |
| askEngine.postgres.statefulSet.affinity | object | `{}` |  |
| askEngine.postgres.statefulSet.annotations | object | `{}` |  |
| askEngine.postgres.statefulSet.command | list | `[]` |  |
| askEngine.postgres.statefulSet.extraContainerConfig | object | `{}` |  |
| askEngine.postgres.statefulSet.extraEnv | list | `[]` |  |
| askEngine.postgres.statefulSet.labels | object | `{}` |  |
| askEngine.postgres.statefulSet.lifecycle | object | `{}` |  |
| askEngine.postgres.statefulSet.nodeSelector | object | `{}` |  |
| askEngine.postgres.statefulSet.persistence.enabled | bool | `true` |  |
| askEngine.postgres.statefulSet.persistence.size | string | `"8Gi"` |  |
| askEngine.postgres.statefulSet.persistence.storageClassName | string | `""` |  |
| askEngine.postgres.statefulSet.persistentVolumeClaimRetentionPolicy | object | `{}` |  |
| askEngine.postgres.statefulSet.podSecurityContext | object | `{}` |  |
| askEngine.postgres.statefulSet.priorityClassName | string | `""` |  |
| askEngine.postgres.statefulSet.resources | object | `{}` |  |
| askEngine.postgres.statefulSet.securityContext | object | `{}` |  |
| askEngine.postgres.statefulSet.sidecars | list | `[]` |  |
| askEngine.postgres.statefulSet.terminationGracePeriodSeconds | int | `30` |  |
| askEngine.postgres.statefulSet.tolerations | list | `[]` |  |
| askEngine.postgres.statefulSet.updateStrategy | object | `{}` | Optional StatefulSet update strategy for the in-chart ask-engine PostgreSQL instance. Leave unset to keep the Kubernetes default RollingUpdate behavior. |
| askEngine.postgres.statefulSet.volumeMounts | list | `[]` |  |
| askEngine.postgres.statefulSet.volumes | list | `[]` |  |
| askEngine.queue.autoscaling.enabled | bool | `false` |  |
| askEngine.queue.autoscaling.keda.cooldownPeriod | int | `300` |  |
| askEngine.queue.autoscaling.keda.enabled | bool | `false` |  |
| askEngine.queue.autoscaling.keda.pollingInterval | int | `30` |  |
| askEngine.queue.autoscaling.keda.scaleDownStabilizationWindowSeconds | int | `300` |  |
| askEngine.queue.autoscaling.maxReplicas | int | `5` |  |
| askEngine.queue.autoscaling.minReplicas | int | `1` |  |
| askEngine.queue.autoscaling.targetCPUUtilizationPercentage | int | `80` |  |
| askEngine.queue.containerPort | int | `8000` |  |
| askEngine.queue.deployment.affinity | object | `{}` |  |
| askEngine.queue.deployment.annotations | object | `{}` |  |
| askEngine.queue.deployment.envFrom | list | `[]` |  |
| askEngine.queue.deployment.extraEnv | list | `[]` |  |
| askEngine.queue.deployment.labels | object | `{}` |  |
| askEngine.queue.deployment.lifecycle | object | `{}` |  |
| askEngine.queue.deployment.livenessProbe.failureThreshold | int | `6` |  |
| askEngine.queue.deployment.livenessProbe.httpGet.path | string | `"/ok"` |  |
| askEngine.queue.deployment.livenessProbe.httpGet.port | int | `8000` |  |
| askEngine.queue.deployment.livenessProbe.periodSeconds | int | `10` |  |
| askEngine.queue.deployment.livenessProbe.timeoutSeconds | int | `1` |  |
| askEngine.queue.deployment.nodeSelector | object | `{}` |  |
| askEngine.queue.deployment.podSecurityContext | object | `{}` |  |
| askEngine.queue.deployment.priorityClassName | string | `""` |  |
| askEngine.queue.deployment.readinessProbe.failureThreshold | int | `6` |  |
| askEngine.queue.deployment.readinessProbe.httpGet.path | string | `"/ok"` |  |
| askEngine.queue.deployment.readinessProbe.httpGet.port | int | `8000` |  |
| askEngine.queue.deployment.readinessProbe.periodSeconds | int | `10` |  |
| askEngine.queue.deployment.readinessProbe.timeoutSeconds | int | `1` |  |
| askEngine.queue.deployment.replicaCount | int | `1` |  |
| askEngine.queue.deployment.resources | object | `{}` |  |
| askEngine.queue.deployment.securityContext | object | `{}` |  |
| askEngine.queue.deployment.sidecars | list | `[]` |  |
| askEngine.queue.deployment.startupProbe.failureThreshold | int | `6` |  |
| askEngine.queue.deployment.startupProbe.httpGet.path | string | `"/ok"` |  |
| askEngine.queue.deployment.startupProbe.httpGet.port | int | `8000` |  |
| askEngine.queue.deployment.startupProbe.periodSeconds | int | `10` |  |
| askEngine.queue.deployment.startupProbe.timeoutSeconds | int | `1` |  |
| askEngine.queue.deployment.terminationGracePeriodSeconds | int | `30` |  |
| askEngine.queue.deployment.tolerations | list | `[]` |  |
| askEngine.queue.deployment.volumeMounts | list | `[]` |  |
| askEngine.queue.deployment.volumes | list | `[]` |  |
| askEngine.queue.enabled | bool | `true` |  |
| askEngine.queue.name | string | `"queue"` |  |
| askEngine.queue.numberOfJobsPerWorker | int | `10` |  |
| askEngine.queue.pdb.enabled | bool | `false` |  |
| askEngine.queue.pdb.minAvailable | int | `1` |  |
| askEngine.queue.serviceAccount.annotations | object | `{}` |  |
| askEngine.queue.serviceAccount.automountServiceAccountToken | bool | `true` |  |
| askEngine.queue.serviceAccount.create | bool | `true` |  |
| askEngine.queue.serviceAccount.labels | object | `{}` |  |
| askEngine.queue.serviceAccount.name | string | `""` |  |
| askEngine.redis.containerPort | int | `6379` |  |
| askEngine.redis.external.connectionUrl | string | `""` |  |
| askEngine.redis.external.enabled | bool | `false` |  |
| askEngine.redis.external.existingSecretName | string | `""` |  |
| askEngine.redis.external.iamProvider | string | `""` |  |
| askEngine.redis.name | string | `"redis"` |  |
| askEngine.redis.pdb.enabled | bool | `false` |  |
| askEngine.redis.pdb.minAvailable | int | `1` |  |
| askEngine.redis.service.annotations | object | `{}` |  |
| askEngine.redis.service.labels | object | `{}` |  |
| askEngine.redis.service.port | int | `6379` |  |
| askEngine.redis.service.type | string | `"ClusterIP"` |  |
| askEngine.redis.serviceAccount.annotations | object | `{}` |  |
| askEngine.redis.serviceAccount.automountServiceAccountToken | bool | `true` |  |
| askEngine.redis.serviceAccount.create | bool | `true` |  |
| askEngine.redis.serviceAccount.labels | object | `{}` |  |
| askEngine.redis.serviceAccount.name | string | `""` |  |
| askEngine.redis.statefulSet.affinity | object | `{}` |  |
| askEngine.redis.statefulSet.annotations | object | `{}` |  |
| askEngine.redis.statefulSet.command | list | `[]` |  |
| askEngine.redis.statefulSet.extraContainerConfig | object | `{}` |  |
| askEngine.redis.statefulSet.extraEnv | list | `[]` |  |
| askEngine.redis.statefulSet.labels | object | `{}` |  |
| askEngine.redis.statefulSet.lifecycle | object | `{}` |  |
| askEngine.redis.statefulSet.nodeSelector | object | `{}` |  |
| askEngine.redis.statefulSet.persistence.enabled | bool | `true` |  |
| askEngine.redis.statefulSet.persistence.size | string | `"8Gi"` |  |
| askEngine.redis.statefulSet.persistence.storageClassName | string | `""` |  |
| askEngine.redis.statefulSet.persistentVolumeClaimRetentionPolicy | object | `{}` |  |
| askEngine.redis.statefulSet.podSecurityContext | object | `{}` |  |
| askEngine.redis.statefulSet.priorityClassName | string | `""` |  |
| askEngine.redis.statefulSet.resources | object | `{}` |  |
| askEngine.redis.statefulSet.securityContext | object | `{}` |  |
| askEngine.redis.statefulSet.sidecars | list | `[]` |  |
| askEngine.redis.statefulSet.terminationGracePeriodSeconds | int | `30` |  |
| askEngine.redis.statefulSet.tolerations | list | `[]` |  |
| askEngine.redis.statefulSet.updateStrategy | object | `{}` | Optional StatefulSet update strategy for the in-chart ask-engine Redis instance. Leave unset to keep the Kubernetes default RollingUpdate behavior. |
| askEngine.redis.statefulSet.volumeMounts | list | `[]` |  |
| askEngine.redis.statefulSet.volumes | list | `[]` |  |
| clusterDomain | string | `"cluster.local"` | Kubernetes cluster domain. Only change if not using 'cluster.local' |
| commonAnnotations | object | `{}` | Annotations that will be applied to all resources created by the chart |
| commonDnsConfig | object | `{"options":[{"name":"ndots","value":"4"}]}` | Set to null to disable and use Kubernetes defaults (ndots: 5). |
| commonEnv | list | `[]` | Common environment variables that will be applied to all deployments/statefulsets except for the playground/aceBackend services (which are sandboxed). Be careful not to override values already specified by the chart. |
| commonInitContainers | list | `[]` | Common init containers added to all deployments/statefulsets except for the playground/aceBackend services (which are sandboxed). |
| commonLabels | object | `{}` | Labels that will be applied to all resources created by the chart |
| commonPodAnnotations | object | `{}` | Annotations that will be applied to all pods created by the chart |
| commonPodSecurityContext | object | `{}` | Common pod security context applied to all pods. Component-specific podSecurityContext values will be merged on top of this (component values take precedence). |
| commonVolumeMounts | list | `[]` | Common volume mounts added to all deployments/statefulsets except for the playground/aceBackend services (which are sandboxed). |
| commonVolumes | list | `[]` | Common volumes added to all deployments/statefulsets except for the playground/aceBackend services (which are sandboxed). |
| engine.enabled | bool | `false` | Enable the LangSmith Engine. See the Engine section of this README for what it requires. |
| engine.encryptionKey | string | `""` | Fernet key for the payloads smith-go passes to the Engine. Required when engine.enabled, and must match smith-go's ISSUES_AGENT_ENCRYPTION_KEY. |
| engine.encryptionKeyPrevious | string | `""` |  |
| engine.intelligenceBaseUrl | string | `"https://beacon.langchain.com/intelligence"` | LangSmith Intelligence endpoint, authenticated with the license key. Engine reports usage on your own model providers here. The default records usage only; to also run Engine on LangSmith Intelligence's models, use https://beacon.aws.langchain.com/intelligence and select LangSmith Intelligence under Settings > Engine > Model providers. Air-gapped installs with an offline license set this to "" and send Engine usage from Settings > Usage export. |
| engine.sandboxTenantId | string | `""` | Workspace that owns Engine sandboxes. Optional: smith-go resolves the install's workspace unless there is more than one non-personal org. Prefer one reserved for the Engine — its sandboxes are visible to anyone with access to it. |
| engine.skipSandboxValidation | bool | `false` | Skip Engine's requirement for sandboxes.enabled in BYOC deployments, where sandboxes are managed outside this Helm release. |
| engine.usageSigningSecret | string | `""` | Dedicated HS256 secret for Engine usage reports sent to smith-go. Use at least 32 random characters. With config.existingSecretName, add the key engine_usage_signing_secret to that Secret instead. |
| engine.workloadIdentityProviders | list | `[]` | Model providers Engine can call with its pods' cloud identity instead of credentials saved in Settings > Engine > Model providers: any of bedrock, vertex, azure. A listed provider counts as configured without credentials, so any organization admin can select it. Grant the identity through engineInsightsAgent.apiServer.serviceAccount.annotations and engineInsightsAgent.queue.serviceAccount.annotations, scoped to the models Engine uses. |
| engineInsightsAgent.apiServer.autoscaling.enabled | bool | `false` |  |
| engineInsightsAgent.apiServer.autoscaling.keda.cooldownPeriod | int | `300` |  |
| engineInsightsAgent.apiServer.autoscaling.keda.enabled | bool | `false` |  |
| engineInsightsAgent.apiServer.autoscaling.keda.pollingInterval | int | `30` |  |
| engineInsightsAgent.apiServer.autoscaling.keda.scaleDownStabilizationWindowSeconds | int | `300` |  |
| engineInsightsAgent.apiServer.autoscaling.maxReplicas | int | `5` |  |
| engineInsightsAgent.apiServer.autoscaling.minReplicas | int | `1` |  |
| engineInsightsAgent.apiServer.autoscaling.targetCPUUtilizationPercentage | int | `80` |  |
| engineInsightsAgent.apiServer.containerPort | int | `8000` |  |
| engineInsightsAgent.apiServer.deployment.affinity | object | `{}` |  |
| engineInsightsAgent.apiServer.deployment.annotations | object | `{}` |  |
| engineInsightsAgent.apiServer.deployment.envFrom | list | `[]` |  |
| engineInsightsAgent.apiServer.deployment.extraEnv | list | `[]` |  |
| engineInsightsAgent.apiServer.deployment.initContainers | list | `[]` |  |
| engineInsightsAgent.apiServer.deployment.labels | object | `{}` |  |
| engineInsightsAgent.apiServer.deployment.lifecycle | object | `{}` |  |
| engineInsightsAgent.apiServer.deployment.livenessProbe.exec | string | `nil` |  |
| engineInsightsAgent.apiServer.deployment.livenessProbe.failureThreshold | int | `6` |  |
| engineInsightsAgent.apiServer.deployment.livenessProbe.httpGet.path | string | `"/ok?check_db=0"` |  |
| engineInsightsAgent.apiServer.deployment.livenessProbe.httpGet.port | int | `8000` |  |
| engineInsightsAgent.apiServer.deployment.livenessProbe.periodSeconds | int | `10` |  |
| engineInsightsAgent.apiServer.deployment.livenessProbe.timeoutSeconds | int | `1` |  |
| engineInsightsAgent.apiServer.deployment.nodeSelector | object | `{}` |  |
| engineInsightsAgent.apiServer.deployment.podSecurityContext | object | `{}` |  |
| engineInsightsAgent.apiServer.deployment.priorityClassName | string | `""` |  |
| engineInsightsAgent.apiServer.deployment.readinessProbe.exec | string | `nil` |  |
| engineInsightsAgent.apiServer.deployment.readinessProbe.failureThreshold | int | `3` |  |
| engineInsightsAgent.apiServer.deployment.readinessProbe.httpGet.path | string | `"/ok?check_db=0"` |  |
| engineInsightsAgent.apiServer.deployment.readinessProbe.httpGet.port | int | `8000` |  |
| engineInsightsAgent.apiServer.deployment.readinessProbe.periodSeconds | int | `10` |  |
| engineInsightsAgent.apiServer.deployment.readinessProbe.timeoutSeconds | int | `1` |  |
| engineInsightsAgent.apiServer.deployment.replicaCount | int | `1` |  |
| engineInsightsAgent.apiServer.deployment.resources | object | `{}` |  |
| engineInsightsAgent.apiServer.deployment.securityContext | object | `{}` |  |
| engineInsightsAgent.apiServer.deployment.sidecars | list | `[]` |  |
| engineInsightsAgent.apiServer.deployment.startupProbe.exec | string | `nil` |  |
| engineInsightsAgent.apiServer.deployment.startupProbe.failureThreshold | int | `30` |  |
| engineInsightsAgent.apiServer.deployment.startupProbe.httpGet.path | string | `"/ok?check_db=1"` |  |
| engineInsightsAgent.apiServer.deployment.startupProbe.httpGet.port | int | `8000` |  |
| engineInsightsAgent.apiServer.deployment.startupProbe.periodSeconds | int | `10` |  |
| engineInsightsAgent.apiServer.deployment.startupProbe.timeoutSeconds | int | `1` |  |
| engineInsightsAgent.apiServer.deployment.terminationGracePeriodSeconds | int | `30` |  |
| engineInsightsAgent.apiServer.deployment.tolerations | list | `[]` |  |
| engineInsightsAgent.apiServer.deployment.volumeMounts | list | `[]` |  |
| engineInsightsAgent.apiServer.deployment.volumes | list | `[]` |  |
| engineInsightsAgent.apiServer.name | string | `"api-server"` |  |
| engineInsightsAgent.apiServer.pdb.enabled | bool | `false` |  |
| engineInsightsAgent.apiServer.pdb.minAvailable | int | `1` |  |
| engineInsightsAgent.apiServer.service.annotations | object | `{}` |  |
| engineInsightsAgent.apiServer.service.httpPort | int | `80` |  |
| engineInsightsAgent.apiServer.service.labels | object | `{}` |  |
| engineInsightsAgent.apiServer.service.type | string | `"ClusterIP"` |  |
| engineInsightsAgent.apiServer.serviceAccount.annotations | object | `{}` |  |
| engineInsightsAgent.apiServer.serviceAccount.automountServiceAccountToken | bool | `true` |  |
| engineInsightsAgent.apiServer.serviceAccount.create | bool | `true` |  |
| engineInsightsAgent.apiServer.serviceAccount.labels | object | `{}` |  |
| engineInsightsAgent.apiServer.serviceAccount.name | string | `""` |  |
| engineInsightsAgent.namePrefix | string | `"standalone-insights"` |  |
| engineInsightsAgent.postgres.containerPort | int | `5432` |  |
| engineInsightsAgent.postgres.external.connectionUrl | string | `""` |  |
| engineInsightsAgent.postgres.external.database | string | `"postgres"` |  |
| engineInsightsAgent.postgres.external.enabled | bool | `false` |  |
| engineInsightsAgent.postgres.external.existingSecretName | string | `""` |  |
| engineInsightsAgent.postgres.external.host | string | `""` |  |
| engineInsightsAgent.postgres.external.iamProvider | string | `""` |  |
| engineInsightsAgent.postgres.external.password | string | `"postgres"` |  |
| engineInsightsAgent.postgres.external.port | string | `"5432"` |  |
| engineInsightsAgent.postgres.external.schema | string | `"public"` |  |
| engineInsightsAgent.postgres.external.user | string | `"postgres"` |  |
| engineInsightsAgent.postgres.name | string | `"postgres"` |  |
| engineInsightsAgent.postgres.pdb.enabled | bool | `false` |  |
| engineInsightsAgent.postgres.pdb.minAvailable | int | `1` |  |
| engineInsightsAgent.postgres.service.annotations | object | `{}` |  |
| engineInsightsAgent.postgres.service.labels | object | `{}` |  |
| engineInsightsAgent.postgres.service.port | int | `5432` |  |
| engineInsightsAgent.postgres.service.type | string | `"ClusterIP"` |  |
| engineInsightsAgent.postgres.serviceAccount.annotations | object | `{}` |  |
| engineInsightsAgent.postgres.serviceAccount.automountServiceAccountToken | bool | `true` |  |
| engineInsightsAgent.postgres.serviceAccount.create | bool | `true` |  |
| engineInsightsAgent.postgres.serviceAccount.labels | object | `{}` |  |
| engineInsightsAgent.postgres.serviceAccount.name | string | `""` |  |
| engineInsightsAgent.postgres.statefulSet.affinity | object | `{}` |  |
| engineInsightsAgent.postgres.statefulSet.annotations | object | `{}` |  |
| engineInsightsAgent.postgres.statefulSet.command | list | `[]` |  |
| engineInsightsAgent.postgres.statefulSet.extraContainerConfig | object | `{}` |  |
| engineInsightsAgent.postgres.statefulSet.extraEnv | list | `[]` |  |
| engineInsightsAgent.postgres.statefulSet.labels | object | `{}` |  |
| engineInsightsAgent.postgres.statefulSet.lifecycle | object | `{}` |  |
| engineInsightsAgent.postgres.statefulSet.nodeSelector | object | `{}` |  |
| engineInsightsAgent.postgres.statefulSet.persistence.enabled | bool | `true` |  |
| engineInsightsAgent.postgres.statefulSet.persistence.size | string | `"8Gi"` |  |
| engineInsightsAgent.postgres.statefulSet.persistence.storageClassName | string | `""` |  |
| engineInsightsAgent.postgres.statefulSet.persistentVolumeClaimRetentionPolicy | object | `{}` |  |
| engineInsightsAgent.postgres.statefulSet.podSecurityContext | object | `{}` |  |
| engineInsightsAgent.postgres.statefulSet.priorityClassName | string | `""` |  |
| engineInsightsAgent.postgres.statefulSet.resources | object | `{}` |  |
| engineInsightsAgent.postgres.statefulSet.securityContext | object | `{}` |  |
| engineInsightsAgent.postgres.statefulSet.sidecars | list | `[]` |  |
| engineInsightsAgent.postgres.statefulSet.terminationGracePeriodSeconds | int | `30` |  |
| engineInsightsAgent.postgres.statefulSet.tolerations | list | `[]` |  |
| engineInsightsAgent.postgres.statefulSet.updateStrategy | object | `{}` | Optional StatefulSet update strategy for the in-chart Insights PostgreSQL instance. Leave unset to keep the Kubernetes default RollingUpdate behavior. |
| engineInsightsAgent.postgres.statefulSet.volumeMounts | list | `[]` |  |
| engineInsightsAgent.postgres.statefulSet.volumes | list | `[]` |  |
| engineInsightsAgent.queue.autoscaling.enabled | bool | `false` |  |
| engineInsightsAgent.queue.autoscaling.keda.cooldownPeriod | int | `300` |  |
| engineInsightsAgent.queue.autoscaling.keda.enabled | bool | `false` |  |
| engineInsightsAgent.queue.autoscaling.keda.pollingInterval | int | `30` |  |
| engineInsightsAgent.queue.autoscaling.keda.scaleDownStabilizationWindowSeconds | int | `300` |  |
| engineInsightsAgent.queue.autoscaling.maxReplicas | int | `5` |  |
| engineInsightsAgent.queue.autoscaling.minReplicas | int | `1` |  |
| engineInsightsAgent.queue.autoscaling.targetCPUUtilizationPercentage | int | `80` |  |
| engineInsightsAgent.queue.containerPort | int | `8000` |  |
| engineInsightsAgent.queue.deployment.affinity | object | `{}` |  |
| engineInsightsAgent.queue.deployment.annotations | object | `{}` |  |
| engineInsightsAgent.queue.deployment.envFrom | list | `[]` |  |
| engineInsightsAgent.queue.deployment.extraEnv | list | `[]` |  |
| engineInsightsAgent.queue.deployment.labels | object | `{}` |  |
| engineInsightsAgent.queue.deployment.lifecycle | object | `{}` |  |
| engineInsightsAgent.queue.deployment.livenessProbe.failureThreshold | int | `6` |  |
| engineInsightsAgent.queue.deployment.livenessProbe.httpGet.path | string | `"/ok"` |  |
| engineInsightsAgent.queue.deployment.livenessProbe.httpGet.port | int | `8000` |  |
| engineInsightsAgent.queue.deployment.livenessProbe.periodSeconds | int | `10` |  |
| engineInsightsAgent.queue.deployment.livenessProbe.timeoutSeconds | int | `1` |  |
| engineInsightsAgent.queue.deployment.nodeSelector | object | `{}` |  |
| engineInsightsAgent.queue.deployment.podSecurityContext | object | `{}` |  |
| engineInsightsAgent.queue.deployment.priorityClassName | string | `""` |  |
| engineInsightsAgent.queue.deployment.readinessProbe.failureThreshold | int | `6` |  |
| engineInsightsAgent.queue.deployment.readinessProbe.httpGet.path | string | `"/ok"` |  |
| engineInsightsAgent.queue.deployment.readinessProbe.httpGet.port | int | `8000` |  |
| engineInsightsAgent.queue.deployment.readinessProbe.periodSeconds | int | `10` |  |
| engineInsightsAgent.queue.deployment.readinessProbe.timeoutSeconds | int | `1` |  |
| engineInsightsAgent.queue.deployment.replicaCount | int | `1` |  |
| engineInsightsAgent.queue.deployment.resources | object | `{}` |  |
| engineInsightsAgent.queue.deployment.securityContext | object | `{}` |  |
| engineInsightsAgent.queue.deployment.sidecars | list | `[]` |  |
| engineInsightsAgent.queue.deployment.startupProbe.failureThreshold | int | `30` |  |
| engineInsightsAgent.queue.deployment.startupProbe.httpGet.path | string | `"/ok"` |  |
| engineInsightsAgent.queue.deployment.startupProbe.httpGet.port | int | `8000` |  |
| engineInsightsAgent.queue.deployment.startupProbe.periodSeconds | int | `10` |  |
| engineInsightsAgent.queue.deployment.startupProbe.timeoutSeconds | int | `1` |  |
| engineInsightsAgent.queue.deployment.terminationGracePeriodSeconds | int | `30` |  |
| engineInsightsAgent.queue.deployment.tolerations | list | `[]` |  |
| engineInsightsAgent.queue.deployment.volumeMounts | list | `[]` |  |
| engineInsightsAgent.queue.deployment.volumes | list | `[]` |  |
| engineInsightsAgent.queue.enabled | bool | `true` |  |
| engineInsightsAgent.queue.name | string | `"queue"` |  |
| engineInsightsAgent.queue.numberOfJobsPerWorker | int | `10` |  |
| engineInsightsAgent.queue.pdb.enabled | bool | `false` |  |
| engineInsightsAgent.queue.pdb.minAvailable | int | `1` |  |
| engineInsightsAgent.queue.serviceAccount.annotations | object | `{}` |  |
| engineInsightsAgent.queue.serviceAccount.automountServiceAccountToken | bool | `true` |  |
| engineInsightsAgent.queue.serviceAccount.create | bool | `true` |  |
| engineInsightsAgent.queue.serviceAccount.labels | object | `{}` |  |
| engineInsightsAgent.queue.serviceAccount.name | string | `""` |  |
| engineInsightsAgent.redis.containerPort | int | `6379` |  |
| engineInsightsAgent.redis.external.connectionUrl | string | `""` |  |
| engineInsightsAgent.redis.external.enabled | bool | `false` |  |
| engineInsightsAgent.redis.external.existingSecretName | string | `""` |  |
| engineInsightsAgent.redis.external.iamProvider | string | `""` |  |
| engineInsightsAgent.redis.name | string | `"redis"` |  |
| engineInsightsAgent.redis.pdb.enabled | bool | `false` |  |
| engineInsightsAgent.redis.pdb.minAvailable | int | `1` |  |
| engineInsightsAgent.redis.service.annotations | object | `{}` |  |
| engineInsightsAgent.redis.service.labels | object | `{}` |  |
| engineInsightsAgent.redis.service.port | int | `6379` |  |
| engineInsightsAgent.redis.service.type | string | `"ClusterIP"` |  |
| engineInsightsAgent.redis.serviceAccount.annotations | object | `{}` |  |
| engineInsightsAgent.redis.serviceAccount.automountServiceAccountToken | bool | `true` |  |
| engineInsightsAgent.redis.serviceAccount.create | bool | `true` |  |
| engineInsightsAgent.redis.serviceAccount.labels | object | `{}` |  |
| engineInsightsAgent.redis.serviceAccount.name | string | `""` |  |
| engineInsightsAgent.redis.statefulSet.affinity | object | `{}` |  |
| engineInsightsAgent.redis.statefulSet.annotations | object | `{}` |  |
| engineInsightsAgent.redis.statefulSet.command | list | `[]` |  |
| engineInsightsAgent.redis.statefulSet.extraContainerConfig | object | `{}` |  |
| engineInsightsAgent.redis.statefulSet.extraEnv | list | `[]` |  |
| engineInsightsAgent.redis.statefulSet.labels | object | `{}` |  |
| engineInsightsAgent.redis.statefulSet.lifecycle | object | `{}` |  |
| engineInsightsAgent.redis.statefulSet.nodeSelector | object | `{}` |  |
| engineInsightsAgent.redis.statefulSet.persistence.enabled | bool | `true` |  |
| engineInsightsAgent.redis.statefulSet.persistence.size | string | `"8Gi"` |  |
| engineInsightsAgent.redis.statefulSet.persistence.storageClassName | string | `""` |  |
| engineInsightsAgent.redis.statefulSet.persistentVolumeClaimRetentionPolicy | object | `{}` |  |
| engineInsightsAgent.redis.statefulSet.podSecurityContext | object | `{}` |  |
| engineInsightsAgent.redis.statefulSet.priorityClassName | string | `""` |  |
| engineInsightsAgent.redis.statefulSet.resources | object | `{}` |  |
| engineInsightsAgent.redis.statefulSet.securityContext | object | `{}` |  |
| engineInsightsAgent.redis.statefulSet.sidecars | list | `[]` |  |
| engineInsightsAgent.redis.statefulSet.terminationGracePeriodSeconds | int | `30` |  |
| engineInsightsAgent.redis.statefulSet.tolerations | list | `[]` |  |
| engineInsightsAgent.redis.statefulSet.updateStrategy | object | `{}` | Optional StatefulSet update strategy for the in-chart Insights Redis instance. Leave unset to keep the Kubernetes default RollingUpdate behavior. |
| engineInsightsAgent.redis.statefulSet.volumeMounts | list | `[]` |  |
| engineInsightsAgent.redis.statefulSet.volumes | list | `[]` |  |
| fleet.agentAccessToken.egressAudience | string | `""` | Audience that your egress gateway checks in agent access tokens. Optional. |
| fleet.agentAccessToken.enabled | bool | `false` | Give Fleet's pods signed agent access tokens. Each pod trades its Kubernetes service account token for short-lived tokens that name the agent and the user. Needs `config.hostname` and an RSA key after key 0 in `config.signingJwks`. See the Fleet agent access tokens section. |
| fleet.apiServer.autoscaling.enabled | bool | `false` |  |
| fleet.apiServer.autoscaling.keda.cooldownPeriod | int | `300` |  |
| fleet.apiServer.autoscaling.keda.enabled | bool | `false` |  |
| fleet.apiServer.autoscaling.keda.pollingInterval | int | `30` |  |
| fleet.apiServer.autoscaling.keda.scaleDownStabilizationWindowSeconds | int | `300` |  |
| fleet.apiServer.autoscaling.maxReplicas | int | `5` |  |
| fleet.apiServer.autoscaling.minReplicas | int | `1` |  |
| fleet.apiServer.autoscaling.targetCPUUtilizationPercentage | int | `80` |  |
| fleet.apiServer.containerPort | int | `8000` |  |
| fleet.apiServer.deployment.affinity | object | `{}` |  |
| fleet.apiServer.deployment.annotations | object | `{}` |  |
| fleet.apiServer.deployment.envFrom | list | `[]` |  |
| fleet.apiServer.deployment.extraEnv | list | `[]` |  |
| fleet.apiServer.deployment.initContainers | list | `[]` |  |
| fleet.apiServer.deployment.labels | object | `{}` |  |
| fleet.apiServer.deployment.lifecycle | object | `{}` |  |
| fleet.apiServer.deployment.livenessProbe.failureThreshold | int | `6` |  |
| fleet.apiServer.deployment.livenessProbe.httpGet.path | string | `"/ok?check_db=0"` |  |
| fleet.apiServer.deployment.livenessProbe.httpGet.port | int | `8000` |  |
| fleet.apiServer.deployment.livenessProbe.periodSeconds | int | `10` |  |
| fleet.apiServer.deployment.livenessProbe.timeoutSeconds | int | `1` |  |
| fleet.apiServer.deployment.nodeSelector | object | `{}` |  |
| fleet.apiServer.deployment.podSecurityContext | object | `{}` |  |
| fleet.apiServer.deployment.priorityClassName | string | `""` |  |
| fleet.apiServer.deployment.readinessProbe.failureThreshold | int | `3` |  |
| fleet.apiServer.deployment.readinessProbe.httpGet.path | string | `"/ok?check_db=0"` |  |
| fleet.apiServer.deployment.readinessProbe.httpGet.port | int | `8000` |  |
| fleet.apiServer.deployment.readinessProbe.periodSeconds | int | `10` |  |
| fleet.apiServer.deployment.readinessProbe.timeoutSeconds | int | `1` |  |
| fleet.apiServer.deployment.replicaCount | int | `1` |  |
| fleet.apiServer.deployment.resources | object | `{}` |  |
| fleet.apiServer.deployment.securityContext | object | `{}` |  |
| fleet.apiServer.deployment.sidecars | list | `[]` |  |
| fleet.apiServer.deployment.startupProbe.failureThreshold | int | `12` |  |
| fleet.apiServer.deployment.startupProbe.httpGet.path | string | `"/ok?check_db=1"` |  |
| fleet.apiServer.deployment.startupProbe.httpGet.port | int | `8000` |  |
| fleet.apiServer.deployment.startupProbe.periodSeconds | int | `10` |  |
| fleet.apiServer.deployment.startupProbe.timeoutSeconds | int | `1` |  |
| fleet.apiServer.deployment.terminationGracePeriodSeconds | int | `30` |  |
| fleet.apiServer.deployment.tolerations | list | `[]` |  |
| fleet.apiServer.deployment.volumeMounts | list | `[]` |  |
| fleet.apiServer.deployment.volumes | list | `[]` |  |
| fleet.apiServer.name | string | `"api-server"` |  |
| fleet.apiServer.pdb.enabled | bool | `false` |  |
| fleet.apiServer.pdb.minAvailable | int | `1` |  |
| fleet.apiServer.service.annotations | object | `{}` |  |
| fleet.apiServer.service.httpPort | int | `80` |  |
| fleet.apiServer.service.labels | object | `{}` |  |
| fleet.apiServer.service.type | string | `"ClusterIP"` |  |
| fleet.apiServer.serviceAccount.annotations | object | `{}` |  |
| fleet.apiServer.serviceAccount.automountServiceAccountToken | bool | `true` |  |
| fleet.apiServer.serviceAccount.create | bool | `true` |  |
| fleet.apiServer.serviceAccount.labels | object | `{}` |  |
| fleet.apiServer.serviceAccount.name | string | `""` |  |
| fleet.egressProxy.noProxy | list | `[]` | Hosts or domain suffixes to reach directly, besides in-cluster services and config.hostname. CIDR ranges aren't supported. |
| fleet.egressProxy.url | string | `""` | Proxy for HTTPS egress from the Fleet runtime, tool server and trigger server, such as `http://proxy.corp:3128`, without credentials. |
| fleet.enableTracing | bool | `true` |  |
| fleet.enabled | bool | `false` |  |
| fleet.encryptionKey | string | `""` |  |
| fleet.namePrefix | string | `"standalone-fleet"` |  |
| fleet.oauth.githubOAuthProvider | string | `""` |  |
| fleet.oauth.googleOAuthProvider | string | `""` |  |
| fleet.oauth.linearOAuthProvider | string | `""` |  |
| fleet.oauth.linkedinOAuthProvider | string | `""` |  |
| fleet.oauth.microsoftOAuthProvider | string | `""` |  |
| fleet.oauth.providerOrgId | string | `""` |  |
| fleet.oauth.salesforceOAuthProvider | string | `""` |  |
| fleet.oauth.slackBotId | string | `""` |  |
| fleet.oauth.slackOAuthProvider | string | `""` |  |
| fleet.oauth.slackSigningSecret | string | `""` |  |
| fleet.postgres.containerPort | int | `5432` |  |
| fleet.postgres.external.connectionUrl | string | `""` |  |
| fleet.postgres.external.database | string | `"postgres"` |  |
| fleet.postgres.external.enabled | bool | `false` |  |
| fleet.postgres.external.existingSecretName | string | `""` |  |
| fleet.postgres.external.host | string | `""` |  |
| fleet.postgres.external.iamProvider | string | `""` |  |
| fleet.postgres.external.password | string | `"postgres"` |  |
| fleet.postgres.external.port | string | `"5432"` |  |
| fleet.postgres.external.schema | string | `"public"` |  |
| fleet.postgres.external.user | string | `"postgres"` |  |
| fleet.postgres.name | string | `"postgres"` |  |
| fleet.postgres.pdb.enabled | bool | `false` |  |
| fleet.postgres.pdb.minAvailable | int | `1` |  |
| fleet.postgres.service.annotations | object | `{}` |  |
| fleet.postgres.service.labels | object | `{}` |  |
| fleet.postgres.service.port | int | `5432` |  |
| fleet.postgres.service.type | string | `"ClusterIP"` |  |
| fleet.postgres.serviceAccount.annotations | object | `{}` |  |
| fleet.postgres.serviceAccount.automountServiceAccountToken | bool | `true` |  |
| fleet.postgres.serviceAccount.create | bool | `true` |  |
| fleet.postgres.serviceAccount.labels | object | `{}` |  |
| fleet.postgres.serviceAccount.name | string | `""` |  |
| fleet.postgres.statefulSet.affinity | object | `{}` |  |
| fleet.postgres.statefulSet.annotations | object | `{}` |  |
| fleet.postgres.statefulSet.command | list | `[]` |  |
| fleet.postgres.statefulSet.extraContainerConfig | object | `{}` |  |
| fleet.postgres.statefulSet.extraEnv | list | `[]` |  |
| fleet.postgres.statefulSet.labels | object | `{}` |  |
| fleet.postgres.statefulSet.lifecycle | object | `{}` |  |
| fleet.postgres.statefulSet.nodeSelector | object | `{}` |  |
| fleet.postgres.statefulSet.persistence.enabled | bool | `true` |  |
| fleet.postgres.statefulSet.persistence.size | string | `"8Gi"` |  |
| fleet.postgres.statefulSet.persistence.storageClassName | string | `""` |  |
| fleet.postgres.statefulSet.persistentVolumeClaimRetentionPolicy | object | `{}` |  |
| fleet.postgres.statefulSet.podSecurityContext | object | `{}` |  |
| fleet.postgres.statefulSet.priorityClassName | string | `""` |  |
| fleet.postgres.statefulSet.resources | object | `{}` |  |
| fleet.postgres.statefulSet.securityContext | object | `{}` |  |
| fleet.postgres.statefulSet.sidecars | list | `[]` |  |
| fleet.postgres.statefulSet.terminationGracePeriodSeconds | int | `30` |  |
| fleet.postgres.statefulSet.tolerations | list | `[]` |  |
| fleet.postgres.statefulSet.updateStrategy | object | `{}` | Optional StatefulSet update strategy for the in-chart Fleet PostgreSQL instance. Leave unset to keep the Kubernetes default RollingUpdate behavior. |
| fleet.postgres.statefulSet.volumeMounts | list | `[]` |  |
| fleet.postgres.statefulSet.volumes | list | `[]` |  |
| fleet.queue.autoscaling.enabled | bool | `false` |  |
| fleet.queue.autoscaling.keda.cooldownPeriod | int | `300` |  |
| fleet.queue.autoscaling.keda.enabled | bool | `false` |  |
| fleet.queue.autoscaling.keda.pollingInterval | int | `30` |  |
| fleet.queue.autoscaling.keda.scaleDownStabilizationWindowSeconds | int | `300` |  |
| fleet.queue.autoscaling.maxReplicas | int | `5` |  |
| fleet.queue.autoscaling.minReplicas | int | `1` |  |
| fleet.queue.autoscaling.targetCPUUtilizationPercentage | int | `80` |  |
| fleet.queue.containerPort | int | `8000` |  |
| fleet.queue.deployment.affinity | object | `{}` |  |
| fleet.queue.deployment.annotations | object | `{}` |  |
| fleet.queue.deployment.envFrom | list | `[]` |  |
| fleet.queue.deployment.extraEnv | list | `[]` |  |
| fleet.queue.deployment.labels | object | `{}` |  |
| fleet.queue.deployment.lifecycle | object | `{}` |  |
| fleet.queue.deployment.livenessProbe.failureThreshold | int | `6` |  |
| fleet.queue.deployment.livenessProbe.httpGet.path | string | `"/ok"` |  |
| fleet.queue.deployment.livenessProbe.httpGet.port | int | `8000` |  |
| fleet.queue.deployment.livenessProbe.periodSeconds | int | `10` |  |
| fleet.queue.deployment.livenessProbe.timeoutSeconds | int | `1` |  |
| fleet.queue.deployment.nodeSelector | object | `{}` |  |
| fleet.queue.deployment.podSecurityContext | object | `{}` |  |
| fleet.queue.deployment.priorityClassName | string | `""` |  |
| fleet.queue.deployment.readinessProbe.failureThreshold | int | `6` |  |
| fleet.queue.deployment.readinessProbe.httpGet.path | string | `"/ok"` |  |
| fleet.queue.deployment.readinessProbe.httpGet.port | int | `8000` |  |
| fleet.queue.deployment.readinessProbe.periodSeconds | int | `10` |  |
| fleet.queue.deployment.readinessProbe.timeoutSeconds | int | `1` |  |
| fleet.queue.deployment.replicaCount | int | `1` |  |
| fleet.queue.deployment.resources | object | `{}` |  |
| fleet.queue.deployment.securityContext | object | `{}` |  |
| fleet.queue.deployment.sidecars | list | `[]` |  |
| fleet.queue.deployment.startupProbe.failureThreshold | int | `12` |  |
| fleet.queue.deployment.startupProbe.httpGet.path | string | `"/ok"` |  |
| fleet.queue.deployment.startupProbe.httpGet.port | int | `8000` |  |
| fleet.queue.deployment.startupProbe.periodSeconds | int | `10` |  |
| fleet.queue.deployment.startupProbe.timeoutSeconds | int | `1` |  |
| fleet.queue.deployment.terminationGracePeriodSeconds | int | `30` |  |
| fleet.queue.deployment.tolerations | list | `[]` |  |
| fleet.queue.deployment.volumeMounts | list | `[]` |  |
| fleet.queue.deployment.volumes | list | `[]` |  |
| fleet.queue.enabled | bool | `true` |  |
| fleet.queue.name | string | `"queue"` |  |
| fleet.queue.numberOfJobsPerWorker | int | `10` |  |
| fleet.queue.pdb.enabled | bool | `false` |  |
| fleet.queue.pdb.minAvailable | int | `1` |  |
| fleet.queue.serviceAccount.annotations | object | `{}` |  |
| fleet.queue.serviceAccount.automountServiceAccountToken | bool | `true` |  |
| fleet.queue.serviceAccount.create | bool | `true` |  |
| fleet.queue.serviceAccount.labels | object | `{}` |  |
| fleet.queue.serviceAccount.name | string | `""` |  |
| fleet.redis.containerPort | int | `6379` |  |
| fleet.redis.external.connectionUrl | string | `""` |  |
| fleet.redis.external.enabled | bool | `false` |  |
| fleet.redis.external.existingSecretName | string | `""` |  |
| fleet.redis.external.iamProvider | string | `""` |  |
| fleet.redis.name | string | `"redis"` |  |
| fleet.redis.pdb.enabled | bool | `false` |  |
| fleet.redis.pdb.minAvailable | int | `1` |  |
| fleet.redis.service.annotations | object | `{}` |  |
| fleet.redis.service.labels | object | `{}` |  |
| fleet.redis.service.port | int | `6379` |  |
| fleet.redis.service.type | string | `"ClusterIP"` |  |
| fleet.redis.serviceAccount.annotations | object | `{}` |  |
| fleet.redis.serviceAccount.automountServiceAccountToken | bool | `true` |  |
| fleet.redis.serviceAccount.create | bool | `true` |  |
| fleet.redis.serviceAccount.labels | object | `{}` |  |
| fleet.redis.serviceAccount.name | string | `""` |  |
| fleet.redis.statefulSet.affinity | object | `{}` |  |
| fleet.redis.statefulSet.annotations | object | `{}` |  |
| fleet.redis.statefulSet.command | list | `[]` |  |
| fleet.redis.statefulSet.extraContainerConfig | object | `{}` |  |
| fleet.redis.statefulSet.extraEnv | list | `[]` |  |
| fleet.redis.statefulSet.labels | object | `{}` |  |
| fleet.redis.statefulSet.lifecycle | object | `{}` |  |
| fleet.redis.statefulSet.nodeSelector | object | `{}` |  |
| fleet.redis.statefulSet.persistence.enabled | bool | `true` |  |
| fleet.redis.statefulSet.persistence.size | string | `"8Gi"` |  |
| fleet.redis.statefulSet.persistence.storageClassName | string | `""` |  |
| fleet.redis.statefulSet.persistentVolumeClaimRetentionPolicy | object | `{}` |  |
| fleet.redis.statefulSet.podSecurityContext | object | `{}` |  |
| fleet.redis.statefulSet.priorityClassName | string | `""` |  |
| fleet.redis.statefulSet.resources | object | `{}` |  |
| fleet.redis.statefulSet.securityContext | object | `{}` |  |
| fleet.redis.statefulSet.sidecars | list | `[]` |  |
| fleet.redis.statefulSet.terminationGracePeriodSeconds | int | `30` |  |
| fleet.redis.statefulSet.tolerations | list | `[]` |  |
| fleet.redis.statefulSet.updateStrategy | object | `{}` | Optional StatefulSet update strategy for the in-chart Fleet Redis instance. Leave unset to keep the Kubernetes default RollingUpdate behavior. |
| fleet.redis.statefulSet.volumeMounts | list | `[]` |  |
| fleet.redis.statefulSet.volumes | list | `[]` |  |
| fleetToolServer.autoscaling.createHpa | bool | `true` |  |
| fleetToolServer.autoscaling.enabled | bool | `false` |  |
| fleetToolServer.autoscaling.maxReplicas | int | `3` |  |
| fleetToolServer.autoscaling.minReplicas | int | `1` |  |
| fleetToolServer.autoscaling.targetCPUUtilizationPercentage | int | `70` |  |
| fleetToolServer.autoscaling.targetMemoryUtilizationPercentage | int | `70` |  |
| fleetToolServer.containerPort | int | `1989` |  |
| fleetToolServer.deployment.affinity | object | `{}` |  |
| fleetToolServer.deployment.annotations | object | `{}` |  |
| fleetToolServer.deployment.command[0] | string | `"agent_builder_tool_server_entrypoint.sh"` |  |
| fleetToolServer.deployment.extraContainerConfig | object | `{}` |  |
| fleetToolServer.deployment.extraEnv | list | `[]` |  |
| fleetToolServer.deployment.initContainers | list | `[]` |  |
| fleetToolServer.deployment.labels | object | `{}` |  |
| fleetToolServer.deployment.lifecycle | object | `{}` |  |
| fleetToolServer.deployment.livenessProbe.failureThreshold | int | `6` |  |
| fleetToolServer.deployment.livenessProbe.httpGet.path | string | `"/health"` |  |
| fleetToolServer.deployment.livenessProbe.httpGet.port | int | `1989` |  |
| fleetToolServer.deployment.livenessProbe.periodSeconds | int | `10` |  |
| fleetToolServer.deployment.livenessProbe.timeoutSeconds | int | `3` |  |
| fleetToolServer.deployment.nodeSelector | object | `{}` |  |
| fleetToolServer.deployment.podSecurityContext | object | `{}` |  |
| fleetToolServer.deployment.priorityClassName | string | `""` |  |
| fleetToolServer.deployment.readinessProbe.failureThreshold | int | `6` |  |
| fleetToolServer.deployment.readinessProbe.httpGet.path | string | `"/health"` |  |
| fleetToolServer.deployment.readinessProbe.httpGet.port | int | `1989` |  |
| fleetToolServer.deployment.readinessProbe.periodSeconds | int | `10` |  |
| fleetToolServer.deployment.readinessProbe.timeoutSeconds | int | `3` |  |
| fleetToolServer.deployment.replicas | int | `1` |  |
| fleetToolServer.deployment.resources.limits.cpu | string | `"2000m"` |  |
| fleetToolServer.deployment.resources.limits.memory | string | `"4Gi"` |  |
| fleetToolServer.deployment.resources.requests.cpu | string | `"1000m"` |  |
| fleetToolServer.deployment.resources.requests.memory | string | `"2Gi"` |  |
| fleetToolServer.deployment.securityContext | object | `{}` |  |
| fleetToolServer.deployment.sidecars | list | `[]` |  |
| fleetToolServer.deployment.startupProbe.failureThreshold | int | `6` |  |
| fleetToolServer.deployment.startupProbe.httpGet.path | string | `"/health"` |  |
| fleetToolServer.deployment.startupProbe.httpGet.port | int | `1989` |  |
| fleetToolServer.deployment.startupProbe.periodSeconds | int | `10` |  |
| fleetToolServer.deployment.startupProbe.timeoutSeconds | int | `3` |  |
| fleetToolServer.deployment.terminationGracePeriodSeconds | int | `30` |  |
| fleetToolServer.deployment.tolerations | list | `[]` |  |
| fleetToolServer.deployment.topologySpreadConstraints | list | `[]` |  |
| fleetToolServer.deployment.volumeMounts | list | `[]` |  |
| fleetToolServer.deployment.volumes | list | `[]` |  |
| fleetToolServer.enabled | bool | `true` |  |
| fleetToolServer.name | string | `"fleet-tool-server"` |  |
| fleetToolServer.pdb.annotations | object | `{}` |  |
| fleetToolServer.pdb.enabled | bool | `false` |  |
| fleetToolServer.pdb.labels | object | `{}` |  |
| fleetToolServer.pdb.minAvailable | int | `1` |  |
| fleetToolServer.service.annotations | object | `{}` |  |
| fleetToolServer.service.labels | object | `{}` |  |
| fleetToolServer.service.loadBalancerIP | string | `""` |  |
| fleetToolServer.service.loadBalancerSourceRanges | list | `[]` |  |
| fleetToolServer.service.port | int | `1989` |  |
| fleetToolServer.service.type | string | `"ClusterIP"` |  |
| fleetToolServer.serviceAccount.annotations | object | `{}` |  |
| fleetToolServer.serviceAccount.automountServiceAccountToken | bool | `true` |  |
| fleetToolServer.serviceAccount.create | bool | `true` |  |
| fleetToolServer.serviceAccount.labels | object | `{}` |  |
| fleetToolServer.serviceAccount.name | string | `""` |  |
| fleetTriggerServer.containerPort | int | `1990` |  |
| fleetTriggerServer.deployment.affinity | object | `{}` |  |
| fleetTriggerServer.deployment.annotations | object | `{}` |  |
| fleetTriggerServer.deployment.command[0] | string | `"agent_builder_trigger_server_entrypoint.sh"` |  |
| fleetTriggerServer.deployment.extraContainerConfig | object | `{}` |  |
| fleetTriggerServer.deployment.extraEnv | list | `[]` |  |
| fleetTriggerServer.deployment.initContainers | list | `[]` |  |
| fleetTriggerServer.deployment.labels | object | `{}` |  |
| fleetTriggerServer.deployment.lifecycle | object | `{}` |  |
| fleetTriggerServer.deployment.livenessProbe.failureThreshold | int | `6` |  |
| fleetTriggerServer.deployment.livenessProbe.httpGet.path | string | `"/health"` |  |
| fleetTriggerServer.deployment.livenessProbe.httpGet.port | int | `1990` |  |
| fleetTriggerServer.deployment.livenessProbe.periodSeconds | int | `10` |  |
| fleetTriggerServer.deployment.livenessProbe.timeoutSeconds | int | `1` |  |
| fleetTriggerServer.deployment.nodeSelector | object | `{}` |  |
| fleetTriggerServer.deployment.podSecurityContext | object | `{}` |  |
| fleetTriggerServer.deployment.priorityClassName | string | `""` |  |
| fleetTriggerServer.deployment.readinessProbe.failureThreshold | int | `6` |  |
| fleetTriggerServer.deployment.readinessProbe.httpGet.path | string | `"/health"` |  |
| fleetTriggerServer.deployment.readinessProbe.httpGet.port | int | `1990` |  |
| fleetTriggerServer.deployment.readinessProbe.periodSeconds | int | `10` |  |
| fleetTriggerServer.deployment.readinessProbe.timeoutSeconds | int | `1` |  |
| fleetTriggerServer.deployment.resources.limits.cpu | string | `"2000m"` |  |
| fleetTriggerServer.deployment.resources.limits.memory | string | `"4Gi"` |  |
| fleetTriggerServer.deployment.resources.requests.cpu | string | `"1000m"` |  |
| fleetTriggerServer.deployment.resources.requests.memory | string | `"2Gi"` |  |
| fleetTriggerServer.deployment.securityContext | object | `{}` |  |
| fleetTriggerServer.deployment.sidecars | list | `[]` |  |
| fleetTriggerServer.deployment.startupProbe.failureThreshold | int | `6` |  |
| fleetTriggerServer.deployment.startupProbe.httpGet.path | string | `"/health"` |  |
| fleetTriggerServer.deployment.startupProbe.httpGet.port | int | `1990` |  |
| fleetTriggerServer.deployment.startupProbe.periodSeconds | int | `10` |  |
| fleetTriggerServer.deployment.startupProbe.timeoutSeconds | int | `1` |  |
| fleetTriggerServer.deployment.terminationGracePeriodSeconds | int | `30` |  |
| fleetTriggerServer.deployment.tolerations | list | `[]` |  |
| fleetTriggerServer.deployment.topologySpreadConstraints | list | `[]` |  |
| fleetTriggerServer.deployment.volumeMounts | list | `[]` |  |
| fleetTriggerServer.deployment.volumes | list | `[]` |  |
| fleetTriggerServer.enabled | bool | `true` |  |
| fleetTriggerServer.name | string | `"fleet-trigger-server"` |  |
| fleetTriggerServer.service.annotations | object | `{}` |  |
| fleetTriggerServer.service.labels | object | `{}` |  |
| fleetTriggerServer.service.loadBalancerIP | string | `""` |  |
| fleetTriggerServer.service.loadBalancerSourceRanges | list | `[]` |  |
| fleetTriggerServer.service.port | int | `1990` |  |
| fleetTriggerServer.service.type | string | `"ClusterIP"` |  |
| fleetTriggerServer.serviceAccount.annotations | object | `{}` |  |
| fleetTriggerServer.serviceAccount.automountServiceAccountToken | bool | `true` |  |
| fleetTriggerServer.serviceAccount.create | bool | `true` |  |
| fleetTriggerServer.serviceAccount.labels | object | `{}` |  |
| fleetTriggerServer.serviceAccount.name | string | `""` |  |
| fullnameOverride | string | `""` | String to fully override `"langsmith.fullname"` |
| gateway.annotations | object | `{}` |  |
| gateway.enabled | bool | `false` |  |
| gateway.labels | object | `{}` |  |
| gateway.name | string | `""` |  |
| gateway.namespace | string | `""` |  |
| gateway.sectionName | string | `""` |  |
| images.aceBackendImage.pullPolicy | string | `"IfNotPresent"` |  |
| images.aceBackendImage.repository | string | `"docker.io/langchain/langsmith-ace-backend"` |  |
| images.aceBackendImage.tag | string | `"0.19.15rc1"` |  |
| images.agentBuilderImage.pullPolicy | string | `"IfNotPresent"` |  |
| images.agentBuilderImage.repository | string | `"docker.io/langchain/agent-builder-deep-agent"` |  |
| images.agentBuilderImage.tag | string | `"0.19.15rc1"` |  |
| images.askEngineImage.pullPolicy | string | `"IfNotPresent"` |  |
| images.askEngineImage.repository | string | `"docker.io/langchain/langsmith-ask-engine"` |  |
| images.askEngineImage.tag | string | `""` | Release tag. Empty resolves to the chart's appVersion. |
| images.backendImage.pullPolicy | string | `"IfNotPresent"` |  |
| images.backendImage.repository | string | `"docker.io/langchain/langsmith-backend"` |  |
| images.backendImage.tag | string | `"0.19.15rc1"` |  |
| images.clickhouseImage.pullPolicy | string | `"Always"` |  |
| images.clickhouseImage.repository | string | `"docker.io/clickhouse/clickhouse-server"` |  |
| images.clickhouseImage.tag | string | `"26.3.62.3"` |  |
| images.cloudSqlProxyImage.pullPolicy | string | `"IfNotPresent"` |  |
| images.cloudSqlProxyImage.repository | string | `"gcr.io/cloud-sql-connectors/cloud-sql-proxy"` |  |
| images.cloudSqlProxyImage.tag | string | `"2.26.0"` |  |
| images.deploymentDbImage.repository | string | `"docker.io/pgvector/pgvector"` |  |
| images.deploymentDbImage.tag | string | `"pg15"` |  |
| images.deploymentRedisImage.repository | string | `"docker.io/redis"` |  |
| images.deploymentRedisImage.tag | string | `"7"` |  |
| images.engineInsightsAgentImage.pullPolicy | string | `"IfNotPresent"` |  |
| images.engineInsightsAgentImage.repository | string | `"docker.io/langchain/langsmith-insights-engine"` |  |
| images.engineInsightsAgentImage.tag | string | `"0.19.15rc1"` |  |
| images.frontendImage.pullPolicy | string | `"IfNotPresent"` |  |
| images.frontendImage.repository | string | `"docker.io/langchain/langsmith-frontend"` |  |
| images.frontendImage.tag | string | `"0.19.15rc1"` |  |
| images.imagePullSecrets | list | `[]` | Secrets with credentials to pull images from a private registry. Specified as name: value. |
| images.operatorImage.pullPolicy | string | `"IfNotPresent"` |  |
| images.operatorImage.repository | string | `"docker.io/langchain/langgraph-operator"` |  |
| images.operatorImage.tag | string | `"0.1.67"` |  |
| images.pollyAgentImage.pullPolicy | string | `"IfNotPresent"` |  |
| images.pollyAgentImage.repository | string | `"docker.io/langchain/langsmith-polly"` |  |
| images.pollyAgentImage.tag | string | `"0.19.15rc1"` |  |
| images.postgresImage.pullPolicy | string | `"IfNotPresent"` |  |
| images.postgresImage.repository | string | `"docker.io/postgres"` |  |
| images.postgresImage.tag | string | `"14.7"` |  |
| images.presidioAnalyzerImage.pullPolicy | string | `"IfNotPresent"` |  |
| images.presidioAnalyzerImage.repository | string | `"mcr.microsoft.com/presidio-analyzer"` |  |
| images.presidioAnalyzerImage.tag | string | `"2.2.354"` |  |
| images.redisImage.pullPolicy | string | `"IfNotPresent"` |  |
| images.redisImage.repository | string | `"docker.io/redis"` |  |
| images.redisImage.tag | string | `"7"` |  |
| images.registry | string | `""` | If supplied, all children <image_name>.repository values will be prepended with this registry name + `/` |
| images.rustfsImage.pullPolicy | string | `"IfNotPresent"` |  |
| images.rustfsImage.repository | string | `"docker.io/rustfs/rustfs"` |  |
| images.rustfsImage.tag | string | `"1.0.0-beta.7"` |  |
| images.sandboxHostImage | object | `{"pullPolicy":"IfNotPresent","repository":"docker.io/langchain/sandbox-host","tag":"0.19.15rc1"}` | sandbox-host image. Only used when sandboxes.enabled is true. |
| images.sandboxHostImage.tag | string | `"0.19.15rc1"` | Release tag, kept equal to the chart's appVersion and the other LangSmith image tags so the release bump moves them together, including on a Helm upgrade that reuses the previous values. An empty tag also resolves to the appVersion. |
| images.smithdbImage.pullPolicy | string | `"IfNotPresent"` |  |
| images.smithdbImage.repository | string | `"docker.io/langchain/smithdb"` |  |
| images.smithdbImage.tag | string | `"0.19.15rc1"` |  |
| ingestQueue.autoscaling.hpa.enabled | bool | `false` |  |
| ingestQueue.autoscaling.hpa.maxReplicas | int | `10` |  |
| ingestQueue.autoscaling.hpa.minReplicas | int | `3` |  |
| ingestQueue.autoscaling.hpa.targetCPUUtilizationPercentage | int | `50` |  |
| ingestQueue.autoscaling.hpa.targetMemoryUtilizationPercentage | int | `80` |  |
| ingestQueue.autoscaling.keda.annotations | object | `{}` |  |
| ingestQueue.autoscaling.keda.cooldownPeriod | int | `300` |  |
| ingestQueue.autoscaling.keda.enabled | bool | `false` |  |
| ingestQueue.autoscaling.keda.fallback.failureThreshold | int | `3` |  |
| ingestQueue.autoscaling.keda.fallback.replicas | int | `3` |  |
| ingestQueue.autoscaling.keda.initialCooldownPeriod | int | `0` |  |
| ingestQueue.autoscaling.keda.labels | object | `{}` |  |
| ingestQueue.autoscaling.keda.maxReplicaCount | int | `10` |  |
| ingestQueue.autoscaling.keda.minReplicaCount | int | `3` |  |
| ingestQueue.autoscaling.keda.pollingInterval | int | `30` |  |
| ingestQueue.autoscaling.keda.queueTargetSize | string | `"10"` |  |
| ingestQueue.autoscaling.keda.scaleDownPolicy.periodSeconds | int | `300` |  |
| ingestQueue.autoscaling.keda.scaleDownPolicy.value | int | `100` |  |
| ingestQueue.autoscaling.keda.scaleDownStabilizationWindowSeconds | int | `1800` |  |
| ingestQueue.autoscaling.keda.scaleUpPolicy.periodSeconds | int | `15` |  |
| ingestQueue.autoscaling.keda.scaleUpPolicy.value | int | `100` |  |
| ingestQueue.autoscaling.keda.targetCPUUtilizationPercentage | int | `50` |  |
| ingestQueue.autoscaling.keda.targetMemoryUtilizationPercentage | int | `80` |  |
| ingestQueue.containerPort | int | `1989` |  |
| ingestQueue.deployment.affinity | object | `{}` |  |
| ingestQueue.deployment.annotations | object | `{}` |  |
| ingestQueue.deployment.command[0] | string | `"asynq_worker_entrypoint.sh"` |  |
| ingestQueue.deployment.extraContainerConfig | object | `{}` |  |
| ingestQueue.deployment.extraEnv | list | `[]` |  |
| ingestQueue.deployment.initContainers | list | `[]` |  |
| ingestQueue.deployment.labels | object | `{}` |  |
| ingestQueue.deployment.lifecycle | object | `{}` |  |
| ingestQueue.deployment.livenessProbe.failureThreshold | int | `6` |  |
| ingestQueue.deployment.livenessProbe.httpGet.path | string | `"/health"` |  |
| ingestQueue.deployment.livenessProbe.httpGet.port | int | `1989` |  |
| ingestQueue.deployment.livenessProbe.periodSeconds | int | `10` |  |
| ingestQueue.deployment.livenessProbe.timeoutSeconds | int | `1` |  |
| ingestQueue.deployment.nodeSelector | object | `{}` |  |
| ingestQueue.deployment.podSecurityContext | object | `{}` |  |
| ingestQueue.deployment.priorityClassName | string | `""` |  |
| ingestQueue.deployment.readinessProbe.failureThreshold | int | `6` |  |
| ingestQueue.deployment.readinessProbe.httpGet.path | string | `"/health"` |  |
| ingestQueue.deployment.readinessProbe.httpGet.port | int | `1989` |  |
| ingestQueue.deployment.readinessProbe.periodSeconds | int | `10` |  |
| ingestQueue.deployment.readinessProbe.timeoutSeconds | int | `1` |  |
| ingestQueue.deployment.replicas | int | `3` |  |
| ingestQueue.deployment.resources.limits.cpu | string | `"2000m"` |  |
| ingestQueue.deployment.resources.limits.memory | string | `"4Gi"` |  |
| ingestQueue.deployment.resources.requests.cpu | string | `"1000m"` |  |
| ingestQueue.deployment.resources.requests.memory | string | `"2Gi"` |  |
| ingestQueue.deployment.securityContext | object | `{}` |  |
| ingestQueue.deployment.sidecars | list | `[]` |  |
| ingestQueue.deployment.startupProbe.failureThreshold | int | `6` |  |
| ingestQueue.deployment.startupProbe.httpGet.path | string | `"/health"` |  |
| ingestQueue.deployment.startupProbe.httpGet.port | int | `1989` |  |
| ingestQueue.deployment.startupProbe.periodSeconds | int | `10` |  |
| ingestQueue.deployment.startupProbe.timeoutSeconds | int | `1` |  |
| ingestQueue.deployment.terminationGracePeriodSeconds | int | `30` |  |
| ingestQueue.deployment.tolerations | list | `[]` |  |
| ingestQueue.deployment.topologySpreadConstraints | list | `[]` |  |
| ingestQueue.deployment.volumeMounts | list | `[]` |  |
| ingestQueue.deployment.volumes | list | `[]` |  |
| ingestQueue.enabled | bool | `true` |  |
| ingestQueue.name | string | `"ingest-queue"` |  |
| ingestQueue.pdb.annotations | object | `{}` |  |
| ingestQueue.pdb.enabled | bool | `false` |  |
| ingestQueue.pdb.labels | object | `{}` |  |
| ingestQueue.pdb.minAvailable | int | `1` |  |
| ingestQueue.rollout | object | `{"enabled":false,"strategy":{"canary":{"steps":[{"setWeight":100}]}}}` | ArgoCD Rollouts configuration. If enabled, will create a Rollout resource instead of a Deployment. See https://argo-rollouts.readthedocs.io/ |
| ingestQueue.rollout.strategy | object | `{"canary":{"steps":[{"setWeight":100}]}}` | Rollout strategy configuration. See https://argo-rollouts.readthedocs.io/en/stable/features/specification/ |
| ingestQueue.s3Spool.diskLimitGB | string | `""` | Process-wide spool budget in GiB. Empty uses the application default (10). |
| ingestQueue.s3Spool.enabled | bool | `false` | Download frequently read objects once per ingest task on S3 or GCS. Off by default. |
| ingestQueue.s3Spool.maxMB | string | `""` | Total object spool budget per ingest task in MiB. Empty uses the application default (256). |
| ingestQueue.s3Spool.minRefs | string | `""` | Minimum distinct ranges read before downloading an object. Empty uses the application default (2). |
| ingestQueue.serviceAccount.annotations | object | `{}` |  |
| ingestQueue.serviceAccount.automountServiceAccountToken | bool | `true` |  |
| ingestQueue.serviceAccount.create | bool | `true` |  |
| ingestQueue.serviceAccount.labels | object | `{}` |  |
| ingestQueue.serviceAccount.name | string | `""` |  |
| ingestQueue.tempStorage.bufferGi | int | `2` | Extra space in the temp volume for non-spool files, in GiB. |
| ingestQueue.tempStorage.managed | bool | `true` | Mount a disk-backed emptyDir for ingest temp files when a disk-backed feature is enabled. Set false if you already provide a writable TMPDIR and volume. |
| ingestQueue.walWorker.decodeConcurrency | int | `4` | Number of runs a batch task decodes in parallel. |
| ingestQueue.walWorker.diskBudgetGi | int | `8` | Temp disk allocation in GiB for concurrently downloaded WAL batches. Size for up to 512 MiB per concurrent batch task (stock worker: up to 16 tasks). When WAL is enabled without object spool, also sets SPOOL_LIMIT_GB unless provided explicitly. |
| ingestQueue.walWorker.enabled | bool | `false` | Prepare ingest queue workers for WAL batch tasks. Enable and roll out before enabling the writer. |
| ingestQueue.walWorker.memoryMB | int | `512` | Shared decoded batch memory budget in MiB per worker process. |
| ingress.annotations | object | `{}` |  |
| ingress.enabled | bool | `false` |  |
| ingress.ingressClassName | string | `""` |  |
| ingress.labels | object | `{}` |  |
| ingress.tls | list | `[]` |  |
| insights.enabled | bool | `true` |  |
| insights.encryptionKey | string | `""` |  |
| insights.encryptionKeyPrevious | string | `""` |  |
| istioGateway.annotations | object | `{}` |  |
| istioGateway.enabled | bool | `false` |  |
| istioGateway.labels | object | `{}` |  |
| istioGateway.name | string | `"istio-gateway"` |  |
| istioGateway.namespace | string | `"istio-system"` |  |
| istioGateway.virtualService.enabled | bool | `true` | BYOC only. Leave enabled. |
| nameOverride | string | `""` | Provide a name in place of `langsmith` |
| namespace | string | `""` | Namespace to install the chart into. If not set, will use the namespace of the current context. |
| polly.apiServer.autoscaling.enabled | bool | `false` |  |
| polly.apiServer.autoscaling.keda.cooldownPeriod | int | `300` |  |
| polly.apiServer.autoscaling.keda.enabled | bool | `false` |  |
| polly.apiServer.autoscaling.keda.pollingInterval | int | `30` |  |
| polly.apiServer.autoscaling.keda.scaleDownStabilizationWindowSeconds | int | `300` |  |
| polly.apiServer.autoscaling.maxReplicas | int | `5` |  |
| polly.apiServer.autoscaling.minReplicas | int | `1` |  |
| polly.apiServer.autoscaling.targetCPUUtilizationPercentage | int | `80` |  |
| polly.apiServer.containerPort | int | `8000` |  |
| polly.apiServer.deployment.affinity | object | `{}` |  |
| polly.apiServer.deployment.annotations | object | `{}` |  |
| polly.apiServer.deployment.envFrom | list | `[]` |  |
| polly.apiServer.deployment.extraEnv | list | `[]` |  |
| polly.apiServer.deployment.initContainers | list | `[]` |  |
| polly.apiServer.deployment.labels | object | `{}` |  |
| polly.apiServer.deployment.lifecycle | object | `{}` |  |
| polly.apiServer.deployment.livenessProbe.failureThreshold | int | `6` |  |
| polly.apiServer.deployment.livenessProbe.httpGet.path | string | `"/ok?check_db=0"` |  |
| polly.apiServer.deployment.livenessProbe.httpGet.port | int | `8000` |  |
| polly.apiServer.deployment.livenessProbe.periodSeconds | int | `10` |  |
| polly.apiServer.deployment.livenessProbe.timeoutSeconds | int | `1` |  |
| polly.apiServer.deployment.nodeSelector | object | `{}` |  |
| polly.apiServer.deployment.podSecurityContext | object | `{}` |  |
| polly.apiServer.deployment.priorityClassName | string | `""` |  |
| polly.apiServer.deployment.readinessProbe.failureThreshold | int | `3` |  |
| polly.apiServer.deployment.readinessProbe.httpGet.path | string | `"/ok?check_db=0"` |  |
| polly.apiServer.deployment.readinessProbe.httpGet.port | int | `8000` |  |
| polly.apiServer.deployment.readinessProbe.periodSeconds | int | `10` |  |
| polly.apiServer.deployment.readinessProbe.timeoutSeconds | int | `1` |  |
| polly.apiServer.deployment.replicaCount | int | `1` |  |
| polly.apiServer.deployment.resources | object | `{}` |  |
| polly.apiServer.deployment.securityContext | object | `{}` |  |
| polly.apiServer.deployment.sidecars | list | `[]` |  |
| polly.apiServer.deployment.startupProbe.failureThreshold | int | `6` |  |
| polly.apiServer.deployment.startupProbe.httpGet.path | string | `"/ok?check_db=1"` |  |
| polly.apiServer.deployment.startupProbe.httpGet.port | int | `8000` |  |
| polly.apiServer.deployment.startupProbe.periodSeconds | int | `10` |  |
| polly.apiServer.deployment.startupProbe.timeoutSeconds | int | `1` |  |
| polly.apiServer.deployment.terminationGracePeriodSeconds | int | `30` |  |
| polly.apiServer.deployment.tolerations | list | `[]` |  |
| polly.apiServer.deployment.volumeMounts | list | `[]` |  |
| polly.apiServer.deployment.volumes | list | `[]` |  |
| polly.apiServer.name | string | `"api-server"` |  |
| polly.apiServer.pdb.enabled | bool | `false` |  |
| polly.apiServer.pdb.minAvailable | int | `1` |  |
| polly.apiServer.service.annotations | object | `{}` |  |
| polly.apiServer.service.httpPort | int | `80` |  |
| polly.apiServer.service.labels | object | `{}` |  |
| polly.apiServer.service.type | string | `"ClusterIP"` |  |
| polly.apiServer.serviceAccount.annotations | object | `{}` |  |
| polly.apiServer.serviceAccount.automountServiceAccountToken | bool | `true` |  |
| polly.apiServer.serviceAccount.create | bool | `true` |  |
| polly.apiServer.serviceAccount.labels | object | `{}` |  |
| polly.apiServer.serviceAccount.name | string | `""` |  |
| polly.enableTracing | bool | `true` |  |
| polly.enabled | bool | `true` |  |
| polly.encryptionKey | string | `""` |  |
| polly.namePrefix | string | `"standalone-polly"` |  |
| polly.postgres.containerPort | int | `5432` |  |
| polly.postgres.external.connectionUrl | string | `""` |  |
| polly.postgres.external.database | string | `"postgres"` |  |
| polly.postgres.external.enabled | bool | `false` |  |
| polly.postgres.external.existingSecretName | string | `""` |  |
| polly.postgres.external.host | string | `""` |  |
| polly.postgres.external.iamProvider | string | `""` |  |
| polly.postgres.external.password | string | `"postgres"` |  |
| polly.postgres.external.port | string | `"5432"` |  |
| polly.postgres.external.schema | string | `"public"` |  |
| polly.postgres.external.user | string | `"postgres"` |  |
| polly.postgres.name | string | `"postgres"` |  |
| polly.postgres.pdb.enabled | bool | `false` |  |
| polly.postgres.pdb.minAvailable | int | `1` |  |
| polly.postgres.service.annotations | object | `{}` |  |
| polly.postgres.service.labels | object | `{}` |  |
| polly.postgres.service.port | int | `5432` |  |
| polly.postgres.service.type | string | `"ClusterIP"` |  |
| polly.postgres.serviceAccount.annotations | object | `{}` |  |
| polly.postgres.serviceAccount.automountServiceAccountToken | bool | `true` |  |
| polly.postgres.serviceAccount.create | bool | `true` |  |
| polly.postgres.serviceAccount.labels | object | `{}` |  |
| polly.postgres.serviceAccount.name | string | `""` |  |
| polly.postgres.statefulSet.affinity | object | `{}` |  |
| polly.postgres.statefulSet.annotations | object | `{}` |  |
| polly.postgres.statefulSet.command | list | `[]` |  |
| polly.postgres.statefulSet.extraContainerConfig | object | `{}` |  |
| polly.postgres.statefulSet.extraEnv | list | `[]` |  |
| polly.postgres.statefulSet.labels | object | `{}` |  |
| polly.postgres.statefulSet.lifecycle | object | `{}` |  |
| polly.postgres.statefulSet.nodeSelector | object | `{}` |  |
| polly.postgres.statefulSet.persistence.enabled | bool | `true` |  |
| polly.postgres.statefulSet.persistence.size | string | `"8Gi"` |  |
| polly.postgres.statefulSet.persistence.storageClassName | string | `""` |  |
| polly.postgres.statefulSet.persistentVolumeClaimRetentionPolicy | object | `{}` |  |
| polly.postgres.statefulSet.podSecurityContext | object | `{}` |  |
| polly.postgres.statefulSet.priorityClassName | string | `""` |  |
| polly.postgres.statefulSet.resources | object | `{}` |  |
| polly.postgres.statefulSet.securityContext | object | `{}` |  |
| polly.postgres.statefulSet.sidecars | list | `[]` |  |
| polly.postgres.statefulSet.terminationGracePeriodSeconds | int | `30` |  |
| polly.postgres.statefulSet.tolerations | list | `[]` |  |
| polly.postgres.statefulSet.updateStrategy | object | `{}` | Optional StatefulSet update strategy for the in-chart Polly PostgreSQL instance. Leave unset to keep the Kubernetes default RollingUpdate behavior. |
| polly.postgres.statefulSet.volumeMounts | list | `[]` |  |
| polly.postgres.statefulSet.volumes | list | `[]` |  |
| polly.queue.autoscaling.enabled | bool | `false` |  |
| polly.queue.autoscaling.keda.cooldownPeriod | int | `300` |  |
| polly.queue.autoscaling.keda.enabled | bool | `false` |  |
| polly.queue.autoscaling.keda.pollingInterval | int | `30` |  |
| polly.queue.autoscaling.keda.scaleDownStabilizationWindowSeconds | int | `300` |  |
| polly.queue.autoscaling.maxReplicas | int | `5` |  |
| polly.queue.autoscaling.minReplicas | int | `1` |  |
| polly.queue.autoscaling.targetCPUUtilizationPercentage | int | `80` |  |
| polly.queue.containerPort | int | `8000` |  |
| polly.queue.deployment.affinity | object | `{}` |  |
| polly.queue.deployment.annotations | object | `{}` |  |
| polly.queue.deployment.envFrom | list | `[]` |  |
| polly.queue.deployment.extraEnv | list | `[]` |  |
| polly.queue.deployment.labels | object | `{}` |  |
| polly.queue.deployment.lifecycle | object | `{}` |  |
| polly.queue.deployment.livenessProbe.failureThreshold | int | `6` |  |
| polly.queue.deployment.livenessProbe.httpGet.path | string | `"/ok"` |  |
| polly.queue.deployment.livenessProbe.httpGet.port | int | `8000` |  |
| polly.queue.deployment.livenessProbe.periodSeconds | int | `10` |  |
| polly.queue.deployment.livenessProbe.timeoutSeconds | int | `1` |  |
| polly.queue.deployment.nodeSelector | object | `{}` |  |
| polly.queue.deployment.podSecurityContext | object | `{}` |  |
| polly.queue.deployment.priorityClassName | string | `""` |  |
| polly.queue.deployment.readinessProbe.failureThreshold | int | `6` |  |
| polly.queue.deployment.readinessProbe.httpGet.path | string | `"/ok"` |  |
| polly.queue.deployment.readinessProbe.httpGet.port | int | `8000` |  |
| polly.queue.deployment.readinessProbe.periodSeconds | int | `10` |  |
| polly.queue.deployment.readinessProbe.timeoutSeconds | int | `1` |  |
| polly.queue.deployment.replicaCount | int | `1` |  |
| polly.queue.deployment.resources | object | `{}` |  |
| polly.queue.deployment.securityContext | object | `{}` |  |
| polly.queue.deployment.sidecars | list | `[]` |  |
| polly.queue.deployment.startupProbe.failureThreshold | int | `6` |  |
| polly.queue.deployment.startupProbe.httpGet.path | string | `"/ok"` |  |
| polly.queue.deployment.startupProbe.httpGet.port | int | `8000` |  |
| polly.queue.deployment.startupProbe.periodSeconds | int | `10` |  |
| polly.queue.deployment.startupProbe.timeoutSeconds | int | `1` |  |
| polly.queue.deployment.terminationGracePeriodSeconds | int | `30` |  |
| polly.queue.deployment.tolerations | list | `[]` |  |
| polly.queue.deployment.volumeMounts | list | `[]` |  |
| polly.queue.deployment.volumes | list | `[]` |  |
| polly.queue.enabled | bool | `true` |  |
| polly.queue.name | string | `"queue"` |  |
| polly.queue.numberOfJobsPerWorker | int | `10` |  |
| polly.queue.pdb.enabled | bool | `false` |  |
| polly.queue.pdb.minAvailable | int | `1` |  |
| polly.queue.serviceAccount.annotations | object | `{}` |  |
| polly.queue.serviceAccount.automountServiceAccountToken | bool | `true` |  |
| polly.queue.serviceAccount.create | bool | `true` |  |
| polly.queue.serviceAccount.labels | object | `{}` |  |
| polly.queue.serviceAccount.name | string | `""` |  |
| polly.redis.containerPort | int | `6379` |  |
| polly.redis.external.connectionUrl | string | `""` |  |
| polly.redis.external.enabled | bool | `false` |  |
| polly.redis.external.existingSecretName | string | `""` |  |
| polly.redis.external.iamProvider | string | `""` |  |
| polly.redis.name | string | `"redis"` |  |
| polly.redis.pdb.enabled | bool | `false` |  |
| polly.redis.pdb.minAvailable | int | `1` |  |
| polly.redis.service.annotations | object | `{}` |  |
| polly.redis.service.labels | object | `{}` |  |
| polly.redis.service.port | int | `6379` |  |
| polly.redis.service.type | string | `"ClusterIP"` |  |
| polly.redis.serviceAccount.annotations | object | `{}` |  |
| polly.redis.serviceAccount.automountServiceAccountToken | bool | `true` |  |
| polly.redis.serviceAccount.create | bool | `true` |  |
| polly.redis.serviceAccount.labels | object | `{}` |  |
| polly.redis.serviceAccount.name | string | `""` |  |
| polly.redis.statefulSet.affinity | object | `{}` |  |
| polly.redis.statefulSet.annotations | object | `{}` |  |
| polly.redis.statefulSet.command | list | `[]` |  |
| polly.redis.statefulSet.extraContainerConfig | object | `{}` |  |
| polly.redis.statefulSet.extraEnv | list | `[]` |  |
| polly.redis.statefulSet.labels | object | `{}` |  |
| polly.redis.statefulSet.lifecycle | object | `{}` |  |
| polly.redis.statefulSet.nodeSelector | object | `{}` |  |
| polly.redis.statefulSet.persistence.enabled | bool | `true` |  |
| polly.redis.statefulSet.persistence.size | string | `"8Gi"` |  |
| polly.redis.statefulSet.persistence.storageClassName | string | `""` |  |
| polly.redis.statefulSet.persistentVolumeClaimRetentionPolicy | object | `{}` |  |
| polly.redis.statefulSet.podSecurityContext | object | `{}` |  |
| polly.redis.statefulSet.priorityClassName | string | `""` |  |
| polly.redis.statefulSet.resources | object | `{}` |  |
| polly.redis.statefulSet.securityContext | object | `{}` |  |
| polly.redis.statefulSet.sidecars | list | `[]` |  |
| polly.redis.statefulSet.terminationGracePeriodSeconds | int | `30` |  |
| polly.redis.statefulSet.tolerations | list | `[]` |  |
| polly.redis.statefulSet.updateStrategy | object | `{}` | Optional StatefulSet update strategy for the in-chart Polly Redis instance. Leave unset to keep the Kubernetes default RollingUpdate behavior. |
| polly.redis.statefulSet.volumeMounts | list | `[]` |  |
| polly.redis.statefulSet.volumes | list | `[]` |  |
| preInstallManifests | list | `[]` | annotations, ExternalSecret-only validation, idempotency rules, and caveats. Example: preInstallManifests:   - apiVersion: external-secrets.io/v1beta1     kind: ExternalSecret     metadata:       name: langsmith-app     spec:       refreshInterval: 1h       secretStoreRef:         name: vault-backend         kind: ClusterSecretStore       target:         name: langsmith-app-secret         creationPolicy: Orphan       data:         - secretKey: langsmith_license_key           remoteRef:             key: secret/langsmith/app             property: langsmith_license_key |
| rustfs.accessKey | string | `"langsmith"` | RustFS access key. Ignored when existingSecretName is set. |
| rustfs.accessKeySecretKey | string | `"access_key"` |  |
| rustfs.bucketJob.affinity | object | `{}` |  |
| rustfs.bucketJob.annotations | object | `{}` |  |
| rustfs.bucketJob.backoffLimit | int | `10` |  |
| rustfs.bucketJob.extraEnv | list | `[]` |  |
| rustfs.bucketJob.initContainers | list | `[]` |  |
| rustfs.bucketJob.labels | object | `{}` |  |
| rustfs.bucketJob.nodeSelector | object | `{}` |  |
| rustfs.bucketJob.podSecurityContext.runAsGroup | int | `10001` |  |
| rustfs.bucketJob.podSecurityContext.runAsNonRoot | bool | `true` |  |
| rustfs.bucketJob.podSecurityContext.runAsUser | int | `10001` |  |
| rustfs.bucketJob.priorityClassName | string | `""` | Optional priority class for the bucket Job. |
| rustfs.bucketJob.resources.requests.cpu | string | `"50m"` |  |
| rustfs.bucketJob.resources.requests.memory | string | `"64Mi"` |  |
| rustfs.bucketJob.securityContext.allowPrivilegeEscalation | bool | `false` |  |
| rustfs.bucketJob.securityContext.capabilities.drop[0] | string | `"ALL"` |  |
| rustfs.bucketJob.securityContext.readOnlyRootFilesystem | bool | `true` |  |
| rustfs.bucketJob.tolerations | list | `[]` |  |
| rustfs.bucketJob.volumeMounts | list | `[]` |  |
| rustfs.bucketJob.volumes | list | `[]` |  |
| rustfs.bucketName | string | `"langsmith"` | Bucket the chart creates in RustFS and LangSmith stores blobs in. |
| rustfs.containerPort | int | `9000` |  |
| rustfs.existingSecretName | string | `""` | Existing secret holding the RustFS credentials under accessKeySecretKey and secretKeySecretKey. |
| rustfs.name | string | `"rustfs"` |  |
| rustfs.pdb.annotations | object | `{}` |  |
| rustfs.pdb.enabled | bool | `false` |  |
| rustfs.pdb.labels | object | `{}` |  |
| rustfs.pdb.minAvailable | int | `1` |  |
| rustfs.secretKey | string | `""` | RustFS secret key. Ignored when existingSecretName is set. When empty, the chart keeps the key from an earlier install, or derives one from config.apiKeySalt, so `helm template` renders (for example Argo CD) get the same key every time. With config.existingSecretName and no apiKeySalt in values, set this or existingSecretName: the chart would otherwise generate a new random key on every `helm template` render. |
| rustfs.secretKeySecretKey | string | `"secret_key"` |  |
| rustfs.service.annotations | object | `{}` |  |
| rustfs.service.labels | object | `{}` |  |
| rustfs.service.loadBalancerIP | string | `""` |  |
| rustfs.service.loadBalancerSourceRanges | list | `[]` |  |
| rustfs.service.port | int | `9000` |  |
| rustfs.service.type | string | `"ClusterIP"` |  |
| rustfs.serviceAccount.annotations | object | `{}` |  |
| rustfs.serviceAccount.automountServiceAccountToken | bool | `false` |  |
| rustfs.serviceAccount.create | bool | `true` |  |
| rustfs.serviceAccount.labels | object | `{}` |  |
| rustfs.serviceAccount.name | string | `""` |  |
| rustfs.statefulSet.affinity | object | `{}` |  |
| rustfs.statefulSet.annotations | object | `{}` |  |
| rustfs.statefulSet.command | list | `[]` |  |
| rustfs.statefulSet.extraContainerConfig | object | `{}` |  |
| rustfs.statefulSet.extraEnv | list | `[]` |  |
| rustfs.statefulSet.initContainers | list | `[]` |  |
| rustfs.statefulSet.labels | object | `{}` |  |
| rustfs.statefulSet.lifecycle | object | `{}` |  |
| rustfs.statefulSet.livenessProbe.failureThreshold | int | `6` |  |
| rustfs.statefulSet.livenessProbe.httpGet.path | string | `"/health"` |  |
| rustfs.statefulSet.livenessProbe.httpGet.port | string | `"rustfs"` |  |
| rustfs.statefulSet.livenessProbe.periodSeconds | int | `10` |  |
| rustfs.statefulSet.livenessProbe.timeoutSeconds | int | `1` |  |
| rustfs.statefulSet.nodeSelector | object | `{}` |  |
| rustfs.statefulSet.persistence.enabled | bool | `true` | Without persistence, stored traces are lost when the RustFS pod restarts. |
| rustfs.statefulSet.persistence.size | string | `"50Gi"` |  |
| rustfs.statefulSet.persistence.storageClassName | string | `""` |  |
| rustfs.statefulSet.persistentVolumeClaimRetentionPolicy | object | `{}` |  |
| rustfs.statefulSet.podSecurityContext.fsGroup | int | `10001` |  |
| rustfs.statefulSet.podSecurityContext.runAsGroup | int | `10001` |  |
| rustfs.statefulSet.podSecurityContext.runAsNonRoot | bool | `true` |  |
| rustfs.statefulSet.podSecurityContext.runAsUser | int | `10001` |  |
| rustfs.statefulSet.priorityClassName | string | `""` | Optional priority class for the in-chart RustFS pod. |
| rustfs.statefulSet.readinessProbe.failureThreshold | int | `6` |  |
| rustfs.statefulSet.readinessProbe.httpGet.path | string | `"/health"` |  |
| rustfs.statefulSet.readinessProbe.httpGet.port | string | `"rustfs"` |  |
| rustfs.statefulSet.readinessProbe.periodSeconds | int | `10` |  |
| rustfs.statefulSet.readinessProbe.timeoutSeconds | int | `1` |  |
| rustfs.statefulSet.resources.limits.cpu | string | `"2000m"` |  |
| rustfs.statefulSet.resources.limits.memory | string | `"4Gi"` |  |
| rustfs.statefulSet.resources.requests.cpu | string | `"500m"` |  |
| rustfs.statefulSet.resources.requests.memory | string | `"1Gi"` |  |
| rustfs.statefulSet.securityContext.allowPrivilegeEscalation | bool | `false` |  |
| rustfs.statefulSet.securityContext.capabilities.drop[0] | string | `"ALL"` |  |
| rustfs.statefulSet.sidecars | list | `[]` |  |
| rustfs.statefulSet.startupProbe.failureThreshold | int | `30` |  |
| rustfs.statefulSet.startupProbe.httpGet.path | string | `"/health"` |  |
| rustfs.statefulSet.startupProbe.httpGet.port | string | `"rustfs"` |  |
| rustfs.statefulSet.startupProbe.periodSeconds | int | `2` |  |
| rustfs.statefulSet.startupProbe.timeoutSeconds | int | `1` |  |
| rustfs.statefulSet.terminationGracePeriodSeconds | int | `30` |  |
| rustfs.statefulSet.tolerations | list | `[]` |  |
| rustfs.statefulSet.topologySpreadConstraints | list | `[]` |  |
| rustfs.statefulSet.updateStrategy | object | `{}` | Optional StatefulSet update strategy for the in-chart RustFS instance. |
| rustfs.statefulSet.volumeMounts | list | `[]` |  |
| rustfs.statefulSet.volumes | list | `[]` |  |
| sandboxes | object | `{"authProxy":{"httpProxy":{"noProxy":[],"url":""}},"callbackSigningJwk":"","clusterName":"","enabled":false,"external":{"enabled":false,"hostIngressEndpoint":""},"guestArchitecture":"","juicefs":{"bucket":"","existingSecretName":"","existingSecretRevision":"","hostMount":{"cacheDirs":["/var/cache/juicefs"],"mountOptions":["--cache-size=51200","--cache-large-write"]},"name":"sandbox-juicefs","redis":{"iamAuthProvider":"","metaURL":""},"storage":"s3","storageAccountName":""},"juicefsFormatJob":{"activeDeadlineSeconds":900,"affinity":{},"annotations":{},"labels":{},"nodeSelector":{},"podSecurityContext":{},"resources":{"requests":{"cpu":"100m","memory":"128Mi"}},"securityContext":{"allowPrivilegeEscalation":false,"capabilities":{"drop":["ALL"]}},"tolerations":[],"volumeMounts":[],"volumes":[]},"ownCluster":{"enabled":true},"proxyCa":{"existingSecretName":"","mode":"generatedSecret","secretName":"smithbox-proxy-ca"},"quotas":{"maxCpuCores":200,"maxEphemeralStorageGib":100,"maxMemoryGb":400,"maxSandboxes":1000,"minEphemeralStorageGb":1},"sandboxHost":{"autoscaling":{"enabled":false,"headroomHosts":1,"maxReplicas":10,"minReplicas":1,"scaleDownStabilizationSeconds":300,"targetUtilizationPercent":70},"deployment":{"annotations":{},"extraEnv":[],"initContainers":[],"labels":{},"nodeSelector":{},"podAnnotations":{},"podSecurityContext":{},"priorityClassName":"","readinessProbe":{"failureThreshold":3,"initialDelaySeconds":5,"periodSeconds":10,"tcpSocket":{"port":"http"},"timeoutSeconds":3},"replicas":1,"resources":{"requests":{"cpu":"2","memory":"2Gi"}},"securityContext":{"privileged":true},"sidecars":[],"terminationGracePeriodSeconds":300,"tolerations":[{"effect":"NoSchedule","key":"sandbox.langsmith.com/host","operator":"Equal","value":"true"}],"volumeMounts":[],"volumes":[]},"existingSecretName":"","name":"sandbox-host","pdb":{"annotations":{},"enabled":false,"labels":{},"maxUnavailable":1},"pools":{},"rbac":{"annotations":{},"create":true,"labels":{}},"serviceAccount":{"annotations":{},"automountServiceAccountToken":true,"create":true,"labels":{},"name":""}},"serviceAuth":{"previousSecret":"","previousSecretKey":"","secret":"","secretKey":""},"serviceUrlBaseUrl":""}` | LangSmith Sandboxes on AWS/EKS, GCP/GKE, or Azure/AKS. By default this release deploys the sandbox runtime (sandbox-host) in this cluster; with external.enabled the runtime is installed separately with the langsmith-sandbox chart. |
| sandboxes.authProxy.httpProxy | object | `{"noProxy":[],"url":""}` | Route sandbox egress (the sandbox auth proxy's upstream connections) through a corporate HTTP forward proxy, as an HTTP_PROXY/HTTPS_PROXY client would: plain HTTP as standard proxy requests, HTTPS and other TCP through CONNECT. The proxy must allow CONNECT to 443 and any other TCP ports sandboxes use; nothing falls back to direct access. |
| sandboxes.authProxy.httpProxy.noProxy | list | `[]` | Destinations dialed directly instead of through the proxy, with standard NO_PROXY matching: "internal.corp" matches the host and its subdomains, ".internal.corp" only subdomains, plus IP addresses, CIDR ranges such as "10.0.0.0/8", "host:port" entries, and "*". |
| sandboxes.authProxy.httpProxy.url | string | `""` | Proxy URL, `http://host:port` or `https://host:port` (TLS to the proxy itself, verified against config.customCa when set, otherwise the system roots); empty sends egress directly. A private address is allowed. For Basic proxy authentication use `http://user:password@host:port`, percent-encoding reserved characters; sandboxes never see the credentials. Stored in the LangSmith app Secret, or set key `sandbox_egress_proxy_url` in config.existingSecretName instead. |
| sandboxes.callbackSigningJwk | string | `""` | Private JWK signing sandbox callbacks, or key `sandbox_callback_signing_jwk` in config.existingSecretName. Needs config.hostname for the issuer, or signing fails closed. |
| sandboxes.clusterName | string | `""` | Name of the sandbox runtime cluster this install uses, set as SANDBOX_K8S_CLUSTER_NAME on platform-backend and ingest-queue. Empty keeps the default, `incluster`. Choose it at install time: renaming hides every existing sandbox, private registry and host record. Do not also set SANDBOX_K8S_CLUSTER_NAME through extraEnv. |
| sandboxes.external.enabled | bool | `false` | If enabled, the sandbox runtime is installed outside this release with the langsmith-sandbox chart, usually in a dedicated cluster, and this release deploys no sandbox-host. It keeps the Sandbox API and control plane. The external runtime must be the langsmith-sandbox chart on this chart's appVersion; other runtimes are not supported. |
| sandboxes.external.hostIngressEndpoint | string | `""` | Optional origin through which the LangSmith control plane reaches the external runtime's sandbox-host, usually the langsmith-sandbox chart's host ingress. Use an `https://` origin. Leave empty to call node IPs on port 19190 directly; that traffic is plain HTTP, so do this only on a private network you trust. No path or trailing slash. |
| sandboxes.guestArchitecture | string | `""` | CPU architecture of the default sandbox-host nodes, `amd64` or `arm64`, set as SANDBOX_GUEST_ARCHITECTURE on platform-backend and ingest-queue. Sandboxes that name no architecture, and snapshot builds, run on hosts of it. Set `arm64` when the default hosts run on arm64 nodes, and set it whenever hosts of two architectures serve this install (host pools here or in the langsmith-sandbox release); required with sandboxHost.pools enabled. Empty places sandboxes on any host and checks images for amd64. Do not also set SANDBOX_GUEST_ARCHITECTURE through extraEnv. |
| sandboxes.juicefs.bucket | string | `""` | Object storage bucket/root URL used by JuiceFS. For AWS S3, use a region-explicit endpoint such as `https://bucket-name.s3.us-west-2.amazonaws.com`; do not use the `s3://bucket-name` shorthand because JuiceFS then infers region with GetBucketLocation. For GCS, use `gs://bucket-name`. Use `sandboxes.juicefs.name` for JuiceFS volume isolation instead of deployment-specific bucket paths. |
| sandboxes.juicefs.existingSecretName | string | `""` | Existing Secret containing JuiceFS config keys `name`, `metaurl`, `storage`, and `bucket`. For Azure Blob Storage, set `access-key` to the storage account name. Set `secret-key` only for account-key authentication. The formatter Job reads the Secret; sandbox-host receives only `metaurl`. When set, the chart does not create the config Secret and the corresponding values above are ignored. To apply changed contents, rename the Secret or bump `existingSecretRevision`. |
| sandboxes.juicefs.existingSecretRevision | string | `""` | Set to a new value after changing the contents of `existingSecretName` to rerun the format Job and roll sandbox-host. |
| sandboxes.juicefs.hostMount.cacheDirs | list | `["/var/cache/juicefs"]` | Node host paths used for the JuiceFS cache. Each path is mounted into sandbox-host and combined into one JuiceFS cache-dir option. Back these paths with node-local storage; their contents survive pod rollouts on the same node but not node replacement. |
| sandboxes.juicefs.hostMount.mountOptions | list | `["--cache-size=51200","--cache-large-write"]` | Additional JuiceFS CLI options passed to sandbox-host. The chart derives cache-dir from cacheDirs; do not set it here. The default cache-size is a conservative 50 GiB shared across the configured directories. |
| sandboxes.juicefs.name | string | `"sandbox-juicefs"` | JuiceFS volume name. Use a flat DNS-label-style name only; slashes and object-store subpaths are not supported here. JuiceFS stores objects under `<name>/` inside the configured bucket. |
| sandboxes.juicefs.redis.iamAuthProvider | string | `""` | IAM authentication provider for the JuiceFS Redis. Valid values: "", "azure" and "gcp". Uses workload identity on sandbox-host and the formatter Job; on GKE, sandbox-host uses hostNetwork and so authenticates as its node's service account. |
| sandboxes.juicefs.redis.metaURL | string | `""` | JuiceFS Redis metadata URL. Redis metadata engines must use maxmemory-policy noeviction. For Redis Cluster, the `/DB` path is used by JuiceFS as a hash-tag key prefix rather than a Redis logical database. |
| sandboxes.juicefs.storage | string | `"s3"` | Object storage backend used by JuiceFS for sandboxes. Supported values are `s3` for AWS/EKS, `gs` for GCP/GKE, and `wasb` for Azure/AKS. |
| sandboxes.juicefs.storageAccountName | string | `""` | Azure storage account name used by JuiceFS. Required when sandboxes.juicefs.storage is `wasb`. |
| sandboxes.juicefsFormatJob.activeDeadlineSeconds | int | `900` | Time limit for the JuiceFS formatter Job, in seconds. It includes scheduling and the pull of the sandbox-host image, which can take minutes on a new node. |
| sandboxes.juicefsFormatJob.affinity | object | `{}` | Affinity rules for the JuiceFS formatter pod. |
| sandboxes.juicefsFormatJob.annotations | object | `{}` | Additional annotations applied to the JuiceFS formatter Job and pod. |
| sandboxes.juicefsFormatJob.labels | object | `{}` | Additional labels applied to the JuiceFS formatter pod. For Azure Workload Identity, set `azure.workload.identity/use` to `true`. |
| sandboxes.juicefsFormatJob.nodeSelector | object | `{}` | Node selector for the JuiceFS formatter pod. Defaults to the sandbox-host node selector when empty. |
| sandboxes.juicefsFormatJob.podSecurityContext | object | `{}` | Pod security context for the JuiceFS formatter pod. |
| sandboxes.juicefsFormatJob.resources | object | `{"requests":{"cpu":"100m","memory":"128Mi"}}` | Resource requests and limits for the JuiceFS formatter container. |
| sandboxes.juicefsFormatJob.securityContext | object | `{"allowPrivilegeEscalation":false,"capabilities":{"drop":["ALL"]}}` | Container security context for the JuiceFS formatter container. |
| sandboxes.juicefsFormatJob.tolerations | list | `[]` | Tolerations for the JuiceFS formatter pod. Defaults to the sandbox-host tolerations when empty. |
| sandboxes.juicefsFormatJob.volumeMounts | list | `[]` | Additional volume mounts for the JuiceFS formatter container. Mount the same files as sandbox-host, so both read the metadata URL the same way. |
| sandboxes.juicefsFormatJob.volumes | list | `[]` | Additional volumes for the JuiceFS formatter pod, for example a Secret holding the Redis CA that `tls-ca-cert-file` in the metadata URL points to. |
| sandboxes.ownCluster.enabled | bool | `true` | Whether this install runs its own sandbox cluster: the in-cluster sandbox runtime this release renders, or the external runtime when `sandboxes.external.enabled` is true. Set it to false to remove the in-cluster runtime, which stops its sandboxes, and serve sandboxes only from clusters registered through the instance admin API. It cannot be false with `sandboxes.external.enabled`. An added cluster is not configured here: register it through the instance admin API. The `serviceAuth.secretKey` of the `langsmith-sandbox` release installed in that cluster holds the registered secret, which must differ from every other cluster's, this install's own included. |
| sandboxes.proxyCa.existingSecretName | string | `""` | Existing TLS Secret containing tls.crt and tls.key for the sandbox proxy CA. This Secret can be created manually, by cert-manager, or by another external process. |
| sandboxes.proxyCa.mode | string | `"generatedSecret"` | generatedSecret creates a self-signed CA Secret with Helm and reuses it on live upgrades via lookup. In pure render/GitOps workflows where lookup cannot read the cluster, generatedSecret produces different cert material on each render; use existingSecret for deterministic manifests. |
| sandboxes.sandboxHost.autoscaling | object | `{"enabled":false,"headroomHosts":1,"maxReplicas":10,"minReplicas":1,"scaleDownStabilizationSeconds":300,"targetUtilizationPercent":70}` | Sandbox host pool autoscaling. There is no HPA or KEDA object: the elected sandbox-host resizes the Deployment itself. Unmanaged `sandbox-host.smith.langchain.com/autoscale-*` annotations override these live. |
| sandboxes.sandboxHost.autoscaling.headroomHosts | int | `1` | Spare empty hosts kept above current demand so a sandbox create rarely waits for a cold node. |
| sandboxes.sandboxHost.autoscaling.scaleDownStabilizationSeconds | int | `300` | Hold the replica target at its recent peak this long before shrinking, so load dips do not thrash the pool. |
| sandboxes.sandboxHost.autoscaling.targetUtilizationPercent | int | `70` | Target share of pool CPU capacity committed to sandboxes before scaling up. |
| sandboxes.sandboxHost.deployment.labels | object | `{}` | Additional labels applied to the sandbox-host Deployment and pod. For Azure Workload Identity, set `azure.workload.identity/use` to `true`. |
| sandboxes.sandboxHost.deployment.nodeSelector | object | `{}` | Node selector for sandbox-host pods. Required: host pods must land on KVM-capable nodes, linux/amd64 or linux/arm64, and a toleration alone does not attract them there. With host pools, match only the default pool's nodes, for example by including `kubernetes.io/arch` beside an arm64 pool, so these hosts stay on their own nodes. |
| sandboxes.sandboxHost.deployment.readinessProbe | object | `{"failureThreshold":3,"initialDelaySeconds":5,"periodSeconds":10,"tcpSocket":{"port":"http"},"timeoutSeconds":3}` | Readiness probe. The host binds its listener last, so accepting connections gates the rollout. No liveness probe: a restart mid-suspend destroys running microVMs. |
| sandboxes.sandboxHost.deployment.replicas | int | `1` | Number of sandbox-host replicas, i.e. sandbox nodes backing the pool. One host per node, so do not exceed the node count. Ignored when autoscaling is enabled. |
| sandboxes.sandboxHost.deployment.resources | object | `{"requests":{"cpu":"2","memory":"2Gi"}}` | Resource requests and limits for sandbox-host. Include the CPU and memory required by its JuiceFS mount process. |
| sandboxes.sandboxHost.deployment.securityContext | object | `{"privileged":true}` | Container security context. Must stay privileged, with a writable root: the host needs netns, iptables and mount propagation, and unpacks the guest tools image. |
| sandboxes.sandboxHost.deployment.tolerations | list | `[{"effect":"NoSchedule","key":"sandbox.langsmith.com/host","operator":"Equal","value":"true"}]` | Tolerations for sandbox-host pods. The default expects sandbox-host nodes tainted `sandbox.langsmith.com/host=true:NoSchedule`; override this if your sandbox node pool uses different taints. |
| sandboxes.sandboxHost.existingSecretName | string | `""` | Existing Secret that sandbox-host reads its service-auth key (the `sandboxes.serviceAuth` key names), `sandbox_callback_signing_jwk` and the optional `sandbox_egress_proxy_url` from, instead of the release Secret. The values must match the release Secret. Set it so the sandbox node references no key of the release Secret: the kubelet can read every Secret that a pod on its node references. |
| sandboxes.sandboxHost.name | string | `"sandbox-host"` | Component name for sandbox-host. Resources are named `<release-fullname>-<name>`, which the chart passes to the host as SANDBOX_HOST_DEPLOYMENT_NAME. |
| sandboxes.sandboxHost.pdb | object | `{"annotations":{},"enabled":false,"labels":{},"maxUnavailable":1}` | Disruption budget for sandbox-host, capping concurrent evictions since each drain suspends every microVM on that host. maxUnavailable keeps a small pool drainable; setting minAvailable overrides it. |
| sandboxes.sandboxHost.pools | object | `{}` | Extra sandbox-host Deployments keyed by pool name, a DNS label other than `default`, one per kind of sandbox node, such as arm64 nodes beside amd64 ones or a newer CPU generation beside the current one. The settings above stay the default pool. A pool takes `enabled`; `deployment` and `autoscaling` settings merged over the ones above (maps merge key by key, lists and scalars replace); and `cacheDirs`, replacing sandboxes.juicefs.hostMount.cacheDirs on its nodes. Its `deployment.nodeSelector` replaces the default's and defaults to `sandbox.langsmith.com/host-pool: <pool>`; tolerations are inherited. Each pool runs as `<release-fullname>-<name>-<pool>`; with autoscaling enabled, each pool sizes itself. Give each pool nodes that no other pool's node selector, the default's included, matches. Examples: `arm64: {enabled: true, deployment: {nodeSelector: {kubernetes.io/arch: arm64}}}`; `amd64-next: {enabled: true}` on nodes labeled only `sandbox.langsmith.com/host-pool=amd64-next`. Requires sandboxes.guestArchitecture. |
| sandboxes.sandboxHost.serviceAccount.annotations | object | `{}` | Annotations applied to the sandbox-host ServiceAccount. Attach the AWS IRSA, GCP Workload Identity, or Azure Workload Identity that grants access to the JuiceFS object-storage bucket here. |
| sandboxes.serviceAuth.previousSecret | string | `""` | Previous sandbox service-auth secret, accepted alongside the current one during a rotation. Stored as `sandbox_service_auth_secret_previous` in the chart-managed Secret. With config.existingSecretName, use `previousSecretKey` instead. |
| sandboxes.serviceAuth.previousSecretKey | string | `""` | Key in config.existingSecretName holding the previous sandbox service-auth secret during a rotation. Empty sets none. |
| sandboxes.serviceAuth.secret | string | `""` | Sandbox service-auth secret (SANDBOX_X_SERVICE_AUTH_JWT_SECRET), which signs calls between the control plane and sandbox hosts. Stored as `sandbox_service_auth_secret` in the chart-managed Secret. Required with external.enabled, as a new random value different from `config.apiKeySalt`. With the embedded runtime, empty keeps today's value, `config.apiKeySalt`. With config.existingSecretName, put it in that Secret and set `secretKey` instead. |
| sandboxes.serviceAuth.secretKey | string | `""` | Key in config.existingSecretName holding the sandbox service-auth secret. Empty uses `api_key_salt`, today's shared value, which an external runtime (external.enabled) does not allow; point it at a dedicated key to give sandboxes their own secret. Leave empty when the chart manages the Secret. |
| sandboxes.serviceUrlBaseUrl | string | `""` | Base URL for reaching HTTP services inside sandboxes. Needs wildcard DNS and TLS for `*.<host>`; with ingress.enabled the chart adds the wildcard rule. http(s) origin only, no path. |
| smithdb.cache.storageClassName | string | `""` | StorageClass for the generated SmithDB cache volumes. Empty uses the cluster default. A component's deployment.volumes replaces the generated volume. |
| smithdb.clusterManager.containerGrpcPort | int | `8091` |  |
| smithdb.clusterManager.containerPort | int | `8090` |  |
| smithdb.clusterManager.deployment.affinity | object | `{}` |  |
| smithdb.clusterManager.deployment.annotations | object | `{}` |  |
| smithdb.clusterManager.deployment.command[0] | string | `"./smithdb"` |  |
| smithdb.clusterManager.deployment.command[1] | string | `"clustermanager"` |  |
| smithdb.clusterManager.deployment.extraContainerConfig | object | `{}` |  |
| smithdb.clusterManager.deployment.extraEnv | list | `[]` |  |
| smithdb.clusterManager.deployment.initContainers | list | `[]` |  |
| smithdb.clusterManager.deployment.labels | object | `{}` |  |
| smithdb.clusterManager.deployment.nodeSelector | object | `{}` |  |
| smithdb.clusterManager.deployment.podSecurityContext | object | `{}` |  |
| smithdb.clusterManager.deployment.priorityClassName | string | `""` |  |
| smithdb.clusterManager.deployment.probes.livenessProbe.failureThreshold | int | `6` |  |
| smithdb.clusterManager.deployment.probes.livenessProbe.httpGet.path | string | `"/health"` |  |
| smithdb.clusterManager.deployment.probes.livenessProbe.httpGet.port | string | `"http"` |  |
| smithdb.clusterManager.deployment.probes.livenessProbe.periodSeconds | int | `10` |  |
| smithdb.clusterManager.deployment.probes.livenessProbe.timeoutSeconds | int | `1` |  |
| smithdb.clusterManager.deployment.probes.readinessProbe.failureThreshold | int | `6` |  |
| smithdb.clusterManager.deployment.probes.readinessProbe.httpGet.path | string | `"/health"` |  |
| smithdb.clusterManager.deployment.probes.readinessProbe.httpGet.port | string | `"http"` |  |
| smithdb.clusterManager.deployment.probes.readinessProbe.periodSeconds | int | `10` |  |
| smithdb.clusterManager.deployment.probes.readinessProbe.timeoutSeconds | int | `1` |  |
| smithdb.clusterManager.deployment.probes.startupProbe.failureThreshold | int | `6` |  |
| smithdb.clusterManager.deployment.probes.startupProbe.httpGet.path | string | `"/health"` |  |
| smithdb.clusterManager.deployment.probes.startupProbe.httpGet.port | string | `"http"` |  |
| smithdb.clusterManager.deployment.probes.startupProbe.periodSeconds | int | `10` |  |
| smithdb.clusterManager.deployment.probes.startupProbe.timeoutSeconds | int | `1` |  |
| smithdb.clusterManager.deployment.replicas | int | `1` |  |
| smithdb.clusterManager.deployment.securityContext | object | `{}` |  |
| smithdb.clusterManager.deployment.sidecars | list | `[]` |  |
| smithdb.clusterManager.deployment.terminationGracePeriodSeconds | int | `30` |  |
| smithdb.clusterManager.deployment.tolerations | list | `[]` |  |
| smithdb.clusterManager.deployment.topologySpreadConstraints | list | `[]` |  |
| smithdb.clusterManager.deployment.volumeMounts | list | `[]` |  |
| smithdb.clusterManager.deployment.volumes | list | `[]` |  |
| smithdb.clusterManager.name | string | `"cluster-manager"` |  |
| smithdb.clusterManager.pdb | object | `{}` |  |
| smithdb.clusterManager.service.annotations | object | `{}` |  |
| smithdb.clusterManager.service.labels | object | `{}` |  |
| smithdb.clusterManager.service.port | int | `8091` |  |
| smithdb.commonEnv | list | `[]` | Extra env vars for every SmithDB workload. Overrides chart-managed env vars of the same name. A name set here and in a component's extraEnv fails the render. |
| smithdb.commonInitContainers | list | `[]` | Common init containers added to every SmithDB component Deployment and Job. Set restartPolicy: Always to configure a Kubernetes sidecar container. |
| smithdb.compaction.containerGrpcPort | int | `8071` |  |
| smithdb.compaction.containerPort | int | `8070` |  |
| smithdb.compaction.deployment.affinity | object | `{}` |  |
| smithdb.compaction.deployment.annotations | object | `{}` |  |
| smithdb.compaction.deployment.command[0] | string | `"./smithdb"` |  |
| smithdb.compaction.deployment.command[1] | string | `"compaction"` |  |
| smithdb.compaction.deployment.command[2] | string | `"scheduler"` |  |
| smithdb.compaction.deployment.extraContainerConfig | object | `{}` |  |
| smithdb.compaction.deployment.extraEnv | list | `[]` |  |
| smithdb.compaction.deployment.initContainers | list | `[]` |  |
| smithdb.compaction.deployment.labels | object | `{}` |  |
| smithdb.compaction.deployment.nodeSelector | object | `{}` |  |
| smithdb.compaction.deployment.podSecurityContext | object | `{}` |  |
| smithdb.compaction.deployment.priorityClassName | string | `""` |  |
| smithdb.compaction.deployment.probes.livenessProbe.failureThreshold | int | `6` |  |
| smithdb.compaction.deployment.probes.livenessProbe.httpGet.path | string | `"/health"` |  |
| smithdb.compaction.deployment.probes.livenessProbe.httpGet.port | string | `"http"` |  |
| smithdb.compaction.deployment.probes.livenessProbe.periodSeconds | int | `10` |  |
| smithdb.compaction.deployment.probes.livenessProbe.timeoutSeconds | int | `1` |  |
| smithdb.compaction.deployment.probes.readinessProbe.failureThreshold | int | `6` |  |
| smithdb.compaction.deployment.probes.readinessProbe.httpGet.path | string | `"/health"` |  |
| smithdb.compaction.deployment.probes.readinessProbe.httpGet.port | string | `"http"` |  |
| smithdb.compaction.deployment.probes.readinessProbe.periodSeconds | int | `10` |  |
| smithdb.compaction.deployment.probes.readinessProbe.timeoutSeconds | int | `1` |  |
| smithdb.compaction.deployment.probes.startupProbe.failureThreshold | int | `6` |  |
| smithdb.compaction.deployment.probes.startupProbe.httpGet.path | string | `"/health"` |  |
| smithdb.compaction.deployment.probes.startupProbe.httpGet.port | string | `"http"` |  |
| smithdb.compaction.deployment.probes.startupProbe.periodSeconds | int | `10` |  |
| smithdb.compaction.deployment.probes.startupProbe.timeoutSeconds | int | `1` |  |
| smithdb.compaction.deployment.replicas | int | `1` |  |
| smithdb.compaction.deployment.securityContext | object | `{}` |  |
| smithdb.compaction.deployment.sidecars | list | `[]` |  |
| smithdb.compaction.deployment.terminationGracePeriodSeconds | int | `30` |  |
| smithdb.compaction.deployment.tolerations | list | `[]` |  |
| smithdb.compaction.deployment.topologySpreadConstraints | list | `[]` |  |
| smithdb.compaction.deployment.volumeMounts | list | `[]` |  |
| smithdb.compaction.deployment.volumes | list | `[]` |  |
| smithdb.compaction.name | string | `"compaction"` |  |
| smithdb.compaction.pdb.annotations | object | `{}` |  |
| smithdb.compaction.pdb.enabled | bool | `false` |  |
| smithdb.compaction.pdb.labels | object | `{}` |  |
| smithdb.compaction.pdb.minAvailable | int | `1` |  |
| smithdb.compaction.service.annotations | object | `{}` |  |
| smithdb.compaction.service.labels | object | `{}` |  |
| smithdb.compaction.service.port | int | `8071` |  |
| smithdb.compactionWorker.autoscaling.hpa.enabled | bool | `true` |  |
| smithdb.compactionWorker.autoscaling.hpa.maxReplicas | int | `10` |  |
| smithdb.compactionWorker.autoscaling.hpa.minReplicas | int | `1` |  |
| smithdb.compactionWorker.autoscaling.hpa.scaleDownStabilizationWindowSeconds | int | `300` |  |
| smithdb.compactionWorker.autoscaling.hpa.scalePodCount | int | `1` |  |
| smithdb.compactionWorker.autoscaling.hpa.scaleUpStabilizationWindowSeconds | int | `120` |  |
| smithdb.compactionWorker.autoscaling.hpa.targetCPUUtilizationPercentage | int | `60` |  |
| smithdb.compactionWorker.autoscaling.keda.annotations | object | `{}` |  |
| smithdb.compactionWorker.autoscaling.keda.cooldownPeriod | int | `300` |  |
| smithdb.compactionWorker.autoscaling.keda.enabled | bool | `false` |  |
| smithdb.compactionWorker.autoscaling.keda.initialCooldownPeriod | int | `0` |  |
| smithdb.compactionWorker.autoscaling.keda.labels | object | `{}` |  |
| smithdb.compactionWorker.autoscaling.keda.maxReplicaCount | int | `10` |  |
| smithdb.compactionWorker.autoscaling.keda.minReplicaCount | int | `1` |  |
| smithdb.compactionWorker.autoscaling.keda.pendingJobsThreshold | string | `"60"` | Number of pending compaction jobs per worker. |
| smithdb.compactionWorker.autoscaling.keda.pollingInterval | int | `30` |  |
| smithdb.compactionWorker.autoscaling.keda.scaleDownStabilizationWindowSeconds | int | `300` |  |
| smithdb.compactionWorker.autoscaling.keda.scalePodCount | int | `1` |  |
| smithdb.compactionWorker.autoscaling.keda.scaleUpStabilizationWindowSeconds | int | `120` |  |
| smithdb.compactionWorker.autoscaling.keda.targetCPUUtilizationPercentage | int | `60` |  |
| smithdb.compactionWorker.containerPort | int | `9000` |  |
| smithdb.compactionWorker.deployment.affinity | object | `{}` |  |
| smithdb.compactionWorker.deployment.annotations | object | `{}` |  |
| smithdb.compactionWorker.deployment.command[0] | string | `"./smithdb"` |  |
| smithdb.compactionWorker.deployment.command[1] | string | `"compaction"` |  |
| smithdb.compactionWorker.deployment.command[2] | string | `"worker"` |  |
| smithdb.compactionWorker.deployment.extraContainerConfig | object | `{}` |  |
| smithdb.compactionWorker.deployment.extraEnv | list | `[]` |  |
| smithdb.compactionWorker.deployment.initContainers | list | `[]` |  |
| smithdb.compactionWorker.deployment.labels | object | `{}` |  |
| smithdb.compactionWorker.deployment.nodeSelector | object | `{}` |  |
| smithdb.compactionWorker.deployment.podSecurityContext.fsGroup | int | `1001` |  |
| smithdb.compactionWorker.deployment.priorityClassName | string | `""` |  |
| smithdb.compactionWorker.deployment.probes.livenessProbe.failureThreshold | int | `6` |  |
| smithdb.compactionWorker.deployment.probes.livenessProbe.httpGet.path | string | `"/health"` |  |
| smithdb.compactionWorker.deployment.probes.livenessProbe.httpGet.port | string | `"http"` |  |
| smithdb.compactionWorker.deployment.probes.livenessProbe.periodSeconds | int | `10` |  |
| smithdb.compactionWorker.deployment.probes.livenessProbe.timeoutSeconds | int | `1` |  |
| smithdb.compactionWorker.deployment.probes.readinessProbe.failureThreshold | int | `6` |  |
| smithdb.compactionWorker.deployment.probes.readinessProbe.httpGet.path | string | `"/health"` |  |
| smithdb.compactionWorker.deployment.probes.readinessProbe.httpGet.port | string | `"http"` |  |
| smithdb.compactionWorker.deployment.probes.readinessProbe.periodSeconds | int | `10` |  |
| smithdb.compactionWorker.deployment.probes.readinessProbe.timeoutSeconds | int | `1` |  |
| smithdb.compactionWorker.deployment.probes.startupProbe.failureThreshold | int | `6` |  |
| smithdb.compactionWorker.deployment.probes.startupProbe.httpGet.path | string | `"/health"` |  |
| smithdb.compactionWorker.deployment.probes.startupProbe.httpGet.port | string | `"http"` |  |
| smithdb.compactionWorker.deployment.probes.startupProbe.periodSeconds | int | `10` |  |
| smithdb.compactionWorker.deployment.probes.startupProbe.timeoutSeconds | int | `1` |  |
| smithdb.compactionWorker.deployment.replicas | int | `2` |  |
| smithdb.compactionWorker.deployment.securityContext | object | `{}` |  |
| smithdb.compactionWorker.deployment.sidecars | list | `[]` |  |
| smithdb.compactionWorker.deployment.terminationGracePeriodSeconds | int | `120` |  |
| smithdb.compactionWorker.deployment.tolerations | list | `[]` |  |
| smithdb.compactionWorker.deployment.topologySpreadConstraints | list | `[]` |  |
| smithdb.compactionWorker.deployment.volumeMounts[0].mountPath | string | `"/tmp"` |  |
| smithdb.compactionWorker.deployment.volumeMounts[0].name | string | `"cache"` |  |
| smithdb.compactionWorker.maxConcurrentJobs | string | `""` | Maximum concurrent jobs per compaction worker. Empty uses the SmithDB default. |
| smithdb.compactionWorker.name | string | `"compaction-worker"` |  |
| smithdb.compactionWorker.pdb.annotations | object | `{}` |  |
| smithdb.compactionWorker.pdb.enabled | bool | `false` |  |
| smithdb.compactionWorker.pdb.labels | object | `{}` |  |
| smithdb.compactionWorker.pdb.minAvailable | int | `1` |  |
| smithdb.config.existingSecretName | string | `""` | Existing secret containing SmithDB metastore credentials. |
| smithdb.config.metastore.databaseSecretKey | string | `""` |  |
| smithdb.config.metastore.hostSecretKey | string | `""` |  |
| smithdb.config.metastore.iamAuthProvider | string | `""` |  |
| smithdb.config.metastore.iamUsername | string | `""` |  |
| smithdb.config.metastore.passwordSecretKey | string | `""` |  |
| smithdb.config.metastore.port | string | `"5432"` |  |
| smithdb.config.metastore.useSsl | bool | `false` |  |
| smithdb.config.metastore.usernameSecretKey | string | `""` |  |
| smithdb.config.objectStore.azure.accessKeySecretKey | string | `""` | Key in smithdb.config.existingSecretName for a storage account access key. Leave empty when using Azure Workload Identity. |
| smithdb.config.objectStore.azure.accountName | string | `""` | Azure Storage account name. Required when type is azure. |
| smithdb.config.objectStore.azure.allowHttp | bool | `false` | Allow plain HTTP for endpoint overrides, such as local emulators. |
| smithdb.config.objectStore.azure.endpoint | string | `""` | Optional Azure Blob service endpoint override. |
| smithdb.config.objectStore.bucket | string | `""` |  |
| smithdb.config.objectStore.gcs.endpoint | string | `""` | Optional GCS endpoint override, such as a sovereign cloud storage endpoint. A trailing slash is removed. |
| smithdb.config.objectStore.s3.accessKeyIdSecretKey | string | `""` | Keys in smithdb.config.existingSecretName for static S3 credentials. Set both to "" when using ambient cloud identity, such as IRSA. |
| smithdb.config.objectStore.s3.endpoint | string | `""` |  |
| smithdb.config.objectStore.s3.kmsEncryptionEnabled | bool | `false` | Send SSE-KMS encryption headers on S3 writes. Same semantics as config.blobStorage.kmsEncryptionEnabled. |
| smithdb.config.objectStore.s3.kmsKeyArn | string | `""` | KMS key ARN for SSE-KMS. When empty, S3 encrypts with the AWS managed aws/s3 key, not the bucket default key. |
| smithdb.config.objectStore.s3.region | string | `""` | Defaults to the SmithDB S3 client default when empty. |
| smithdb.config.objectStore.s3.secretAccessKeySecretKey | string | `""` |  |
| smithdb.config.objectStore.type | string | `"s3"` | Supported values: s3, gcs, azure. |
| smithdb.enabled | bool | `false` | SmithDB is opt-in. Setup guide: https://docs.langchain.com/langsmith/self-host-smithdb. Users are encouraged to reach out to LangChain support (https://support.langchain.com/) before enabling it. |
| smithdb.exportQuery.autoscaling.hpa.enabled | bool | `true` |  |
| smithdb.exportQuery.autoscaling.hpa.maxReplicas | int | `5` |  |
| smithdb.exportQuery.autoscaling.hpa.minReplicas | int | `1` |  |
| smithdb.exportQuery.autoscaling.hpa.scaleDownStabilizationWindowSeconds | int | `900` |  |
| smithdb.exportQuery.autoscaling.hpa.scalePodCount | int | `1` |  |
| smithdb.exportQuery.autoscaling.hpa.scaleUpStabilizationWindowSeconds | int | `300` |  |
| smithdb.exportQuery.autoscaling.hpa.targetCPUUtilizationPercentage | int | `40` |  |
| smithdb.exportQuery.autoscaling.keda.enabled | bool | `false` | Requires KEDA to be installed. Set `autoscaling.hpa.enabled: false` when enabling. |
| smithdb.exportQuery.autoscaling.keda.maxReplicaCount | int | `5` |  |
| smithdb.exportQuery.autoscaling.keda.minReplicaCount | int | `1` |  |
| smithdb.exportQuery.autoscaling.keda.triggers | list | `[]` | Complete list of [KEDA triggers](https://keda.sh/docs/2.18/scalers/), such as cron. Required when KEDA is enabled. |
| smithdb.exportQuery.containerGrpcPort | int | `8080` |  |
| smithdb.exportQuery.containerPort | int | `8060` |  |
| smithdb.exportQuery.deployment.affinity | object | `{}` |  |
| smithdb.exportQuery.deployment.annotations | object | `{}` |  |
| smithdb.exportQuery.deployment.command[0] | string | `"./smithdb"` |  |
| smithdb.exportQuery.deployment.command[1] | string | `"query"` |  |
| smithdb.exportQuery.deployment.extraContainerConfig | object | `{}` |  |
| smithdb.exportQuery.deployment.extraEnv | list | `[]` |  |
| smithdb.exportQuery.deployment.initContainers | list | `[]` |  |
| smithdb.exportQuery.deployment.labels | object | `{}` |  |
| smithdb.exportQuery.deployment.nodeSelector | object | `{}` |  |
| smithdb.exportQuery.deployment.podSecurityContext.fsGroup | int | `1001` |  |
| smithdb.exportQuery.deployment.priorityClassName | string | `""` |  |
| smithdb.exportQuery.deployment.probes.livenessProbe.failureThreshold | int | `6` |  |
| smithdb.exportQuery.deployment.probes.livenessProbe.httpGet.path | string | `"/health"` |  |
| smithdb.exportQuery.deployment.probes.livenessProbe.httpGet.port | string | `"http"` |  |
| smithdb.exportQuery.deployment.probes.livenessProbe.periodSeconds | int | `10` |  |
| smithdb.exportQuery.deployment.probes.livenessProbe.timeoutSeconds | int | `1` |  |
| smithdb.exportQuery.deployment.probes.readinessProbe.failureThreshold | int | `6` |  |
| smithdb.exportQuery.deployment.probes.readinessProbe.httpGet.path | string | `"/health"` |  |
| smithdb.exportQuery.deployment.probes.readinessProbe.httpGet.port | string | `"http"` |  |
| smithdb.exportQuery.deployment.probes.readinessProbe.periodSeconds | int | `10` |  |
| smithdb.exportQuery.deployment.probes.readinessProbe.timeoutSeconds | int | `1` |  |
| smithdb.exportQuery.deployment.probes.startupProbe.failureThreshold | int | `6` |  |
| smithdb.exportQuery.deployment.probes.startupProbe.httpGet.path | string | `"/health"` |  |
| smithdb.exportQuery.deployment.probes.startupProbe.httpGet.port | string | `"http"` |  |
| smithdb.exportQuery.deployment.probes.startupProbe.periodSeconds | int | `10` |  |
| smithdb.exportQuery.deployment.probes.startupProbe.timeoutSeconds | int | `1` |  |
| smithdb.exportQuery.deployment.replicas | int | `1` |  |
| smithdb.exportQuery.deployment.securityContext | object | `{}` |  |
| smithdb.exportQuery.deployment.sidecars | list | `[]` |  |
| smithdb.exportQuery.deployment.strategy.rollingUpdate.maxSurge | int | `1` |  |
| smithdb.exportQuery.deployment.strategy.rollingUpdate.maxUnavailable | int | `0` |  |
| smithdb.exportQuery.deployment.strategy.type | string | `"RollingUpdate"` |  |
| smithdb.exportQuery.deployment.terminationGracePeriodSeconds | int | `30` |  |
| smithdb.exportQuery.deployment.tolerations | list | `[]` |  |
| smithdb.exportQuery.deployment.topologySpreadConstraints | list | `[]` |  |
| smithdb.exportQuery.deployment.volumeMounts[0].mountPath | string | `"/data"` |  |
| smithdb.exportQuery.deployment.volumeMounts[0].name | string | `"cache"` |  |
| smithdb.exportQuery.enabled | bool | `false` |  |
| smithdb.exportQuery.name | string | `"export"` |  |
| smithdb.exportQuery.pdb.annotations | object | `{}` |  |
| smithdb.exportQuery.pdb.enabled | bool | `false` |  |
| smithdb.exportQuery.pdb.labels | object | `{}` |  |
| smithdb.exportQuery.pdb.minAvailable | int | `1` |  |
| smithdb.exportQuery.service.annotations | object | `{}` |  |
| smithdb.exportQuery.service.labels | object | `{}` |  |
| smithdb.exportQuery.service.port | int | `8080` |  |
| smithdb.ingestion.autoscaling.hpa.enabled | bool | `true` |  |
| smithdb.ingestion.autoscaling.hpa.maxReplicas | int | `10` |  |
| smithdb.ingestion.autoscaling.hpa.minReplicas | int | `1` |  |
| smithdb.ingestion.autoscaling.hpa.scaleDownStabilizationWindowSeconds | int | `900` |  |
| smithdb.ingestion.autoscaling.hpa.scalePodCount | int | `1` |  |
| smithdb.ingestion.autoscaling.hpa.scaleUpStabilizationWindowSeconds | int | `300` |  |
| smithdb.ingestion.autoscaling.hpa.targetCPUUtilizationPercentage | int | `45` |  |
| smithdb.ingestion.containerGrpcPort | int | `8082` |  |
| smithdb.ingestion.containerPort | int | `8050` |  |
| smithdb.ingestion.deployment.affinity | object | `{}` |  |
| smithdb.ingestion.deployment.annotations | object | `{}` |  |
| smithdb.ingestion.deployment.command[0] | string | `"./smithdb"` |  |
| smithdb.ingestion.deployment.command[1] | string | `"ingestion"` |  |
| smithdb.ingestion.deployment.extraContainerConfig | object | `{}` |  |
| smithdb.ingestion.deployment.extraEnv[0].name | string | `"SMITHDB_INGESTION__PROCESSOR__FLUSH__DATA_DIR"` |  |
| smithdb.ingestion.deployment.extraEnv[0].value | string | `"/data"` |  |
| smithdb.ingestion.deployment.extraEnv[1].name | string | `"SMITHDB_INGESTION__RUN_SEGMENT_MANAGER__FLUSH__DATA_DIR"` |  |
| smithdb.ingestion.deployment.extraEnv[1].value | string | `"/data"` |  |
| smithdb.ingestion.deployment.initContainers | list | `[]` |  |
| smithdb.ingestion.deployment.labels | object | `{}` |  |
| smithdb.ingestion.deployment.nodeSelector | object | `{}` |  |
| smithdb.ingestion.deployment.podSecurityContext.fsGroup | int | `1001` |  |
| smithdb.ingestion.deployment.priorityClassName | string | `""` |  |
| smithdb.ingestion.deployment.probes.livenessProbe.failureThreshold | int | `6` |  |
| smithdb.ingestion.deployment.probes.livenessProbe.httpGet.path | string | `"/health"` |  |
| smithdb.ingestion.deployment.probes.livenessProbe.httpGet.port | string | `"http"` |  |
| smithdb.ingestion.deployment.probes.livenessProbe.periodSeconds | int | `10` |  |
| smithdb.ingestion.deployment.probes.livenessProbe.timeoutSeconds | int | `1` |  |
| smithdb.ingestion.deployment.probes.readinessProbe.failureThreshold | int | `6` |  |
| smithdb.ingestion.deployment.probes.readinessProbe.httpGet.path | string | `"/health"` |  |
| smithdb.ingestion.deployment.probes.readinessProbe.httpGet.port | string | `"http"` |  |
| smithdb.ingestion.deployment.probes.readinessProbe.periodSeconds | int | `10` |  |
| smithdb.ingestion.deployment.probes.readinessProbe.timeoutSeconds | int | `1` |  |
| smithdb.ingestion.deployment.probes.startupProbe.failureThreshold | int | `6` |  |
| smithdb.ingestion.deployment.probes.startupProbe.httpGet.path | string | `"/health"` |  |
| smithdb.ingestion.deployment.probes.startupProbe.httpGet.port | string | `"http"` |  |
| smithdb.ingestion.deployment.probes.startupProbe.periodSeconds | int | `10` |  |
| smithdb.ingestion.deployment.probes.startupProbe.timeoutSeconds | int | `1` |  |
| smithdb.ingestion.deployment.replicas | int | `1` |  |
| smithdb.ingestion.deployment.securityContext | object | `{}` |  |
| smithdb.ingestion.deployment.sidecars | list | `[]` |  |
| smithdb.ingestion.deployment.strategy.rollingUpdate.maxSurge | int | `1` |  |
| smithdb.ingestion.deployment.strategy.rollingUpdate.maxUnavailable | int | `0` |  |
| smithdb.ingestion.deployment.strategy.type | string | `"RollingUpdate"` |  |
| smithdb.ingestion.deployment.terminationGracePeriodSeconds | int | `300` |  |
| smithdb.ingestion.deployment.tolerations | list | `[]` |  |
| smithdb.ingestion.deployment.topologySpreadConstraints | list | `[]` |  |
| smithdb.ingestion.deployment.volumeMounts[0].mountPath | string | `"/data"` |  |
| smithdb.ingestion.deployment.volumeMounts[0].name | string | `"cache"` |  |
| smithdb.ingestion.name | string | `"ingestion"` |  |
| smithdb.ingestion.pdb.annotations | object | `{}` |  |
| smithdb.ingestion.pdb.enabled | bool | `false` |  |
| smithdb.ingestion.pdb.labels | object | `{}` |  |
| smithdb.ingestion.pdb.minAvailable | int | `1` |  |
| smithdb.ingestion.service.annotations | object | `{}` |  |
| smithdb.ingestion.service.labels | object | `{}` |  |
| smithdb.ingestion.service.port | int | `8082` |  |
| smithdb.langsmith | object | `{"ingestion":{"enabled":false},"migration":{"enabled":false},"query":{"enabled":false}}` | LangSmith configuration for SmithDB. |
| smithdb.langsmith.ingestion.enabled | bool | `false` | Enables LangSmith run ingestion via SmithDB. When ClickHouse is enabled, ingestion writes to both backends. Requires smithdb.enabled. |
| smithdb.langsmith.migration.enabled | bool | `false` | Detailed migration and taskdb configuration lives under smithdb.migration. |
| smithdb.langsmith.query.enabled | bool | `false` | Enables SmithDB-powered queries. Requires smithdb.enabled. |
| smithdb.metastoreMigration.command[0] | string | `"./smithdb"` |  |
| smithdb.metastoreMigration.command[1] | string | `"metastore-migrate"` |  |
| smithdb.metastoreMigration.job.activeDeadlineSeconds | int | `600` |  |
| smithdb.metastoreMigration.job.affinity | object | `{}` |  |
| smithdb.metastoreMigration.job.annotations | object | `{}` |  |
| smithdb.metastoreMigration.job.backoffLimit | int | `0` |  |
| smithdb.metastoreMigration.job.extraContainerConfig | object | `{}` |  |
| smithdb.metastoreMigration.job.extraEnv | list | `[]` |  |
| smithdb.metastoreMigration.job.initContainers | list | `[]` |  |
| smithdb.metastoreMigration.job.labels | object | `{}` |  |
| smithdb.metastoreMigration.job.nodeSelector | object | `{}` |  |
| smithdb.metastoreMigration.job.podAnnotations | object | `{}` |  |
| smithdb.metastoreMigration.job.podSecurityContext | object | `{}` |  |
| smithdb.metastoreMigration.job.priorityClassName | string | `""` |  |
| smithdb.metastoreMigration.job.resources.limits.cpu | string | `"500m"` |  |
| smithdb.metastoreMigration.job.resources.limits.memory | string | `"512Mi"` |  |
| smithdb.metastoreMigration.job.resources.requests.cpu | string | `"250m"` |  |
| smithdb.metastoreMigration.job.resources.requests.memory | string | `"256Mi"` |  |
| smithdb.metastoreMigration.job.restartPolicy | string | `"Never"` |  |
| smithdb.metastoreMigration.job.securityContext | object | `{}` |  |
| smithdb.metastoreMigration.job.sidecars | list | `[]` |  |
| smithdb.metastoreMigration.job.terminationGracePeriodSeconds | int | `30` |  |
| smithdb.metastoreMigration.job.tolerations | list | `[]` |  |
| smithdb.metastoreMigration.job.topologySpreadConstraints | list | `[]` |  |
| smithdb.metastoreMigration.job.ttlSecondsAfterFinished | int | `3600` |  |
| smithdb.metastoreMigration.job.volumeMounts | list | `[]` |  |
| smithdb.metastoreMigration.job.volumes | list | `[]` |  |
| smithdb.metastoreMigration.name | string | `"metastore-migration"` |  |
| smithdb.migration.byocDestination.cloud | string | `"aws"` | Cloud of the BYOC data plane: aws or gcp. On gcp the job writes to the GCS bucket in SH_TO_BYOC_S3_BUCKET (with SH_TO_BYOC_S3_ENDPOINT set to https://storage.googleapis.com) as the pod's Google service account, and reaches the Cloud SQL metastore through a Cloud SQL Auth Proxy sidecar with IAM database authentication. |
| smithdb.migration.byocDestination.enabled | bool | `false` | Migrate into a BYOC data plane's SmithDB. Bucket settings come from the SH_TO_BYOC_S3_* commonEnv entries. On aws, the role and region also drive RDS IAM auth, so the RDS instance must be in the bucket's region. Start with a fresh taskdb when switching an existing migration to this destination. The job reads ClickHouse and writes to the data plane, so smithdb.enabled and smithdb.langsmith.ingestion.enabled can stay false on the source installation. |
| smithdb.migration.byocDestination.metastore.database | string | `""` |  |
| smithdb.migration.byocDestination.metastore.host | string | `""` | aws only: BYOC RDS metastore host, reached with AWS IAM auth. The cluster needs a network route to it. |
| smithdb.migration.byocDestination.metastore.instanceConnectionName | string | `""` | gcp only: connection name (project:region:instance) of the BYOC Cloud SQL metastore. The proxy connects over Private Service Connect, so the cluster's network needs a PSC endpoint for the instance and a DNS record for its PSC DNS name. |
| smithdb.migration.byocDestination.metastore.port | int | `5432` | aws only: BYOC RDS metastore port. |
| smithdb.migration.byocDestination.metastore.username | string | `""` | On aws, a database user granted rds_iam. On gcp, the IAM database user of the pod's Google service account: its email without the .gserviceaccount.com suffix. |
| smithdb.migration.containerPort | int | `9040` |  |
| smithdb.migration.endTime | string | `""` | Optional RFC3339 end bound for migrate-all (half-open window). Empty uses now. |
| smithdb.migration.job.activeDeadlineSeconds | string | `nil` | Optional hard deadline for the Job. Leave unset for long-running full migrations. |
| smithdb.migration.job.affinity | object | `{}` |  |
| smithdb.migration.job.annotations | object | `{}` |  |
| smithdb.migration.job.backoffLimit | int | `3` | Retry failed migrate-all pods up to this many times before marking the Job failed. |
| smithdb.migration.job.command | list | `["/usr/local/bin/smithdb-with-taskdb-migrations-entrypoint.sh"]` | register non-overlapping jobs, drain the global queue, and exit. Override for another migration mode. |
| smithdb.migration.job.extraContainerConfig | object | `{}` |  |
| smithdb.migration.job.extraEnv[0].name | string | `"SMITHDB_MIGRATION__MAX_CONCURRENT_FETCHES"` |  |
| smithdb.migration.job.extraEnv[0].value | string | `"500"` |  |
| smithdb.migration.job.extraEnv[1].name | string | `"SMITHDB_MIGRATION__WORKER_POOL__PAGINATION_LIMIT"` |  |
| smithdb.migration.job.extraEnv[1].value | string | `"25000"` |  |
| smithdb.migration.job.initContainers | list | `[]` |  |
| smithdb.migration.job.labels | object | `{}` |  |
| smithdb.migration.job.nodeSelector | object | `{}` |  |
| smithdb.migration.job.parallelism | int | `1` | migration pods. |
| smithdb.migration.job.podSecurityContext.fsGroup | int | `1001` |  |
| smithdb.migration.job.priorityClassName | string | `""` |  |
| smithdb.migration.job.resources.limits.cpu | string | `"8"` |  |
| smithdb.migration.job.resources.limits.memory | string | `"32Gi"` |  |
| smithdb.migration.job.resources.requests.cpu | string | `"8"` |  |
| smithdb.migration.job.resources.requests.memory | string | `"32Gi"` |  |
| smithdb.migration.job.restartPolicy | string | `"Never"` |  |
| smithdb.migration.job.securityContext | object | `{}` |  |
| smithdb.migration.job.sidecars | list | `[]` |  |
| smithdb.migration.job.suspend | bool | `false` | Pause migrate-all: terminates migration pods but keeps the Job and taskdb. Set false to resume. |
| smithdb.migration.job.terminationGracePeriodSeconds | int | `120` |  |
| smithdb.migration.job.tolerations | list | `[]` |  |
| smithdb.migration.job.topologySpreadConstraints | list | `[]` |  |
| smithdb.migration.job.ttlSecondsAfterFinished | int | `604800` | Keep finished migrate-all Jobs around for seven days so operators can inspect status/logs. |
| smithdb.migration.job.volumeMounts[0].mountPath | string | `"/tmp"` |  |
| smithdb.migration.job.volumeMounts[0].name | string | `"cache"` |  |
| smithdb.migration.job.volumes | list | `[]` |  |
| smithdb.migration.name | string | `"migration"` |  |
| smithdb.migration.service | object | `{"annotations":{},"labels":{}}` | Headless Service in front of the migration Job pods, so each pod has a stable DNS record on containerPort. |
| smithdb.migration.startTime | string | `""` | Optional RFC3339 start bound for migrate-all (half-open window). Empty uses end - 400 days. |
| smithdb.migration.taskdb.postgres.auth | object | `{"database":"smithdb_migration","existingSecretName":"","password":"","passwordSecretKey":"postgres_password","username":"postgres"}` | Credentials for the in-chart taskdb Postgres instance. Used only when external.enabled is false. |
| smithdb.migration.taskdb.postgres.auth.existingSecretName | string | `""` | Existing secret containing taskdb Postgres credentials. If set, the chart does not create one. |
| smithdb.migration.taskdb.postgres.auth.password | string | `""` | Password for the chart-managed taskdb Postgres instance. Required unless existingSecretName is set. |
| smithdb.migration.taskdb.postgres.containerPort | int | `5433` |  |
| smithdb.migration.taskdb.postgres.enabled | bool | `true` | both the main LangSmith Postgres and the SmithDB metastore. |
| smithdb.migration.taskdb.postgres.external | object | `{"database":"smithdb_migration","databaseSecretKey":"postgres_db","enabled":false,"existingSecretName":"","host":"","hostSecretKey":"postgres_host","iamAuthProvider":"","iamUsername":"","password":"","passwordSecretKey":"postgres_password","port":"5433","useSsl":false,"username":"postgres","usernameSecretKey":"postgres_user"}` | the SmithDB metastore. |
| smithdb.migration.taskdb.postgres.external.existingSecretName | string | `""` | Existing secret containing external taskdb Postgres connection fields. If set, the chart does not create one. |
| smithdb.migration.taskdb.postgres.external.iamAuthProvider | string | `""` | Cloud IAM authentication for the external taskdb: aws (RDS IAM) or azure (workload identity). Requires useSsl and connects as the migration Job's ServiceAccount identity; the password is not used. |
| smithdb.migration.taskdb.postgres.external.iamUsername | string | `""` | Database role to connect as when iamAuthProvider is set. Overrides username and usernameSecretKey. |
| smithdb.migration.taskdb.postgres.maxConnectionsPerMigrationPod | int | `10` | connections for every parallel pod plus one pod of headroom. |
| smithdb.migration.taskdb.postgres.name | string | `"taskdb-postgres"` |  |
| smithdb.migration.taskdb.postgres.service.annotations | object | `{}` |  |
| smithdb.migration.taskdb.postgres.service.labels | object | `{}` |  |
| smithdb.migration.taskdb.postgres.service.port | int | `5433` |  |
| smithdb.migration.taskdb.postgres.serviceAccount | object | `{"annotations":{},"create":true,"labels":{},"name":""}` | ServiceAccount for the in-chart taskdb Postgres pod. |
| smithdb.migration.taskdb.postgres.serviceAccount.name | string | `""` | Defaults to <release>-<smithdb.name>-<smithdb.migration.taskdb.postgres.name>. |
| smithdb.migration.taskdb.postgres.statefulSet.affinity | object | `{}` |  |
| smithdb.migration.taskdb.postgres.statefulSet.annotations | object | `{}` |  |
| smithdb.migration.taskdb.postgres.statefulSet.automountServiceAccountToken | bool | `true` | Controls whether the in-chart taskdb Postgres pod automatically mounts a ServiceAccount token. |
| smithdb.migration.taskdb.postgres.statefulSet.command | list | `[]` |  |
| smithdb.migration.taskdb.postgres.statefulSet.extraContainerConfig | object | `{}` |  |
| smithdb.migration.taskdb.postgres.statefulSet.extraEnv | list | `[]` |  |
| smithdb.migration.taskdb.postgres.statefulSet.initContainers | list | `[]` |  |
| smithdb.migration.taskdb.postgres.statefulSet.labels | object | `{}` |  |
| smithdb.migration.taskdb.postgres.statefulSet.livenessProbe.exec.command[0] | string | `"/bin/sh"` |  |
| smithdb.migration.taskdb.postgres.statefulSet.livenessProbe.exec.command[1] | string | `"-c"` |  |
| smithdb.migration.taskdb.postgres.statefulSet.livenessProbe.exec.command[2] | string | `"exec pg_isready -d \"$POSTGRES_DB\" -U \"$POSTGRES_USER\""` |  |
| smithdb.migration.taskdb.postgres.statefulSet.livenessProbe.failureThreshold | int | `6` |  |
| smithdb.migration.taskdb.postgres.statefulSet.livenessProbe.periodSeconds | int | `10` |  |
| smithdb.migration.taskdb.postgres.statefulSet.livenessProbe.timeoutSeconds | int | `1` |  |
| smithdb.migration.taskdb.postgres.statefulSet.nodeSelector | object | `{}` |  |
| smithdb.migration.taskdb.postgres.statefulSet.persistence.enabled | bool | `true` |  |
| smithdb.migration.taskdb.postgres.statefulSet.persistence.size | string | `"50Gi"` |  |
| smithdb.migration.taskdb.postgres.statefulSet.persistence.storageClassName | string | `""` |  |
| smithdb.migration.taskdb.postgres.statefulSet.persistentVolumeClaimRetentionPolicy | object | `{"whenDeleted":"Delete","whenScaled":"Retain"}` | Delete the migration-scoped taskdb PVC when its StatefulSet is removed. |
| smithdb.migration.taskdb.postgres.statefulSet.podSecurityContext | object | `{}` |  |
| smithdb.migration.taskdb.postgres.statefulSet.priorityClassName | string | `""` | Optional priority class for the in-chart SmithDB taskdb Postgres pod. |
| smithdb.migration.taskdb.postgres.statefulSet.readinessProbe.exec.command[0] | string | `"/bin/sh"` |  |
| smithdb.migration.taskdb.postgres.statefulSet.readinessProbe.exec.command[1] | string | `"-c"` |  |
| smithdb.migration.taskdb.postgres.statefulSet.readinessProbe.exec.command[2] | string | `"exec pg_isready -d \"$POSTGRES_DB\" -U \"$POSTGRES_USER\""` |  |
| smithdb.migration.taskdb.postgres.statefulSet.readinessProbe.failureThreshold | int | `6` |  |
| smithdb.migration.taskdb.postgres.statefulSet.readinessProbe.periodSeconds | int | `10` |  |
| smithdb.migration.taskdb.postgres.statefulSet.readinessProbe.timeoutSeconds | int | `1` |  |
| smithdb.migration.taskdb.postgres.statefulSet.resources.limits.cpu | string | `"4"` |  |
| smithdb.migration.taskdb.postgres.statefulSet.resources.limits.memory | string | `"8Gi"` |  |
| smithdb.migration.taskdb.postgres.statefulSet.resources.requests.cpu | string | `"2"` |  |
| smithdb.migration.taskdb.postgres.statefulSet.resources.requests.memory | string | `"4Gi"` |  |
| smithdb.migration.taskdb.postgres.statefulSet.securityContext | object | `{}` |  |
| smithdb.migration.taskdb.postgres.statefulSet.sidecars | list | `[]` |  |
| smithdb.migration.taskdb.postgres.statefulSet.startupProbe.exec.command[0] | string | `"/bin/sh"` |  |
| smithdb.migration.taskdb.postgres.statefulSet.startupProbe.exec.command[1] | string | `"-c"` |  |
| smithdb.migration.taskdb.postgres.statefulSet.startupProbe.exec.command[2] | string | `"exec pg_isready -d \"$POSTGRES_DB\" -U \"$POSTGRES_USER\""` |  |
| smithdb.migration.taskdb.postgres.statefulSet.startupProbe.failureThreshold | int | `6` |  |
| smithdb.migration.taskdb.postgres.statefulSet.startupProbe.periodSeconds | int | `10` |  |
| smithdb.migration.taskdb.postgres.statefulSet.startupProbe.timeoutSeconds | int | `1` |  |
| smithdb.migration.taskdb.postgres.statefulSet.terminationGracePeriodSeconds | int | `30` |  |
| smithdb.migration.taskdb.postgres.statefulSet.tolerations | list | `[]` |  |
| smithdb.migration.taskdb.postgres.statefulSet.topologySpreadConstraints | list | `[]` |  |
| smithdb.migration.taskdb.postgres.statefulSet.updateStrategy | object | `{}` | Optional StatefulSet update strategy for the in-chart SmithDB taskdb Postgres instance. |
| smithdb.migration.taskdb.postgres.statefulSet.volumeMounts | list | `[]` |  |
| smithdb.migration.taskdb.postgres.statefulSet.volumes | list | `[]` |  |
| smithdb.mutations.autoscaling.hpa.enabled | bool | `true` |  |
| smithdb.mutations.autoscaling.hpa.maxReplicas | int | `5` |  |
| smithdb.mutations.autoscaling.hpa.minReplicas | int | `1` |  |
| smithdb.mutations.autoscaling.hpa.scaleDownStabilizationWindowSeconds | int | `900` |  |
| smithdb.mutations.autoscaling.hpa.scalePodCount | int | `1` |  |
| smithdb.mutations.autoscaling.hpa.scaleUpStabilizationWindowSeconds | int | `300` |  |
| smithdb.mutations.autoscaling.hpa.targetCPUUtilizationPercentage | int | `50` |  |
| smithdb.mutations.autoscaling.keda.enabled | bool | `false` | Requires KEDA to be installed. Set `autoscaling.hpa.enabled: false` when enabling. |
| smithdb.mutations.autoscaling.keda.maxReplicaCount | int | `5` |  |
| smithdb.mutations.autoscaling.keda.minReplicaCount | int | `1` |  |
| smithdb.mutations.autoscaling.keda.triggers | list | `[]` | Complete list of [KEDA triggers](https://keda.sh/docs/2.18/scalers/), such as cron. Required when KEDA is enabled. |
| smithdb.mutations.containerGrpcPort | int | `8080` |  |
| smithdb.mutations.containerPort | int | `8060` |  |
| smithdb.mutations.deployment.affinity | object | `{}` |  |
| smithdb.mutations.deployment.annotations | object | `{}` |  |
| smithdb.mutations.deployment.command[0] | string | `"./smithdb"` |  |
| smithdb.mutations.deployment.command[1] | string | `"query"` |  |
| smithdb.mutations.deployment.extraContainerConfig | object | `{}` |  |
| smithdb.mutations.deployment.extraEnv | list | `[]` |  |
| smithdb.mutations.deployment.initContainers | list | `[]` |  |
| smithdb.mutations.deployment.labels | object | `{}` |  |
| smithdb.mutations.deployment.nodeSelector | object | `{}` |  |
| smithdb.mutations.deployment.podSecurityContext.fsGroup | int | `1001` |  |
| smithdb.mutations.deployment.priorityClassName | string | `""` |  |
| smithdb.mutations.deployment.probes.livenessProbe.failureThreshold | int | `6` |  |
| smithdb.mutations.deployment.probes.livenessProbe.httpGet.path | string | `"/health"` |  |
| smithdb.mutations.deployment.probes.livenessProbe.httpGet.port | string | `"http"` |  |
| smithdb.mutations.deployment.probes.livenessProbe.periodSeconds | int | `10` |  |
| smithdb.mutations.deployment.probes.livenessProbe.timeoutSeconds | int | `1` |  |
| smithdb.mutations.deployment.probes.readinessProbe.failureThreshold | int | `6` |  |
| smithdb.mutations.deployment.probes.readinessProbe.httpGet.path | string | `"/health"` |  |
| smithdb.mutations.deployment.probes.readinessProbe.httpGet.port | string | `"http"` |  |
| smithdb.mutations.deployment.probes.readinessProbe.periodSeconds | int | `10` |  |
| smithdb.mutations.deployment.probes.readinessProbe.timeoutSeconds | int | `1` |  |
| smithdb.mutations.deployment.probes.startupProbe.failureThreshold | int | `6` |  |
| smithdb.mutations.deployment.probes.startupProbe.httpGet.path | string | `"/health"` |  |
| smithdb.mutations.deployment.probes.startupProbe.httpGet.port | string | `"http"` |  |
| smithdb.mutations.deployment.probes.startupProbe.periodSeconds | int | `10` |  |
| smithdb.mutations.deployment.probes.startupProbe.timeoutSeconds | int | `1` |  |
| smithdb.mutations.deployment.replicas | int | `1` |  |
| smithdb.mutations.deployment.securityContext | object | `{}` |  |
| smithdb.mutations.deployment.sidecars | list | `[]` |  |
| smithdb.mutations.deployment.strategy.rollingUpdate.maxSurge | int | `1` |  |
| smithdb.mutations.deployment.strategy.rollingUpdate.maxUnavailable | int | `0` |  |
| smithdb.mutations.deployment.strategy.type | string | `"RollingUpdate"` |  |
| smithdb.mutations.deployment.terminationGracePeriodSeconds | int | `30` |  |
| smithdb.mutations.deployment.tolerations | list | `[]` |  |
| smithdb.mutations.deployment.topologySpreadConstraints | list | `[]` |  |
| smithdb.mutations.deployment.volumeMounts[0].mountPath | string | `"/data"` |  |
| smithdb.mutations.deployment.volumeMounts[0].name | string | `"cache"` |  |
| smithdb.mutations.enabled | bool | `false` |  |
| smithdb.mutations.name | string | `"mutations"` |  |
| smithdb.mutations.pdb.annotations | object | `{}` |  |
| smithdb.mutations.pdb.enabled | bool | `false` |  |
| smithdb.mutations.pdb.labels | object | `{}` |  |
| smithdb.mutations.pdb.minAvailable | int | `1` |  |
| smithdb.mutations.service.annotations | object | `{}` |  |
| smithdb.mutations.service.labels | object | `{}` |  |
| smithdb.mutations.service.port | int | `8080` |  |
| smithdb.name | string | `"smithdb"` | Name segment used for SmithDB resources. |
| smithdb.query.autoscaling.hpa.enabled | bool | `true` |  |
| smithdb.query.autoscaling.hpa.maxReplicas | int | `10` |  |
| smithdb.query.autoscaling.hpa.minReplicas | int | `1` |  |
| smithdb.query.autoscaling.hpa.scaleDownStabilizationWindowSeconds | int | `900` |  |
| smithdb.query.autoscaling.hpa.scalePodCount | int | `1` |  |
| smithdb.query.autoscaling.hpa.scaleUpStabilizationWindowSeconds | int | `300` |  |
| smithdb.query.autoscaling.hpa.targetCPUUtilizationPercentage | int | `40` |  |
| smithdb.query.autoscaling.keda.enabled | bool | `false` | Requires KEDA to be installed. Set `autoscaling.hpa.enabled: false` when enabling. |
| smithdb.query.autoscaling.keda.maxReplicaCount | int | `10` |  |
| smithdb.query.autoscaling.keda.minReplicaCount | int | `1` |  |
| smithdb.query.autoscaling.keda.triggers | list | `[]` | Complete list of [KEDA triggers](https://keda.sh/docs/2.18/scalers/), such as cron. Required when KEDA is enabled. |
| smithdb.query.containerGrpcPort | int | `8080` |  |
| smithdb.query.containerPort | int | `8060` |  |
| smithdb.query.deployment.affinity | object | `{}` |  |
| smithdb.query.deployment.annotations | object | `{}` |  |
| smithdb.query.deployment.command[0] | string | `"./smithdb"` |  |
| smithdb.query.deployment.command[1] | string | `"query"` |  |
| smithdb.query.deployment.extraContainerConfig | object | `{}` |  |
| smithdb.query.deployment.extraEnv | list | `[]` |  |
| smithdb.query.deployment.initContainers | list | `[]` |  |
| smithdb.query.deployment.labels | object | `{}` |  |
| smithdb.query.deployment.nodeSelector | object | `{}` |  |
| smithdb.query.deployment.podSecurityContext.fsGroup | int | `1001` |  |
| smithdb.query.deployment.priorityClassName | string | `""` |  |
| smithdb.query.deployment.probes.livenessProbe.failureThreshold | int | `6` |  |
| smithdb.query.deployment.probes.livenessProbe.httpGet.path | string | `"/health"` |  |
| smithdb.query.deployment.probes.livenessProbe.httpGet.port | string | `"http"` |  |
| smithdb.query.deployment.probes.livenessProbe.periodSeconds | int | `10` |  |
| smithdb.query.deployment.probes.livenessProbe.timeoutSeconds | int | `1` |  |
| smithdb.query.deployment.probes.readinessProbe.failureThreshold | int | `6` |  |
| smithdb.query.deployment.probes.readinessProbe.httpGet.path | string | `"/health"` |  |
| smithdb.query.deployment.probes.readinessProbe.httpGet.port | string | `"http"` |  |
| smithdb.query.deployment.probes.readinessProbe.periodSeconds | int | `10` |  |
| smithdb.query.deployment.probes.readinessProbe.timeoutSeconds | int | `1` |  |
| smithdb.query.deployment.probes.startupProbe.failureThreshold | int | `6` |  |
| smithdb.query.deployment.probes.startupProbe.httpGet.path | string | `"/health"` |  |
| smithdb.query.deployment.probes.startupProbe.httpGet.port | string | `"http"` |  |
| smithdb.query.deployment.probes.startupProbe.periodSeconds | int | `10` |  |
| smithdb.query.deployment.probes.startupProbe.timeoutSeconds | int | `1` |  |
| smithdb.query.deployment.replicas | int | `1` |  |
| smithdb.query.deployment.securityContext | object | `{}` |  |
| smithdb.query.deployment.sidecars | list | `[]` |  |
| smithdb.query.deployment.strategy.rollingUpdate.maxSurge | int | `1` |  |
| smithdb.query.deployment.strategy.rollingUpdate.maxUnavailable | int | `0` |  |
| smithdb.query.deployment.strategy.type | string | `"RollingUpdate"` |  |
| smithdb.query.deployment.terminationGracePeriodSeconds | int | `30` |  |
| smithdb.query.deployment.tolerations | list | `[]` |  |
| smithdb.query.deployment.topologySpreadConstraints | list | `[]` |  |
| smithdb.query.deployment.volumeMounts[0].mountPath | string | `"/data"` |  |
| smithdb.query.deployment.volumeMounts[0].name | string | `"cache"` |  |
| smithdb.query.name | string | `"query"` |  |
| smithdb.query.pdb.annotations | object | `{}` |  |
| smithdb.query.pdb.enabled | bool | `false` |  |
| smithdb.query.pdb.labels | object | `{}` |  |
| smithdb.query.pdb.minAvailable | int | `1` |  |
| smithdb.query.service.annotations | object | `{}` |  |
| smithdb.query.service.labels | object | `{}` |  |
| smithdb.query.service.port | int | `8080` |  |
| smithdb.recoveryStrategy.enabled | bool | `false` | Enable recovery for SmithDB data. Enable only on an installation already running v17 or later. Requires metastore backups. |
| smithdb.recoveryStrategy.retentionWindow | string | `"12h"` | Minimum time superseded SmithDB data remains available for recovery. |
| smithdb.resourceTier | string | `"small"` | Per-replica CPU, memory, and cache volume size for SmithDB runtime components: small, medium, or large. See the README. |
| smithdb.runRules.autoscaling.hpa.enabled | bool | `true` |  |
| smithdb.runRules.autoscaling.hpa.maxReplicas | int | `5` |  |
| smithdb.runRules.autoscaling.hpa.minReplicas | int | `1` |  |
| smithdb.runRules.autoscaling.hpa.scaleDownStabilizationWindowSeconds | int | `900` |  |
| smithdb.runRules.autoscaling.hpa.scalePodCount | int | `1` |  |
| smithdb.runRules.autoscaling.hpa.scaleUpStabilizationWindowSeconds | int | `90` |  |
| smithdb.runRules.autoscaling.hpa.targetCPUUtilizationPercentage | int | `50` |  |
| smithdb.runRules.autoscaling.keda.enabled | bool | `false` | Requires KEDA to be installed. Set `autoscaling.hpa.enabled: false` when enabling. |
| smithdb.runRules.autoscaling.keda.maxReplicaCount | int | `5` |  |
| smithdb.runRules.autoscaling.keda.minReplicaCount | int | `1` |  |
| smithdb.runRules.autoscaling.keda.triggers | list | `[]` | Complete list of [KEDA triggers](https://keda.sh/docs/2.18/scalers/), such as cron. Required when KEDA is enabled. |
| smithdb.runRules.containerGrpcPort | int | `8080` |  |
| smithdb.runRules.containerPort | int | `8060` |  |
| smithdb.runRules.deployment.affinity | object | `{}` |  |
| smithdb.runRules.deployment.annotations | object | `{}` |  |
| smithdb.runRules.deployment.command[0] | string | `"./smithdb"` |  |
| smithdb.runRules.deployment.command[1] | string | `"query"` |  |
| smithdb.runRules.deployment.extraContainerConfig | object | `{}` |  |
| smithdb.runRules.deployment.extraEnv | list | `[]` |  |
| smithdb.runRules.deployment.initContainers | list | `[]` |  |
| smithdb.runRules.deployment.labels | object | `{}` |  |
| smithdb.runRules.deployment.nodeSelector | object | `{}` |  |
| smithdb.runRules.deployment.podSecurityContext.fsGroup | int | `1001` |  |
| smithdb.runRules.deployment.priorityClassName | string | `""` |  |
| smithdb.runRules.deployment.probes.livenessProbe.failureThreshold | int | `6` |  |
| smithdb.runRules.deployment.probes.livenessProbe.httpGet.path | string | `"/health"` |  |
| smithdb.runRules.deployment.probes.livenessProbe.httpGet.port | string | `"http"` |  |
| smithdb.runRules.deployment.probes.livenessProbe.periodSeconds | int | `10` |  |
| smithdb.runRules.deployment.probes.livenessProbe.timeoutSeconds | int | `1` |  |
| smithdb.runRules.deployment.probes.readinessProbe.failureThreshold | int | `6` |  |
| smithdb.runRules.deployment.probes.readinessProbe.httpGet.path | string | `"/health"` |  |
| smithdb.runRules.deployment.probes.readinessProbe.httpGet.port | string | `"http"` |  |
| smithdb.runRules.deployment.probes.readinessProbe.periodSeconds | int | `10` |  |
| smithdb.runRules.deployment.probes.readinessProbe.timeoutSeconds | int | `1` |  |
| smithdb.runRules.deployment.probes.startupProbe.failureThreshold | int | `6` |  |
| smithdb.runRules.deployment.probes.startupProbe.httpGet.path | string | `"/health"` |  |
| smithdb.runRules.deployment.probes.startupProbe.httpGet.port | string | `"http"` |  |
| smithdb.runRules.deployment.probes.startupProbe.periodSeconds | int | `10` |  |
| smithdb.runRules.deployment.probes.startupProbe.timeoutSeconds | int | `1` |  |
| smithdb.runRules.deployment.replicas | int | `1` |  |
| smithdb.runRules.deployment.securityContext | object | `{}` |  |
| smithdb.runRules.deployment.sidecars | list | `[]` |  |
| smithdb.runRules.deployment.strategy.rollingUpdate.maxSurge | int | `1` |  |
| smithdb.runRules.deployment.strategy.rollingUpdate.maxUnavailable | int | `0` |  |
| smithdb.runRules.deployment.strategy.type | string | `"RollingUpdate"` |  |
| smithdb.runRules.deployment.terminationGracePeriodSeconds | int | `30` |  |
| smithdb.runRules.deployment.tolerations | list | `[]` |  |
| smithdb.runRules.deployment.topologySpreadConstraints | list | `[]` |  |
| smithdb.runRules.deployment.volumeMounts[0].mountPath | string | `"/data"` |  |
| smithdb.runRules.deployment.volumeMounts[0].name | string | `"cache"` |  |
| smithdb.runRules.enabled | bool | `false` |  |
| smithdb.runRules.name | string | `"run-rules"` |  |
| smithdb.runRules.pdb.annotations | object | `{}` |  |
| smithdb.runRules.pdb.enabled | bool | `false` |  |
| smithdb.runRules.pdb.labels | object | `{}` |  |
| smithdb.runRules.pdb.minAvailable | int | `1` |  |
| smithdb.runRules.service.annotations | object | `{}` |  |
| smithdb.runRules.service.labels | object | `{}` |  |
| smithdb.runRules.service.port | int | `8080` |  |
| smithdb.serviceAccount | object | `{"annotations":{},"automountServiceAccountToken":true,"create":true,"labels":{},"name":""}` | Shared ServiceAccount for SmithDB workloads. |
| smithdb.serviceAccount.name | string | `""` | Defaults to <release>-<smithdb.name>. |
| smithdb.statsQuery.autoscaling.hpa.enabled | bool | `true` |  |
| smithdb.statsQuery.autoscaling.hpa.maxReplicas | int | `5` |  |
| smithdb.statsQuery.autoscaling.hpa.minReplicas | int | `1` |  |
| smithdb.statsQuery.autoscaling.hpa.scaleDownStabilizationWindowSeconds | int | `900` |  |
| smithdb.statsQuery.autoscaling.hpa.scalePodCount | int | `1` |  |
| smithdb.statsQuery.autoscaling.hpa.scaleUpStabilizationWindowSeconds | int | `300` |  |
| smithdb.statsQuery.autoscaling.hpa.targetCPUUtilizationPercentage | int | `40` |  |
| smithdb.statsQuery.autoscaling.keda.enabled | bool | `false` | Requires KEDA to be installed. Set `autoscaling.hpa.enabled: false` when enabling. |
| smithdb.statsQuery.autoscaling.keda.maxReplicaCount | int | `5` |  |
| smithdb.statsQuery.autoscaling.keda.minReplicaCount | int | `1` |  |
| smithdb.statsQuery.autoscaling.keda.triggers | list | `[]` | Complete list of [KEDA triggers](https://keda.sh/docs/2.18/scalers/), such as cron. Required when KEDA is enabled. |
| smithdb.statsQuery.containerGrpcPort | int | `8080` |  |
| smithdb.statsQuery.containerPort | int | `8060` |  |
| smithdb.statsQuery.deployment.affinity | object | `{}` |  |
| smithdb.statsQuery.deployment.annotations | object | `{}` |  |
| smithdb.statsQuery.deployment.command[0] | string | `"./smithdb"` |  |
| smithdb.statsQuery.deployment.command[1] | string | `"query"` |  |
| smithdb.statsQuery.deployment.extraContainerConfig | object | `{}` |  |
| smithdb.statsQuery.deployment.extraEnv | list | `[]` |  |
| smithdb.statsQuery.deployment.initContainers | list | `[]` |  |
| smithdb.statsQuery.deployment.labels | object | `{}` |  |
| smithdb.statsQuery.deployment.nodeSelector | object | `{}` |  |
| smithdb.statsQuery.deployment.podSecurityContext.fsGroup | int | `1001` |  |
| smithdb.statsQuery.deployment.priorityClassName | string | `""` |  |
| smithdb.statsQuery.deployment.probes.livenessProbe.failureThreshold | int | `6` |  |
| smithdb.statsQuery.deployment.probes.livenessProbe.httpGet.path | string | `"/health"` |  |
| smithdb.statsQuery.deployment.probes.livenessProbe.httpGet.port | string | `"http"` |  |
| smithdb.statsQuery.deployment.probes.livenessProbe.periodSeconds | int | `10` |  |
| smithdb.statsQuery.deployment.probes.livenessProbe.timeoutSeconds | int | `1` |  |
| smithdb.statsQuery.deployment.probes.readinessProbe.failureThreshold | int | `6` |  |
| smithdb.statsQuery.deployment.probes.readinessProbe.httpGet.path | string | `"/health"` |  |
| smithdb.statsQuery.deployment.probes.readinessProbe.httpGet.port | string | `"http"` |  |
| smithdb.statsQuery.deployment.probes.readinessProbe.periodSeconds | int | `10` |  |
| smithdb.statsQuery.deployment.probes.readinessProbe.timeoutSeconds | int | `1` |  |
| smithdb.statsQuery.deployment.probes.startupProbe.failureThreshold | int | `6` |  |
| smithdb.statsQuery.deployment.probes.startupProbe.httpGet.path | string | `"/health"` |  |
| smithdb.statsQuery.deployment.probes.startupProbe.httpGet.port | string | `"http"` |  |
| smithdb.statsQuery.deployment.probes.startupProbe.periodSeconds | int | `10` |  |
| smithdb.statsQuery.deployment.probes.startupProbe.timeoutSeconds | int | `1` |  |
| smithdb.statsQuery.deployment.replicas | int | `1` |  |
| smithdb.statsQuery.deployment.securityContext | object | `{}` |  |
| smithdb.statsQuery.deployment.sidecars | list | `[]` |  |
| smithdb.statsQuery.deployment.strategy.rollingUpdate.maxSurge | int | `1` |  |
| smithdb.statsQuery.deployment.strategy.rollingUpdate.maxUnavailable | int | `0` |  |
| smithdb.statsQuery.deployment.strategy.type | string | `"RollingUpdate"` |  |
| smithdb.statsQuery.deployment.terminationGracePeriodSeconds | int | `30` |  |
| smithdb.statsQuery.deployment.tolerations | list | `[]` |  |
| smithdb.statsQuery.deployment.topologySpreadConstraints | list | `[]` |  |
| smithdb.statsQuery.deployment.volumeMounts[0].mountPath | string | `"/data"` |  |
| smithdb.statsQuery.deployment.volumeMounts[0].name | string | `"cache"` |  |
| smithdb.statsQuery.enabled | bool | `false` |  |
| smithdb.statsQuery.name | string | `"stats-query"` |  |
| smithdb.statsQuery.pdb.annotations | object | `{}` |  |
| smithdb.statsQuery.pdb.enabled | bool | `false` |  |
| smithdb.statsQuery.pdb.labels | object | `{}` |  |
| smithdb.statsQuery.pdb.minAvailable | int | `1` |  |
| smithdb.statsQuery.service.annotations | object | `{}` |  |
| smithdb.statsQuery.service.labels | object | `{}` |  |
| smithdb.statsQuery.service.port | int | `8080` |  |
| smithdb.topology | string | `"cluster"` | SmithDB workload layout: cluster runs query, ingestion, compaction, and the cluster manager as separate workloads; unified runs them all in one `smithdb all` pod with one replica. smithdb.resourceTier sizes either layout. |
| smithdb.unified.compactionContainerPort | int | `8070` |  |
| smithdb.unified.containerGrpcPort | int | `8080` | Query gRPC port. |
| smithdb.unified.containerPort | int | `8060` | HTTP port for health checks and metrics, served by the query service. |
| smithdb.unified.deployment.affinity | object | `{}` |  |
| smithdb.unified.deployment.annotations | object | `{}` |  |
| smithdb.unified.deployment.command[0] | string | `"./smithdb"` |  |
| smithdb.unified.deployment.command[1] | string | `"all"` |  |
| smithdb.unified.deployment.extraContainerConfig | object | `{}` |  |
| smithdb.unified.deployment.extraEnv | list | `[]` |  |
| smithdb.unified.deployment.initContainers | list | `[]` |  |
| smithdb.unified.deployment.labels | object | `{}` |  |
| smithdb.unified.deployment.nodeSelector | object | `{}` |  |
| smithdb.unified.deployment.podSecurityContext.fsGroup | int | `1001` |  |
| smithdb.unified.deployment.priorityClassName | string | `""` |  |
| smithdb.unified.deployment.probes.livenessProbe.failureThreshold | int | `6` |  |
| smithdb.unified.deployment.probes.livenessProbe.httpGet.path | string | `"/health"` |  |
| smithdb.unified.deployment.probes.livenessProbe.httpGet.port | string | `"http"` |  |
| smithdb.unified.deployment.probes.livenessProbe.periodSeconds | int | `10` |  |
| smithdb.unified.deployment.probes.livenessProbe.timeoutSeconds | int | `1` |  |
| smithdb.unified.deployment.probes.readinessProbe.failureThreshold | int | `6` |  |
| smithdb.unified.deployment.probes.readinessProbe.httpGet.path | string | `"/health"` |  |
| smithdb.unified.deployment.probes.readinessProbe.httpGet.port | string | `"http"` |  |
| smithdb.unified.deployment.probes.readinessProbe.periodSeconds | int | `10` |  |
| smithdb.unified.deployment.probes.readinessProbe.timeoutSeconds | int | `1` |  |
| smithdb.unified.deployment.probes.startupProbe.failureThreshold | int | `6` |  |
| smithdb.unified.deployment.probes.startupProbe.httpGet.path | string | `"/health"` |  |
| smithdb.unified.deployment.probes.startupProbe.httpGet.port | string | `"http"` |  |
| smithdb.unified.deployment.probes.startupProbe.periodSeconds | int | `10` |  |
| smithdb.unified.deployment.probes.startupProbe.timeoutSeconds | int | `1` |  |
| smithdb.unified.deployment.securityContext | object | `{}` |  |
| smithdb.unified.deployment.sidecars | list | `[]` |  |
| smithdb.unified.deployment.strategy.rollingUpdate.maxSurge | int | `1` |  |
| smithdb.unified.deployment.strategy.rollingUpdate.maxUnavailable | int | `0` |  |
| smithdb.unified.deployment.strategy.type | string | `"RollingUpdate"` |  |
| smithdb.unified.deployment.terminationGracePeriodSeconds | int | `300` |  |
| smithdb.unified.deployment.tolerations | list | `[]` |  |
| smithdb.unified.deployment.topologySpreadConstraints | list | `[]` |  |
| smithdb.unified.deployment.volumeMounts | list | `[{"mountPath":"/data","name":"cache"},{"mountPath":"/tmp","name":"cache","subPath":"tmp"}]` | The cache volume holds the query cache, ingestion staging, and, through the /tmp mount, compaction scratch. |
| smithdb.unified.deployment.volumes | list | `[]` |  |
| smithdb.unified.ingestionContainerGrpcPort | int | `8082` | Ingestion gRPC port. |
| smithdb.unified.ingestionContainerPort | int | `8050` |  |
| smithdb.unified.pdb.annotations | object | `{}` |  |
| smithdb.unified.pdb.enabled | bool | `true` |  |
| smithdb.unified.pdb.labels | object | `{}` |  |
| smithdb.unified.pdb.minAvailable | int | `1` |  |
| smithdb.unified.service.annotations | object | `{}` |  |
| smithdb.unified.service.ingestionPort | int | `8082` |  |
| smithdb.unified.service.labels | object | `{}` |  |
| smithdb.unified.service.port | int | `8080` |  |

## Configs

| Key | Type | Default | Description |
|-----|------|---------|-------------|
| config.agentBuilder.agent.extraEnv | object | `{}` |  |
| config.agentBuilder.agent.resources.cpu | int | `2` |  |
| config.agentBuilder.agent.resources.cpuLimit | int | `4` |  |
| config.agentBuilder.agent.resources.maxScale | int | `5` |  |
| config.agentBuilder.agent.resources.memoryLimitMb | int | `8192` |  |
| config.agentBuilder.agent.resources.memoryMb | int | `4096` |  |
| config.agentBuilder.agent.resources.minScale | int | `1` |  |
| config.agentBuilder.enabled | bool | `false` |  |
| config.agentBuilder.encryptionKey | string | `""` |  |
| config.agentBuilder.oauth.githubOAuthProvider | string | `""` |  |
| config.agentBuilder.oauth.googleOAuthProvider | string | `""` |  |
| config.agentBuilder.oauth.linearOAuthProvider | string | `""` |  |
| config.agentBuilder.oauth.linkedinOAuthProvider | string | `""` |  |
| config.agentBuilder.oauth.microsoftOAuthProvider | string | `""` |  |
| config.agentBuilder.oauth.salesforceOAuthProvider | string | `""` |  |
| config.agentBuilder.oauth.slackBotId | string | `""` |  |
| config.agentBuilder.oauth.slackOAuthProvider | string | `""` |  |
| config.agentBuilder.oauth.slackSigningSecret | string | `""` |  |
| config.agentBuilder.oauthProviderOrgId | string | `""` |  |
| config.agentMigration.enabled | bool | `true` | Migrate existing tracing projects and experiments to Agent Platform agents after upgrade. Runs on the existing ingest queue workers; installs with `authType` `none` skip it. Once it has run, do not downgrade to an app version from before the migration. |
| config.apiKeySalt | string | `""` | Salt used to generate the API key. Should be a random string. |
| config.authType | string | `""` | Must be 'mixed' for both basic auth and OAuth. OAuth also requires oauth.oauthClientSecret. |
| config.basePath | string | `""` | Base path for the LangSmith installation. Used to serve the app under a subpath like example.com/langsmith. WARNING: Changing basePath after LangSmith Deployments have been created will break existing deployments. Existing deployments will need to be recreated for the new basePath to take effect. |
| config.basicAuth.enabled | bool | `false` |  |
| config.basicAuth.initialOrgAdminPassword | string | `""` |  |
| config.basicAuth.jwtSecret | string | `""` |  |
| config.blobStorage.accessKey | string | `""` |  |
| config.blobStorage.accessKeySecret | string | `""` |  |
| config.blobStorage.apiURL | string | `"https://s3.us-west-2.amazonaws.com"` |  |
| config.blobStorage.azureStorageAccountKey | string | `""` |  |
| config.blobStorage.azureStorageAccountName | string | `""` | Optional. Set this along with azureStorageAccountKey to use a storage account and access key. Higher precedence than azureStorageConnectionString. |
| config.blobStorage.azureStorageConnectionString | string | `""` | Optional. Use this to specify the full connection string including any authentication params. |
| config.blobStorage.azureStorageContainerName | string | `""` | Required if using Azure blob storage |
| config.blobStorage.azureStorageServiceUrlOverride | string | `""` | Optional. Use this to customize the service URL, which by default is 'https://<storage_account_name>.blob.core.windows.net/' |
| config.blobStorage.bucketName | string | `""` |  |
| config.blobStorage.chSearchEnabled | bool | `true` |  |
| config.blobStorage.engine | string | `"S3"` |  |
| config.blobStorage.external.enabled | bool | `false` | Use your own S3, GCS, or Azure blob storage, configured below. When false and neither bucketName nor azureStorageContainerName is set, the chart deploys RustFS (see `rustfs`) and uses it instead. For production, we strongly recommend external blob storage. |
| config.blobStorage.kmsEncryptionEnabled | bool | `false` |  |
| config.blobStorage.kmsKeyArn | string | `""` |  |
| config.blobStorage.minBlobStorageSizeKb | string | `"20"` |  |
| config.blobStorage.s3UsePathStyle | bool | `false` |  |
| config.customAnnouncement | object | `{"linkLabel":"","linkUrl":"","message":"","title":""}` | Announcement banner shown at the top of every page. Set message to show it; title, linkUrl (http or https), and linkLabel (default "Learn more") are optional. Users can dismiss it, and it shows again when any of the text changes. |
| config.customCa.secretKey | string | `""` |  |
| config.customCa.secretName | string | `""` | Optional. Used to set a file containing trusted CA certificates. Make sure to also include a public CA to access beacon and playground. |
| config.customErrorSupportMessage | string | `""` | Custom error support message displayed on error pages (plain text). If empty, defaults to the built-in support messages linking to our Support Portal (https://support.langchain.com). |
| config.customLogo | object | `{"coBrandingEnabled":true,"darkModeLogoUrl":"","enabled":false,"lightModeLogoUrl":"","logoUrl":""}` | Custom logo configuration. If enabled, set either logoUrl, or lightModeLogoUrl and darkModeLogoUrl to use a different logo per color scheme. Setting only one of the three uses it in both schemes. Each value is a URL to an image like png, jpg, or svg. Co-branding shows the LangSmith and customer logos side by side. |
| config.defaultWorkspaceName | string | `"Workspace 1"` | Default workspace name to be provisioned when org is created. |
| config.deployment | object | `{"basePath":"","enabled":false,"extraManifestsEnabled":false,"ingressHealthCheckEnabled":true,"namespaces":{},"podIdentityEnabled":false,"scalingOverridesEnabled":false,"tlsEnabled":true,"uncappedResourcesEnabled":false}` | Configuration for LangSmith Deployments features |
| config.deployment.basePath | string | `""` | Base path for LangSmith Deployments routes managed by the operator. |
| config.deployment.enabled | bool | `false` | Optional. Used to enable the LangSmith Deployments feature. Requires additional setup. Refer to the documentation for more information. |
| config.deployment.extraManifestsEnabled | bool | `false` | Let standalone self-hosted deployments declare extra ServiceAccount and SecretProviderClass manifests. Requires coordinated supporting images and the LGP CRD; see the Extra manifests section. |
| config.deployment.namespaces | object | `{}` | Optional. Kubernetes namespaces each workspace may place its LangSmith Deployments in, keyed by workspace ID, for example `{"<workspace-id>": ["agents-production"]}`. For each namespace the chart binds the host-backend and listener service accounts to a role with the access deployments need and adds it to the operator's watched namespaces. Requires `gateway.enabled` or `istioGateway.enabled`, and a Gateway API gateway must allow routes from these namespaces. The namespaces must already exist, and when `images.imagePullSecrets` is set they must each contain Secrets with the same names, because pods resolve pull secrets in their own namespace; the chart creates neither. A namespace may belong to one workspace, and system namespaces are rejected. Delete a namespace's deployments before removing it from this map. |
| config.deployment.podIdentityEnabled | bool | `false` | Give each standalone LangSmith Deployment its own service account and pod token, which platform-backend trades for signed agent access tokens. Deployments must run in the release namespace. Needs config.deployment.extraManifestsEnabled, config.hostname and an RSA key after key 0 in config.signingJwks. |
| config.deployment.scalingOverridesEnabled | bool | `false` | Let users override LangSmith Deployment autoscaling CPU targets and scale-up/scale-down behavior. Opt-in for self-hosted. |
| config.deployment.uncappedResourcesEnabled | bool | `false` | Lift the SaaS CPU/memory caps on LangSmith Deployment resource specs. Opt-in for self-hosted. |
| config.disableSecretCreation | bool | `false` |  |
| config.existingSecretName | string | `""` |  |
| config.frontendHostname | string | `""` | Frontend origin for user-facing redirects (LANGSMITH_URL); defaults to hostname. Set only when the UI is served from a different origin than this deployment's API. |
| config.googleIapEnabled | bool | `false` | Enables Google IAP (Identity-Aware Proxy) session handling in the frontend. When true, the frontend adds required IAP headers, uses credentialed fetches, and handles 401 re-auth via GCP's session refresh mechanism. |
| config.hostname | string | `""` | hostname of the LangSmith installation. Used for redirects and LangSmith deployments. Required for OAuth and LangSmith Deployments. E.g langsmith.com |
| config.infoEndpointAuthRequired | bool | `false` | Require authentication on the GET /info endpoint. When enabled, unauthenticated requests to /info will receive a 401 and must supply a valid API key. The LangSmith SDK handles this automatically by retrying with credentials. Useful for deployments that must not expose instance configuration (version, feature flags, batch ingest config) to unauthenticated callers. |
| config.initialOrgAdminEmail | string | `""` |  |
| config.initialOrgName | string | `"Default"` | Initial org name to be provisioned. |
| config.installationName | string | `""` | Name of this installation, such as `prod` or `staging`. Lowercase letters, digits and hyphens, at most 63 characters. A future chart version will require it. |
| config.langsmithLicenseKey | string | `""` |  |
| config.llmAuthProxyIssuer | string | `""` | Optional issuer (iss claim) for tokens minted by the LLM auth proxy. Maps to LLM_AUTH_PROXY_ISSUER. Must match the jwtIssuer configured in the auth proxy chart. Left empty by default (not emitted); set it when using the LLM auth proxy. |
| config.logLevel | string | `"info"` |  |
| config.oauth.enabled | bool | `false` |  |
| config.oauth.oauthClientId | string | `""` |  |
| config.oauth.oauthClientSecret | string | `""` | Client secret requires authType to be 'mixed' and hostname to be present |
| config.oauth.oauthIssuerUrl | string | `""` |  |
| config.oauth.oauthScopes | string | `"email,profile,openid"` |  |
| config.oauth.oauthSessionMaxSec | string | `"86400"` |  |
| config.oauth.urlEncodeScopeSpaces | bool | `false` | When true, percent-encode spaces in the OIDC authorization request as %20 instead of '+'. Enable for IdPs (e.g. SiteMinder) that reject '+'-encoded scope lists. Requires authType 'mixed' with an OAuth client secret. |
| config.observability.tracing.enabled | bool | `false` |  |
| config.observability.tracing.endpoint | string | `""` |  |
| config.observability.tracing.env | string | `"ls_self_hosted"` |  |
| config.observability.tracing.exporter | string | `"http"` |  |
| config.observability.tracing.useTls | bool | `true` | Use TLS for OTLP export. |
| config.orgAdminsInstallationUsageExportEnabled | bool | `false` | When true, any org admin can use the usage backfill export. |
| config.personalOrgsDisabled | bool | `true` | Disable personal orgs. |
| config.recoveryAdmin.email | string | `""` | Email of the existing, enabled organization admin this credential authenticates as. Must match a user already provisioned via SSO. |
| config.recoveryAdmin.enabled | bool | `false` |  |
| config.recoveryAdmin.passwordHash | string | `""` | PBKDF2 hash of the recovery password. Use `langsmith auth hash-password` to generate it. Either set in plaintext, or set in the secret specified by existingSecretName above. |
| config.security | object | `{"cors":{"allowedOrigins":"*","allowedOriginsRegex":"","alwaysAllowPathsRegex":""}}` | Security configuration for CORS, headers, and other security-related settings. These settings control cross-origin access and help protect against common web vulnerabilities. |
| config.security.cors | object | `{"allowedOrigins":"*","allowedOriginsRegex":"","alwaysAllowPathsRegex":""}` | CORS (Cross-Origin Resource Sharing) configuration. Controls which origins can make requests to the LangSmith API. By default, CORS is permissive. For production deployments, you should restrict this. |
| config.security.cors.allowedOrigins | string | `"*"` | Comma-separated list of allowed origins. Use "*" to allow all origins (not recommended for production). Example: "https://app.example.com,https://admin.example.com" If allowedOriginsRegex is set, this value is ignored. |
| config.security.cors.allowedOriginsRegex | string | `""` | Regular expression pattern for allowed origins. Takes precedence over allowedOrigins if set. Example: "https://.*\\.example\\.com" to allow all subdomains of example.com. Leave empty to use allowedOrigins instead. |
| config.security.cors.alwaysAllowPathsRegex | string | `""` | Regular expression pattern for paths that should always allow CORS from any origin. Useful for public endpoints like webhooks or public API endpoints. Example: ".*(/feedback/tokens/|/public/).*" |
| config.settings | object | `{"redisRunsExpirySeconds":"21600"}` | Application Settings. These are used to tune the application |
| config.settings.redisRunsExpirySeconds | string | `"21600"` | Optional. Be very careful when lowering this value as it can result in runs being lost if your queue is down/not processing items fast enough. |
| config.signingJwks | string | `""` | JWKS (JSON) of LangSmith's signing keys. Key 0 must be Ed25519/OKP: it signs the OAuth AS / remote MCP (and LLM-auth-proxy) tokens. RSA keys after key 0 (RS256, at least 2048 bits) sign workload identity tokens and, with fleet.agentAccessToken.enabled, agent access tokens; the first RSA key signs. Public keys are served at /.well-known/jwks.json. Set it here (stored in the chart secret) or as key `langsmith_signing_jwks` in config.existingSecretName. The remote MCP server / OAuth AS stay inert until this is set. |
| config.skipValidation | bool | `false` | Skip validation checks in validate.yaml. Used by AWS Marketplace for helm template verification. |
| config.superAdmins | list | `[]` | Email addresses of the installation's super admins. With the organization's installation operations permission, they can view instance health, restart backfills, and create organizations when organization creation is disabled. They are also the only users allowed to use the usage backfill export unless orgAdminsInstallationUsageExportEnabled is set. |
| config.telemetry.logs | bool | `true` | Optional. These values are used to send telemetry to the LangChain team to assist with troubleshooting. |
| config.telemetry.metrics | bool | `true` |  |
| config.telemetry.traces | bool | `true` |  |
| config.ttl | object | `{"enabled":true,"longlivedAllowedDays":[],"perProjectRetention":{"enabled":false},"ttl_period_seconds":{"longlived":"34560000","shortlived":"1209600"}}` | TTL configuration Optional. Used to set TTLS for longlived and shortlived objects. |
| config.ttl.longlivedAllowedDays | list | `[]` | Long-lived retention options in days, for SmithDB-only installs. Empty keeps the default options (30 to 400, up to ttl_period_seconds.longlived). At most 10 values, each between 14 and 36500. Every value is offered, also above ttl_period_seconds.longlived, which stays the default. Create a bucket lifecycle rule for each ttl_<N>d/ prefix, or blobs under it never expire. |
| config.ttl.perProjectRetention.enabled | bool | `false` | Per-project extended retention, off by default. Set to true to turn it on. |
| config.ttl.ttl_period_seconds.longlived | string | `"34560000"` | 400 day longlived and 14 day shortlived. longlived is at most 36500 days (3153600000). |
| config.userOrgCreationDisabled | bool | `true` | Prevent organization creation by users. This includes admins. |
| config.workspaceScopeOrgInvitesEnabled | bool | `false` | Enable Workspace Admins to invite users to the org and workspace. |

## Ace Backend

| Key | Type | Default | Description |
|-----|------|---------|-------------|
| aceBackend.autoscaling.hpa.enabled | bool | `false` |  |
| aceBackend.autoscaling.hpa.maxReplicas | int | `5` |  |
| aceBackend.autoscaling.hpa.minReplicas | int | `1` |  |
| aceBackend.autoscaling.hpa.targetCPUUtilizationPercentage | int | `50` |  |
| aceBackend.autoscaling.hpa.targetMemoryUtilizationPercentage | int | `80` |  |
| aceBackend.autoscaling.keda.annotations | object | `{}` |  |
| aceBackend.autoscaling.keda.cooldownPeriod | int | `300` |  |
| aceBackend.autoscaling.keda.enabled | bool | `false` |  |
| aceBackend.autoscaling.keda.initialCooldownPeriod | int | `0` |  |
| aceBackend.autoscaling.keda.labels | object | `{}` |  |
| aceBackend.autoscaling.keda.maxReplicaCount | int | `5` |  |
| aceBackend.autoscaling.keda.minReplicaCount | int | `1` |  |
| aceBackend.autoscaling.keda.pollingInterval | int | `30` |  |
| aceBackend.autoscaling.keda.scaleDownPolicy.periodSeconds | int | `300` |  |
| aceBackend.autoscaling.keda.scaleDownPolicy.value | int | `100` |  |
| aceBackend.autoscaling.keda.scaleDownStabilizationWindowSeconds | int | `1800` |  |
| aceBackend.autoscaling.keda.scaleUpPolicy.periodSeconds | int | `15` |  |
| aceBackend.autoscaling.keda.scaleUpPolicy.value | int | `100` |  |
| aceBackend.autoscaling.keda.targetCPUUtilizationPercentage | int | `50` |  |
| aceBackend.autoscaling.keda.targetMemoryUtilizationPercentage | int | `80` |  |
| aceBackend.containerPort | int | `1987` |  |
| aceBackend.deployment.affinity | object | `{}` |  |
| aceBackend.deployment.annotations | object | `{}` |  |
| aceBackend.deployment.command[0] | string | `"./entrypoint.sh"` |  |
| aceBackend.deployment.extraContainerConfig | object | `{}` |  |
| aceBackend.deployment.extraEnv | list | `[]` |  |
| aceBackend.deployment.initContainers | list | `[]` |  |
| aceBackend.deployment.labels | object | `{}` |  |
| aceBackend.deployment.lifecycle | object | `{}` |  |
| aceBackend.deployment.livenessProbe.failureThreshold | int | `6` |  |
| aceBackend.deployment.livenessProbe.httpGet.path | string | `"/ok"` |  |
| aceBackend.deployment.livenessProbe.httpGet.port | int | `1987` |  |
| aceBackend.deployment.livenessProbe.periodSeconds | int | `10` |  |
| aceBackend.deployment.livenessProbe.timeoutSeconds | int | `1` |  |
| aceBackend.deployment.nodeSelector | object | `{}` |  |
| aceBackend.deployment.podSecurityContext | object | `{}` |  |
| aceBackend.deployment.priorityClassName | string | `""` |  |
| aceBackend.deployment.readinessProbe.failureThreshold | int | `6` |  |
| aceBackend.deployment.readinessProbe.httpGet.path | string | `"/ok"` |  |
| aceBackend.deployment.readinessProbe.httpGet.port | int | `1987` |  |
| aceBackend.deployment.readinessProbe.periodSeconds | int | `10` |  |
| aceBackend.deployment.readinessProbe.timeoutSeconds | int | `1` |  |
| aceBackend.deployment.replicas | int | `1` |  |
| aceBackend.deployment.resources.limits.cpu | int | `2` |  |
| aceBackend.deployment.resources.limits.memory | string | `"4000Mi"` |  |
| aceBackend.deployment.resources.requests.cpu | int | `1` |  |
| aceBackend.deployment.resources.requests.memory | string | `"2000Mi"` |  |
| aceBackend.deployment.securityContext | object | `{}` |  |
| aceBackend.deployment.sidecars | list | `[]` |  |
| aceBackend.deployment.startupProbe.failureThreshold | int | `6` |  |
| aceBackend.deployment.startupProbe.httpGet.path | string | `"/ok"` |  |
| aceBackend.deployment.startupProbe.httpGet.port | int | `1987` |  |
| aceBackend.deployment.startupProbe.periodSeconds | int | `10` |  |
| aceBackend.deployment.startupProbe.timeoutSeconds | int | `1` |  |
| aceBackend.deployment.terminationGracePeriodSeconds | int | `30` |  |
| aceBackend.deployment.tolerations | list | `[]` |  |
| aceBackend.deployment.topologySpreadConstraints | list | `[]` |  |
| aceBackend.deployment.volumeMounts | list | `[]` |  |
| aceBackend.deployment.volumes | list | `[]` |  |
| aceBackend.name | string | `"ace-backend"` |  |
| aceBackend.pdb.annotations | object | `{}` |  |
| aceBackend.pdb.enabled | bool | `false` |  |
| aceBackend.pdb.labels | object | `{}` |  |
| aceBackend.pdb.minAvailable | int | `1` |  |
| aceBackend.rollout | object | `{"enabled":false,"strategy":{"canary":{"steps":[{"setWeight":100}]}}}` | ArgoCD Rollouts configuration. If enabled, will create a Rollout resource instead of a Deployment. See https://argo-rollouts.readthedocs.io/ |
| aceBackend.rollout.strategy | object | `{"canary":{"steps":[{"setWeight":100}]}}` | Rollout strategy configuration. See https://argo-rollouts.readthedocs.io/en/stable/features/specification/ |
| aceBackend.service.annotations | object | `{}` |  |
| aceBackend.service.labels | object | `{}` |  |
| aceBackend.service.loadBalancerIP | string | `""` |  |
| aceBackend.service.loadBalancerSourceRanges | list | `[]` |  |
| aceBackend.service.port | int | `1987` |  |
| aceBackend.service.type | string | `"ClusterIP"` |  |
| aceBackend.serviceAccount.annotations | object | `{}` |  |
| aceBackend.serviceAccount.automountServiceAccountToken | bool | `true` |  |
| aceBackend.serviceAccount.create | bool | `true` |  |
| aceBackend.serviceAccount.labels | object | `{}` |  |
| aceBackend.serviceAccount.name | string | `""` |  |

## Backend

| Key | Type | Default | Description |
|-----|------|---------|-------------|
| backend.authBootstrap.affinity | object | `{}` |  |
| backend.authBootstrap.annotations | object | `{}` |  |
| backend.authBootstrap.command[0] | string | `"./auth_bootstrap_entrypoint.sh"` |  |
| backend.authBootstrap.extraContainerConfig | object | `{}` |  |
| backend.authBootstrap.extraEnv | list | `[]` |  |
| backend.authBootstrap.initContainers | list | `[]` |  |
| backend.authBootstrap.labels | object | `{}` |  |
| backend.authBootstrap.nodeSelector | object | `{}` |  |
| backend.authBootstrap.podSecurityContext | object | `{}` |  |
| backend.authBootstrap.randomizeName | bool | `false` |  |
| backend.authBootstrap.resources.limits.cpu | string | `"1000m"` |  |
| backend.authBootstrap.resources.limits.memory | string | `"1Gi"` |  |
| backend.authBootstrap.resources.requests.cpu | string | `"200m"` |  |
| backend.authBootstrap.resources.requests.memory | string | `"500Mi"` |  |
| backend.authBootstrap.securityContext | object | `{}` |  |
| backend.authBootstrap.sidecars | list | `[]` |  |
| backend.authBootstrap.tolerations | list | `[]` |  |
| backend.authBootstrap.topologySpreadConstraints | list | `[]` |  |
| backend.authBootstrap.ttlSecondsAfterFinished | int | `600` |  |
| backend.authBootstrap.volumeMounts | list | `[]` |  |
| backend.authBootstrap.volumes | list | `[]` |  |
| backend.autoscaling.hpa.additionalMetrics | list | `[]` |  |
| backend.autoscaling.hpa.enabled | bool | `false` |  |
| backend.autoscaling.hpa.maxReplicas | int | `6` |  |
| backend.autoscaling.hpa.minReplicas | int | `2` |  |
| backend.autoscaling.hpa.targetCPUUtilizationPercentage | int | `50` |  |
| backend.autoscaling.hpa.targetMemoryUtilizationPercentage | int | `80` |  |
| backend.autoscaling.keda.annotations | object | `{}` |  |
| backend.autoscaling.keda.cooldownPeriod | int | `300` |  |
| backend.autoscaling.keda.enabled | bool | `false` |  |
| backend.autoscaling.keda.initialCooldownPeriod | int | `0` |  |
| backend.autoscaling.keda.labels | object | `{}` |  |
| backend.autoscaling.keda.maxReplicaCount | int | `6` |  |
| backend.autoscaling.keda.minReplicaCount | int | `2` |  |
| backend.autoscaling.keda.pollingInterval | int | `30` |  |
| backend.autoscaling.keda.scaleDownPolicy.periodSeconds | int | `300` |  |
| backend.autoscaling.keda.scaleDownPolicy.value | int | `100` |  |
| backend.autoscaling.keda.scaleDownStabilizationWindowSeconds | int | `1800` |  |
| backend.autoscaling.keda.scaleUpPolicy.periodSeconds | int | `15` |  |
| backend.autoscaling.keda.scaleUpPolicy.value | int | `100` |  |
| backend.autoscaling.keda.targetCPUUtilizationPercentage | int | `50` |  |
| backend.autoscaling.keda.targetMemoryUtilizationPercentage | int | `80` |  |
| backend.backfillCheck.affinity | object | `{}` |  |
| backend.backfillCheck.annotations | object | `{}` |  |
| backend.backfillCheck.command[0] | string | `"./backfill_check_entrypoint.sh"` |  |
| backend.backfillCheck.enabled | bool | `true` |  |
| backend.backfillCheck.extraContainerConfig | object | `{}` |  |
| backend.backfillCheck.extraEnv | list | `[]` |  |
| backend.backfillCheck.initContainers | list | `[]` |  |
| backend.backfillCheck.labels | object | `{}` |  |
| backend.backfillCheck.nodeSelector | object | `{}` |  |
| backend.backfillCheck.podSecurityContext | object | `{}` |  |
| backend.backfillCheck.randomizeName | bool | `false` |  |
| backend.backfillCheck.resources.limits.cpu | string | `"500m"` |  |
| backend.backfillCheck.resources.limits.memory | string | `"512Mi"` |  |
| backend.backfillCheck.resources.requests.cpu | string | `"100m"` |  |
| backend.backfillCheck.resources.requests.memory | string | `"256Mi"` |  |
| backend.backfillCheck.securityContext | object | `{}` |  |
| backend.backfillCheck.sidecars | list | `[]` |  |
| backend.backfillCheck.tolerations | list | `[]` |  |
| backend.backfillCheck.topologySpreadConstraints | list | `[]` |  |
| backend.backfillCheck.ttlSecondsAfterFinished | int | `600` |  |
| backend.backfillCheck.volumeMounts | list | `[]` |  |
| backend.backfillCheck.volumes | list | `[]` |  |
| backend.clickhouseMigrations.affinity | object | `{}` |  |
| backend.clickhouseMigrations.annotations | object | `{}` |  |
| backend.clickhouseMigrations.command[0] | string | `"./ch_migration_entrypoint.sh"` |  |
| backend.clickhouseMigrations.enabled | bool | `true` |  |
| backend.clickhouseMigrations.extraContainerConfig | object | `{}` |  |
| backend.clickhouseMigrations.extraEnv | list | `[]` |  |
| backend.clickhouseMigrations.initContainers | list | `[]` |  |
| backend.clickhouseMigrations.labels | object | `{}` |  |
| backend.clickhouseMigrations.nodeSelector | object | `{}` |  |
| backend.clickhouseMigrations.podSecurityContext | object | `{}` |  |
| backend.clickhouseMigrations.randomizeName | bool | `false` |  |
| backend.clickhouseMigrations.resources.limits.cpu | string | `"1000m"` |  |
| backend.clickhouseMigrations.resources.limits.memory | string | `"1Gi"` |  |
| backend.clickhouseMigrations.resources.requests.cpu | string | `"200m"` |  |
| backend.clickhouseMigrations.resources.requests.memory | string | `"500Mi"` |  |
| backend.clickhouseMigrations.securityContext | object | `{}` |  |
| backend.clickhouseMigrations.sidecars | list | `[]` |  |
| backend.clickhouseMigrations.tolerations | list | `[]` |  |
| backend.clickhouseMigrations.topologySpreadConstraints | list | `[]` |  |
| backend.clickhouseMigrations.ttlSecondsAfterFinished | int | `600` |  |
| backend.clickhouseMigrations.volumeMounts | list | `[]` |  |
| backend.clickhouseMigrations.volumes | list | `[]` |  |
| backend.containerPort | int | `1984` |  |
| backend.deployment.affinity | object | `{}` |  |
| backend.deployment.annotations | object | `{}` |  |
| backend.deployment.command[0] | string | `"./entrypoint.sh"` |  |
| backend.deployment.extraContainerConfig | object | `{}` |  |
| backend.deployment.extraEnv | list | `[]` |  |
| backend.deployment.initContainers | list | `[]` |  |
| backend.deployment.labels | object | `{}` |  |
| backend.deployment.lifecycle | object | `{}` |  |
| backend.deployment.livenessProbe.failureThreshold | int | `6` |  |
| backend.deployment.livenessProbe.httpGet.path | string | `"/health"` |  |
| backend.deployment.livenessProbe.httpGet.port | int | `1984` |  |
| backend.deployment.livenessProbe.periodSeconds | int | `10` |  |
| backend.deployment.livenessProbe.timeoutSeconds | int | `10` |  |
| backend.deployment.nodeSelector | object | `{}` |  |
| backend.deployment.podSecurityContext | object | `{}` |  |
| backend.deployment.priorityClassName | string | `""` |  |
| backend.deployment.readinessProbe.failureThreshold | int | `6` |  |
| backend.deployment.readinessProbe.httpGet.path | string | `"/health"` |  |
| backend.deployment.readinessProbe.httpGet.port | int | `1984` |  |
| backend.deployment.readinessProbe.periodSeconds | int | `10` |  |
| backend.deployment.readinessProbe.timeoutSeconds | int | `10` |  |
| backend.deployment.replicas | int | `2` |  |
| backend.deployment.resources.limits.cpu | string | `"2000m"` |  |
| backend.deployment.resources.limits.memory | string | `"4Gi"` |  |
| backend.deployment.resources.requests.cpu | string | `"1000m"` |  |
| backend.deployment.resources.requests.memory | string | `"2Gi"` |  |
| backend.deployment.securityContext | object | `{}` |  |
| backend.deployment.sidecars | list | `[]` |  |
| backend.deployment.startupProbe.failureThreshold | int | `6` |  |
| backend.deployment.startupProbe.httpGet.path | string | `"/health"` |  |
| backend.deployment.startupProbe.httpGet.port | int | `1984` |  |
| backend.deployment.startupProbe.periodSeconds | int | `10` |  |
| backend.deployment.startupProbe.timeoutSeconds | int | `10` |  |
| backend.deployment.terminationGracePeriodSeconds | int | `30` |  |
| backend.deployment.tolerations | list | `[]` |  |
| backend.deployment.topologySpreadConstraints | list | `[]` |  |
| backend.deployment.volumeMounts | list | `[]` |  |
| backend.deployment.volumes | list | `[]` |  |
| backend.e2eTest.affinity | object | `{}` |  |
| backend.e2eTest.annotations | object | `{}` |  |
| backend.e2eTest.command[0] | string | `"python"` |  |
| backend.e2eTest.command[1] | string | `"scripts/test_e2e_trace.pyc"` |  |
| backend.e2eTest.enabled | bool | `true` |  |
| backend.e2eTest.extraContainerConfig | object | `{}` |  |
| backend.e2eTest.extraEnv | list | `[]` |  |
| backend.e2eTest.initContainers | list | `[]` |  |
| backend.e2eTest.labels | object | `{}` |  |
| backend.e2eTest.name | string | `"e2e-test"` |  |
| backend.e2eTest.nodeSelector | object | `{}` |  |
| backend.e2eTest.podSecurityContext | object | `{}` |  |
| backend.e2eTest.resources.limits.cpu | string | `"500m"` |  |
| backend.e2eTest.resources.limits.memory | string | `"1Gi"` |  |
| backend.e2eTest.resources.requests.cpu | string | `"200m"` |  |
| backend.e2eTest.resources.requests.memory | string | `"500Mi"` |  |
| backend.e2eTest.securityContext | object | `{}` |  |
| backend.e2eTest.sidecars | list | `[]` |  |
| backend.e2eTest.tolerations | list | `[]` |  |
| backend.e2eTest.topologySpreadConstraints | list | `[]` |  |
| backend.e2eTest.ttlSecondsAfterFinished | int | `10` |  |
| backend.e2eTest.volumeMounts | list | `[]` |  |
| backend.e2eTest.volumes | list | `[]` |  |
| backend.existingConfigMapName | string | `""` |  |
| backend.migrations.affinity | object | `{}` |  |
| backend.migrations.annotations | object | `{}` |  |
| backend.migrations.command[0] | string | `"./pg_migration_entrypoint.sh"` |  |
| backend.migrations.enabled | bool | `true` |  |
| backend.migrations.extraContainerConfig | object | `{}` |  |
| backend.migrations.extraEnv | list | `[]` |  |
| backend.migrations.initContainers | list | `[]` |  |
| backend.migrations.labels | object | `{}` |  |
| backend.migrations.nodeSelector | object | `{}` |  |
| backend.migrations.podSecurityContext | object | `{}` |  |
| backend.migrations.randomizeName | bool | `false` |  |
| backend.migrations.resources.limits.cpu | string | `"1000m"` |  |
| backend.migrations.resources.limits.memory | string | `"1Gi"` |  |
| backend.migrations.resources.requests.cpu | string | `"200m"` |  |
| backend.migrations.resources.requests.memory | string | `"500Mi"` |  |
| backend.migrations.securityContext | object | `{}` |  |
| backend.migrations.sidecars | list | `[]` |  |
| backend.migrations.tolerations | list | `[]` |  |
| backend.migrations.topologySpreadConstraints | list | `[]` |  |
| backend.migrations.ttlSecondsAfterFinished | int | `600` |  |
| backend.migrations.volumeMounts | list | `[]` |  |
| backend.migrations.volumes | list | `[]` |  |
| backend.name | string | `"backend"` |  |
| backend.pdb.annotations | object | `{}` |  |
| backend.pdb.enabled | bool | `false` |  |
| backend.pdb.labels | object | `{}` |  |
| backend.pdb.minAvailable | int | `1` |  |
| backend.rollout | object | `{"enabled":false,"strategy":{"canary":{"steps":[{"setWeight":100}]}}}` | ArgoCD Rollouts configuration. If enabled, will create a Rollout resource instead of a Deployment. See https://argo-rollouts.readthedocs.io/ |
| backend.rollout.strategy | object | `{"canary":{"steps":[{"setWeight":100}]}}` | Rollout strategy configuration. See https://argo-rollouts.readthedocs.io/en/stable/features/specification/ |
| backend.service.annotations | object | `{}` |  |
| backend.service.labels | object | `{}` |  |
| backend.service.loadBalancerIP | string | `""` |  |
| backend.service.loadBalancerSourceRanges | list | `[]` |  |
| backend.service.port | int | `1984` |  |
| backend.service.type | string | `"ClusterIP"` |  |
| backend.serviceAccount.annotations | object | `{}` |  |
| backend.serviceAccount.automountServiceAccountToken | bool | `true` |  |
| backend.serviceAccount.create | bool | `true` |  |
| backend.serviceAccount.labels | object | `{}` |  |
| backend.serviceAccount.name | string | `""` |  |

## Clickhouse

| Key | Type | Default | Description |
|-----|------|---------|-------------|
| clickhouse.config.allowSimdjson | bool | `true` |  |
| clickhouse.config.logLevel | string | `"warning"` |  |
| clickhouse.containerHttpPort | int | `8123` |  |
| clickhouse.containerNativePort | int | `9000` |  |
| clickhouse.disableSecretCreation | bool | `false` |  |
| clickhouse.enabled | bool | `true` | Enable ClickHouse for ingestion and queries. Keep enabled when using external ClickHouse.  WARNING: Disabling ClickHouse or switching to an external instance DELETES the chart-managed workload on upgrade. Back up its data first; PVCs may be deleted or left orphaned.  To move off ClickHouse, keep this enabled and first stop only its queries with CLICKHOUSE_QUERY_ENABLED=false in commonEnv. Disable it after Settings > Instance shows 7 days with no reads. |
| clickhouse.external.clientCert.certSecretKey | string | `"tls.crt"` |  |
| clickhouse.external.clientCert.keySecretKey | string | `"tls.key"` |  |
| clickhouse.external.clientCert.secretName | string | `""` |  |
| clickhouse.external.cluster | string | `""` |  |
| clickhouse.external.database | string | `"default"` |  |
| clickhouse.external.databaseSecretKey | string | `"clickhouse_db"` |  |
| clickhouse.external.enabled | bool | `false` |  |
| clickhouse.external.existingSecretName | string | `""` |  |
| clickhouse.external.host | string | `""` |  |
| clickhouse.external.hostSecretKey | string | `"clickhouse_host"` |  |
| clickhouse.external.hybrid | bool | `false` | Must be set to true if using managed ClickHouse |
| clickhouse.external.nativePort | string | `"9000"` |  |
| clickhouse.external.nativePortSecretKey | string | `"clickhouse_native_port"` |  |
| clickhouse.external.password | string | `"password"` |  |
| clickhouse.external.passwordSecretKey | string | `"clickhouse_password"` |  |
| clickhouse.external.port | string | `"8123"` |  |
| clickhouse.external.portSecretKey | string | `"clickhouse_port"` |  |
| clickhouse.external.tls | bool | `false` |  |
| clickhouse.external.tlsSecretKey | string | `"clickhouse_tls"` |  |
| clickhouse.external.user | string | `"default"` |  |
| clickhouse.external.userSecretKey | string | `"clickhouse_user"` |  |
| clickhouse.metrics.port | int | `9363` |  |
| clickhouse.name | string | `"clickhouse"` |  |
| clickhouse.pdb.annotations | object | `{}` |  |
| clickhouse.pdb.enabled | bool | `false` |  |
| clickhouse.pdb.labels | object | `{}` |  |
| clickhouse.pdb.minAvailable | int | `1` |  |
| clickhouse.service.annotations | object | `{}` |  |
| clickhouse.service.httpPort | int | `8123` |  |
| clickhouse.service.labels | object | `{}` |  |
| clickhouse.service.loadBalancerIP | string | `""` |  |
| clickhouse.service.loadBalancerSourceRanges | list | `[]` |  |
| clickhouse.service.nativePort | int | `9000` |  |
| clickhouse.service.type | string | `"ClusterIP"` |  |
| clickhouse.serviceAccount.annotations | object | `{}` |  |
| clickhouse.serviceAccount.automountServiceAccountToken | bool | `true` |  |
| clickhouse.serviceAccount.create | bool | `true` |  |
| clickhouse.serviceAccount.labels | object | `{}` |  |
| clickhouse.serviceAccount.name | string | `""` |  |
| clickhouse.statefulSet.affinity | object | `{}` |  |
| clickhouse.statefulSet.annotations | object | `{}` |  |
| clickhouse.statefulSet.command[0] | string | `"/bin/bash"` |  |
| clickhouse.statefulSet.command[1] | string | `"-c"` |  |
| clickhouse.statefulSet.command[2] | string | `"sed 's/id -g/id -gn/' /entrypoint.sh > /tmp/entrypoint.sh; exec bash /tmp/entrypoint.sh"` |  |
| clickhouse.statefulSet.extraContainerConfig | object | `{}` |  |
| clickhouse.statefulSet.extraEnv | list | `[]` |  |
| clickhouse.statefulSet.initContainers | list | `[]` |  |
| clickhouse.statefulSet.labels | object | `{}` |  |
| clickhouse.statefulSet.lifecycle | object | `{}` |  |
| clickhouse.statefulSet.livenessProbe.failureThreshold | int | `6` |  |
| clickhouse.statefulSet.livenessProbe.httpGet.path | string | `"/ping"` |  |
| clickhouse.statefulSet.livenessProbe.httpGet.port | int | `8123` |  |
| clickhouse.statefulSet.livenessProbe.periodSeconds | int | `10` |  |
| clickhouse.statefulSet.livenessProbe.timeoutSeconds | int | `1` |  |
| clickhouse.statefulSet.nodeSelector | object | `{}` |  |
| clickhouse.statefulSet.persistence.enabled | bool | `true` |  |
| clickhouse.statefulSet.persistence.size | string | `"50Gi"` |  |
| clickhouse.statefulSet.persistence.storageClassName | string | `""` |  |
| clickhouse.statefulSet.persistentVolumeClaimRetentionPolicy | object | `{}` |  |
| clickhouse.statefulSet.podSecurityContext | object | `{}` |  |
| clickhouse.statefulSet.priorityClassName | string | `""` | Optional priority class for the in-chart ClickHouse pod. |
| clickhouse.statefulSet.readinessProbe.failureThreshold | int | `6` |  |
| clickhouse.statefulSet.readinessProbe.httpGet.path | string | `"/ping"` |  |
| clickhouse.statefulSet.readinessProbe.httpGet.port | int | `8123` |  |
| clickhouse.statefulSet.readinessProbe.periodSeconds | int | `10` |  |
| clickhouse.statefulSet.readinessProbe.timeoutSeconds | int | `1` |  |
| clickhouse.statefulSet.resources.limits.cpu | string | `"8000m"` |  |
| clickhouse.statefulSet.resources.limits.memory | string | `"32Gi"` |  |
| clickhouse.statefulSet.resources.requests.cpu | string | `"3500m"` |  |
| clickhouse.statefulSet.resources.requests.memory | string | `"12Gi"` |  |
| clickhouse.statefulSet.securityContext | object | `{}` |  |
| clickhouse.statefulSet.sidecars | list | `[]` |  |
| clickhouse.statefulSet.startupProbe.failureThreshold | int | `6` |  |
| clickhouse.statefulSet.startupProbe.httpGet.path | string | `"/ping"` |  |
| clickhouse.statefulSet.startupProbe.httpGet.port | int | `8123` |  |
| clickhouse.statefulSet.startupProbe.periodSeconds | int | `10` |  |
| clickhouse.statefulSet.startupProbe.timeoutSeconds | int | `1` |  |
| clickhouse.statefulSet.terminationGracePeriodSeconds | int | `30` |  |
| clickhouse.statefulSet.tolerations | list | `[]` |  |
| clickhouse.statefulSet.topologySpreadConstraints | list | `[]` |  |
| clickhouse.statefulSet.updateStrategy | object | `{}` | Leave unset to keep the Kubernetes default RollingUpdate behavior. |
| clickhouse.statefulSet.volumeMounts | list | `[]` |  |
| clickhouse.statefulSet.volumes | list | `[]` |  |

## E2E Test

| Key | Type | Default | Description |
|-----|------|---------|-------------|

## Host Backend (Optional)

### Unified Host Backend

By default (`hostBackend.topology: unified`), the backend pods serve the
deployments API and no host-backend pod runs. Size `backend.deployment.resources`
for both. The backend's ServiceAccount gets host-backend's RBAC. Set
`hostBackend.topology: cluster` for a separate host-backend pod.

With `unified`, the chart fails if host-backend-only values are set: move
`hostBackend.deployment` `extraEnv`, `volumes`, `volumeMounts`, `labels`,
`annotations`, `sidecars`, `initContainers` and `extraContainerConfig`, and
`hostBackend.serviceAccount` settings, to the same keys under `backend`. It also
fails on `hostBackend.rbac.create: false`, a custom `backend.deployment.command` or a backend image older than 0.19.8.

| Key | Type | Default | Description |
|-----|------|---------|-------------|
| hostBackend.autoscaling.hpa.enabled | bool | `false` |  |
| hostBackend.autoscaling.hpa.maxReplicas | int | `5` |  |
| hostBackend.autoscaling.hpa.minReplicas | int | `1` |  |
| hostBackend.autoscaling.hpa.targetCPUUtilizationPercentage | int | `50` |  |
| hostBackend.autoscaling.hpa.targetMemoryUtilizationPercentage | int | `80` |  |
| hostBackend.autoscaling.keda.annotations | object | `{}` |  |
| hostBackend.autoscaling.keda.cooldownPeriod | int | `300` |  |
| hostBackend.autoscaling.keda.enabled | bool | `false` |  |
| hostBackend.autoscaling.keda.initialCooldownPeriod | int | `0` |  |
| hostBackend.autoscaling.keda.labels | object | `{}` |  |
| hostBackend.autoscaling.keda.maxReplicaCount | int | `5` |  |
| hostBackend.autoscaling.keda.minReplicaCount | int | `1` |  |
| hostBackend.autoscaling.keda.pollingInterval | int | `30` |  |
| hostBackend.autoscaling.keda.scaleDownPolicy.periodSeconds | int | `300` |  |
| hostBackend.autoscaling.keda.scaleDownPolicy.value | int | `100` |  |
| hostBackend.autoscaling.keda.scaleDownStabilizationWindowSeconds | int | `1800` |  |
| hostBackend.autoscaling.keda.scaleUpPolicy.periodSeconds | int | `15` |  |
| hostBackend.autoscaling.keda.scaleUpPolicy.value | int | `100` |  |
| hostBackend.autoscaling.keda.targetCPUUtilizationPercentage | int | `50` |  |
| hostBackend.autoscaling.keda.targetMemoryUtilizationPercentage | int | `80` |  |
| hostBackend.containerPort | int | `1985` |  |
| hostBackend.deployment.affinity | object | `{}` |  |
| hostBackend.deployment.annotations | object | `{}` |  |
| hostBackend.deployment.command[0] | string | `"host_backend_entrypoint.sh"` |  |
| hostBackend.deployment.extraContainerConfig | object | `{}` |  |
| hostBackend.deployment.extraEnv | list | `[]` |  |
| hostBackend.deployment.initContainers | list | `[]` |  |
| hostBackend.deployment.labels | object | `{}` |  |
| hostBackend.deployment.lifecycle | object | `{}` |  |
| hostBackend.deployment.livenessProbe.failureThreshold | int | `6` |  |
| hostBackend.deployment.livenessProbe.httpGet.path | string | `"/ok"` |  |
| hostBackend.deployment.livenessProbe.httpGet.port | int | `1985` |  |
| hostBackend.deployment.livenessProbe.periodSeconds | int | `10` |  |
| hostBackend.deployment.livenessProbe.timeoutSeconds | int | `1` |  |
| hostBackend.deployment.nodeSelector | object | `{}` |  |
| hostBackend.deployment.podSecurityContext | object | `{}` |  |
| hostBackend.deployment.priorityClassName | string | `""` |  |
| hostBackend.deployment.readinessProbe.failureThreshold | int | `6` |  |
| hostBackend.deployment.readinessProbe.httpGet.path | string | `"/ok"` |  |
| hostBackend.deployment.readinessProbe.httpGet.port | int | `1985` |  |
| hostBackend.deployment.readinessProbe.periodSeconds | int | `10` |  |
| hostBackend.deployment.readinessProbe.timeoutSeconds | int | `1` |  |
| hostBackend.deployment.replicas | int | `1` |  |
| hostBackend.deployment.resources.limits.cpu | string | `"1000m"` |  |
| hostBackend.deployment.resources.limits.memory | string | `"2Gi"` |  |
| hostBackend.deployment.resources.requests.cpu | string | `"200m"` |  |
| hostBackend.deployment.resources.requests.memory | string | `"1000Mi"` |  |
| hostBackend.deployment.securityContext | object | `{}` |  |
| hostBackend.deployment.sidecars | list | `[]` |  |
| hostBackend.deployment.startupProbe.failureThreshold | int | `6` |  |
| hostBackend.deployment.startupProbe.httpGet.path | string | `"/ok"` |  |
| hostBackend.deployment.startupProbe.httpGet.port | int | `1985` |  |
| hostBackend.deployment.startupProbe.periodSeconds | int | `10` |  |
| hostBackend.deployment.startupProbe.timeoutSeconds | int | `1` |  |
| hostBackend.deployment.terminationGracePeriodSeconds | int | `30` |  |
| hostBackend.deployment.tolerations | list | `[]` |  |
| hostBackend.deployment.topologySpreadConstraints | list | `[]` |  |
| hostBackend.deployment.volumeMounts | list | `[]` |  |
| hostBackend.deployment.volumes | list | `[]` |  |
| hostBackend.enabled | bool | `false` |  |
| hostBackend.name | string | `"host-backend"` |  |
| hostBackend.pdb.annotations | object | `{}` |  |
| hostBackend.pdb.enabled | bool | `false` |  |
| hostBackend.pdb.labels | object | `{}` |  |
| hostBackend.pdb.minAvailable | int | `1` |  |
| hostBackend.rbac.annotations | object | `{}` |  |
| hostBackend.rbac.create | bool | `true` |  |
| hostBackend.rbac.labels | object | `{}` |  |
| hostBackend.rollout | object | `{"enabled":false,"strategy":{"canary":{"steps":[{"setWeight":100}]}}}` | ArgoCD Rollouts configuration. If enabled, will create a Rollout resource instead of a Deployment. See https://argo-rollouts.readthedocs.io/ |
| hostBackend.rollout.strategy | object | `{"canary":{"steps":[{"setWeight":100}]}}` | Rollout strategy configuration. See https://argo-rollouts.readthedocs.io/en/stable/features/specification/ |
| hostBackend.service.annotations | object | `{}` |  |
| hostBackend.service.labels | object | `{}` |  |
| hostBackend.service.loadBalancerIP | string | `""` |  |
| hostBackend.service.loadBalancerSourceRanges | list | `[]` |  |
| hostBackend.service.port | int | `1985` |  |
| hostBackend.service.type | string | `"ClusterIP"` |  |
| hostBackend.serviceAccount.annotations | object | `{}` |  |
| hostBackend.serviceAccount.automountServiceAccountToken | bool | `true` |  |
| hostBackend.serviceAccount.create | bool | `true` |  |
| hostBackend.serviceAccount.labels | object | `{}` |  |
| hostBackend.serviceAccount.name | string | `""` |  |
| hostBackend.topology | string | `"unified"` | `unified` serves the host-backend API from the backend pods. `cluster` runs a separate host-backend pod. |

## Frontend

| Key | Type | Default | Description |
|-----|------|---------|-------------|
| frontend.autoscaling.hpa.additionalMetrics | list | `[]` |  |
| frontend.autoscaling.hpa.enabled | bool | `false` |  |
| frontend.autoscaling.hpa.maxReplicas | int | `5` |  |
| frontend.autoscaling.hpa.minReplicas | int | `1` |  |
| frontend.autoscaling.hpa.targetCPUUtilizationPercentage | int | `50` |  |
| frontend.autoscaling.hpa.targetMemoryUtilizationPercentage | int | `80` |  |
| frontend.autoscaling.keda.annotations | object | `{}` |  |
| frontend.autoscaling.keda.cooldownPeriod | int | `300` |  |
| frontend.autoscaling.keda.enabled | bool | `false` |  |
| frontend.autoscaling.keda.initialCooldownPeriod | int | `0` |  |
| frontend.autoscaling.keda.labels | object | `{}` |  |
| frontend.autoscaling.keda.maxReplicaCount | int | `5` |  |
| frontend.autoscaling.keda.minReplicaCount | int | `1` |  |
| frontend.autoscaling.keda.pollingInterval | int | `30` |  |
| frontend.autoscaling.keda.scaleDownPolicy.periodSeconds | int | `300` |  |
| frontend.autoscaling.keda.scaleDownPolicy.value | int | `100` |  |
| frontend.autoscaling.keda.scaleDownStabilizationWindowSeconds | int | `1800` |  |
| frontend.autoscaling.keda.scaleUpPolicy.periodSeconds | int | `15` |  |
| frontend.autoscaling.keda.scaleUpPolicy.value | int | `100` |  |
| frontend.autoscaling.keda.targetCPUUtilizationPercentage | int | `50` |  |
| frontend.autoscaling.keda.targetMemoryUtilizationPercentage | int | `80` |  |
| frontend.clientHeaderBufferSize | string | `"1k"` |  |
| frontend.containerPort | int | `8080` |  |
| frontend.cspHeader | string | `"frame-ancestors 'self'; object-src 'none'"` |  |
| frontend.deployment.affinity | object | `{}` |  |
| frontend.deployment.annotations | object | `{}` |  |
| frontend.deployment.command[0] | string | `"/entrypoint.sh"` |  |
| frontend.deployment.extraContainerConfig | object | `{}` |  |
| frontend.deployment.extraEnv | list | `[]` |  |
| frontend.deployment.initContainers | list | `[]` |  |
| frontend.deployment.labels | object | `{}` |  |
| frontend.deployment.lifecycle | object | `{}` |  |
| frontend.deployment.livenessProbe.failureThreshold | int | `10` |  |
| frontend.deployment.livenessProbe.httpGet.path | string | `"/health"` |  |
| frontend.deployment.livenessProbe.httpGet.port | int | `8080` |  |
| frontend.deployment.livenessProbe.periodSeconds | int | `10` |  |
| frontend.deployment.livenessProbe.timeoutSeconds | int | `1` |  |
| frontend.deployment.nodeSelector | object | `{}` |  |
| frontend.deployment.podSecurityContext | object | `{}` |  |
| frontend.deployment.priorityClassName | string | `""` |  |
| frontend.deployment.readinessProbe.failureThreshold | int | `10` |  |
| frontend.deployment.readinessProbe.httpGet.path | string | `"/health"` |  |
| frontend.deployment.readinessProbe.httpGet.port | int | `8080` |  |
| frontend.deployment.readinessProbe.periodSeconds | int | `10` |  |
| frontend.deployment.readinessProbe.timeoutSeconds | int | `1` |  |
| frontend.deployment.replicas | int | `1` |  |
| frontend.deployment.resources.limits.cpu | string | `"1000m"` |  |
| frontend.deployment.resources.limits.memory | string | `"2Gi"` |  |
| frontend.deployment.resources.requests.cpu | string | `"500m"` |  |
| frontend.deployment.resources.requests.memory | string | `"1Gi"` |  |
| frontend.deployment.securityContext | object | `{}` |  |
| frontend.deployment.sidecars | list | `[]` |  |
| frontend.deployment.startupProbe.failureThreshold | int | `10` |  |
| frontend.deployment.startupProbe.httpGet.path | string | `"/health"` |  |
| frontend.deployment.startupProbe.httpGet.port | int | `8080` |  |
| frontend.deployment.startupProbe.periodSeconds | int | `10` |  |
| frontend.deployment.startupProbe.timeoutSeconds | int | `1` |  |
| frontend.deployment.terminationGracePeriodSeconds | int | `30` |  |
| frontend.deployment.tolerations | list | `[]` |  |
| frontend.deployment.topologySpreadConstraints | list | `[]` |  |
| frontend.deployment.volumeMounts | list | `[]` |  |
| frontend.deployment.volumes | list | `[]` |  |
| frontend.enabled | bool | `true` |  |
| frontend.existingConfigMapName | string | `""` |  |
| frontend.includeNonce | bool | `false` |  |
| frontend.ipv6Enabled | bool | `true` |  |
| frontend.keepAliveTimeout | string | `"75"` |  |
| frontend.largeClientHeaderBuffers | string | `"4 8k"` |  |
| frontend.maxBodySize | string | `"25M"` |  |
| frontend.name | string | `"frontend"` |  |
| frontend.pdb.annotations | object | `{}` |  |
| frontend.pdb.enabled | bool | `false` |  |
| frontend.pdb.labels | object | `{}` |  |
| frontend.pdb.minAvailable | int | `1` |  |
| frontend.proxyConnectTimeout | string | `"60"` |  |
| frontend.proxyReadTimeout | string | `"300"` |  |
| frontend.proxyWriteTimeout | string | `"300"` |  |
| frontend.rollout | object | `{"enabled":false,"strategy":{"canary":{"steps":[{"setWeight":100}]}}}` | ArgoCD Rollouts configuration. If enabled, will create a Rollout resource instead of a Deployment. See https://argo-rollouts.readthedocs.io/ |
| frontend.rollout.strategy | object | `{"canary":{"steps":[{"setWeight":100}]}}` | Rollout strategy configuration. See https://argo-rollouts.readthedocs.io/en/stable/features/specification/ |
| frontend.service.annotations | object | `{}` |  |
| frontend.service.httpPort | int | `80` |  |
| frontend.service.httpsPort | int | `443` |  |
| frontend.service.labels | object | `{}` |  |
| frontend.service.loadBalancerIP | string | `""` |  |
| frontend.service.loadBalancerSourceRanges | list | `[]` |  |
| frontend.service.type | string | `"LoadBalancer"` |  |
| frontend.serviceAccount.annotations | object | `{}` |  |
| frontend.serviceAccount.automountServiceAccountToken | bool | `true` |  |
| frontend.serviceAccount.create | bool | `true` |  |
| frontend.serviceAccount.labels | object | `{}` |  |
| frontend.serviceAccount.name | string | `""` |  |
| frontend.ssl.certificatePath | string | `""` |  |
| frontend.ssl.enabled | bool | `false` |  |
| frontend.ssl.keyPath | string | `""` |  |
| frontend.ssl.port | int | `8443` |  |

## Listener (Optional)

### Unified Listener

By default (`listener.topology: unified`), the queue pods run the listener's
work and no listener pod runs. Size `queue.deployment.resources` for the extra
load. The queue's service account gets the listener's RBAC. Set
`listener.topology: cluster` for a separate listener pod on installations with
many deployments or frequent builds. Switching modes restarts any in-progress
builds.

With `unified`, the chart fails if these listener values are set. Move each one to
the queue pod:

| Listener value | Queue value |
|---|---|
| `listener.deployment.extraEnv` | `queue.deployment.extraEnv` |
| `listener.deployment.volumes` | `queue.deployment.volumes` |
| `listener.deployment.volumeMounts` | `queue.deployment.volumeMounts` |
| `listener.deployment.labels`, `.annotations` | `queue.deployment.labels`, `.annotations` |
| `listener.deployment.sidecars`, `.initContainers` | `queue.deployment.sidecars`, `.initContainers` |
| `listener.deployment.extraContainerConfig` | `queue.deployment.extraContainerConfig` |
| `listener.serviceAccount.create`, `.name`, `.annotations` | `queue.serviceAccount.create`, `.name`, `.annotations` |
| `listener.rbac.create: false` | Bind your RBAC to the queue ServiceAccount |

Sizing and placement values (`resources`, `autoscaling`, `nodeSelector`, and similar)
do not fail: the queue's own values apply. On AWS without IRSA, check that the queue
runs on nodes whose IAM role allows builds.

| Key | Type | Default | Description |
|-----|------|---------|-------------|
| listener.autoscaling.hpa.enabled | bool | `false` |  |
| listener.autoscaling.hpa.maxReplicas | int | `10` |  |
| listener.autoscaling.hpa.minReplicas | int | `1` |  |
| listener.autoscaling.hpa.targetCPUUtilizationPercentage | int | `50` |  |
| listener.autoscaling.hpa.targetMemoryUtilizationPercentage | int | `80` |  |
| listener.autoscaling.keda.annotations | object | `{}` |  |
| listener.autoscaling.keda.cooldownPeriod | int | `300` |  |
| listener.autoscaling.keda.enabled | bool | `false` |  |
| listener.autoscaling.keda.fallback.failureThreshold | int | `3` |  |
| listener.autoscaling.keda.fallback.replicas | int | `2` |  |
| listener.autoscaling.keda.initialCooldownPeriod | int | `0` |  |
| listener.autoscaling.keda.labels | object | `{}` |  |
| listener.autoscaling.keda.maxReplicaCount | int | `10` |  |
| listener.autoscaling.keda.minReplicaCount | int | `1` |  |
| listener.autoscaling.keda.pollingInterval | int | `30` |  |
| listener.autoscaling.keda.queueTargetSize | string | `"5"` |  |
| listener.autoscaling.keda.scaleDownPolicy.periodSeconds | int | `300` |  |
| listener.autoscaling.keda.scaleDownPolicy.value | int | `100` |  |
| listener.autoscaling.keda.scaleDownStabilizationWindowSeconds | int | `1800` |  |
| listener.autoscaling.keda.scaleUpPolicy.periodSeconds | int | `15` |  |
| listener.autoscaling.keda.scaleUpPolicy.value | int | `100` |  |
| listener.autoscaling.keda.targetCPUUtilizationPercentage | int | `50` |  |
| listener.autoscaling.keda.targetMemoryUtilizationPercentage | int | `80` |  |
| listener.containerPort | int | `8080` |  |
| listener.deployment.affinity | object | `{}` |  |
| listener.deployment.annotations | object | `{}` |  |
| listener.deployment.command[0] | string | `"host_backend_entrypoint.sh"` |  |
| listener.deployment.command[1] | string | `"./listener_entrypoint.sh"` |  |
| listener.deployment.extraContainerConfig | object | `{}` |  |
| listener.deployment.extraEnv | list | `[]` |  |
| listener.deployment.initContainers | list | `[]` |  |
| listener.deployment.labels | object | `{}` |  |
| listener.deployment.lifecycle | object | `{}` |  |
| listener.deployment.livenessProbe.exec.command[0] | string | `"saq"` |  |
| listener.deployment.livenessProbe.exec.command[1] | string | `"app.workers.queues.host_worker.settings"` |  |
| listener.deployment.livenessProbe.exec.command[2] | string | `"--check"` |  |
| listener.deployment.livenessProbe.failureThreshold | int | `6` |  |
| listener.deployment.livenessProbe.periodSeconds | int | `60` |  |
| listener.deployment.livenessProbe.timeoutSeconds | int | `60` |  |
| listener.deployment.nodeSelector | object | `{}` |  |
| listener.deployment.podSecurityContext | object | `{}` |  |
| listener.deployment.priorityClassName | string | `""` |  |
| listener.deployment.readinessProbe.failureThreshold | int | `6` |  |
| listener.deployment.readinessProbe.httpGet.path | string | `"/health"` |  |
| listener.deployment.readinessProbe.httpGet.port | int | `8080` |  |
| listener.deployment.readinessProbe.periodSeconds | int | `10` |  |
| listener.deployment.readinessProbe.timeoutSeconds | int | `10` |  |
| listener.deployment.redisMaxConnections | int | `250` | Maximum Redis connections per pod. Keep replicas x this value below your Redis maxclients. |
| listener.deployment.replicas | int | `1` |  |
| listener.deployment.resources.limits.cpu | string | `"2000m"` |  |
| listener.deployment.resources.limits.memory | string | `"4Gi"` |  |
| listener.deployment.resources.requests.cpu | string | `"1000m"` |  |
| listener.deployment.resources.requests.memory | string | `"2Gi"` |  |
| listener.deployment.securityContext | object | `{}` |  |
| listener.deployment.sidecars | list | `[]` |  |
| listener.deployment.startupProbe.failureThreshold | int | `6` |  |
| listener.deployment.startupProbe.httpGet.path | string | `"/health"` |  |
| listener.deployment.startupProbe.httpGet.port | int | `8080` |  |
| listener.deployment.startupProbe.periodSeconds | int | `10` |  |
| listener.deployment.startupProbe.timeoutSeconds | int | `10` |  |
| listener.deployment.terminationGracePeriodSeconds | int | `30` |  |
| listener.deployment.tolerations | list | `[]` |  |
| listener.deployment.topologySpreadConstraints | list | `[]` |  |
| listener.deployment.volumeMounts | list | `[]` |  |
| listener.deployment.volumes | list | `[]` |  |
| listener.name | string | `"listener"` |  |
| listener.pdb.annotations | object | `{}` |  |
| listener.pdb.enabled | bool | `false` |  |
| listener.pdb.labels | object | `{}` |  |
| listener.pdb.minAvailable | int | `1` |  |
| listener.rbac.annotations | object | `{}` |  |
| listener.rbac.create | bool | `true` |  |
| listener.rbac.labels | object | `{}` |  |
| listener.rollout | object | `{"enabled":false,"strategy":{"canary":{"steps":[{"setWeight":100}]}}}` | ArgoCD Rollouts configuration. If enabled, will create a Rollout resource instead of a Deployment. See https://argo-rollouts.readthedocs.io/ |
| listener.rollout.strategy | object | `{"canary":{"steps":[{"setWeight":100}]}}` | Rollout strategy configuration. See https://argo-rollouts.readthedocs.io/en/stable/features/specification/ |
| listener.serviceAccount.annotations | object | `{}` |  |
| listener.serviceAccount.automountServiceAccountToken | bool | `true` |  |
| listener.serviceAccount.create | bool | `true` |  |
| listener.serviceAccount.labels | object | `{}` |  |
| listener.serviceAccount.name | string | `""` |  |
| listener.topology | string | `"unified"` | `unified` runs the listener's work on the queue pods and is good for most installations. `cluster` runs a separate listener pod; use it only for installations with many deployments or frequent builds. Only applies when config.deployment.enabled is true. |

## Agent Gateway (Optional)

### Unified Agent Gateway

By default (`agentGateway.topology: unified`), platform-backend serves the gateway
at `/gateway` on its existing port and Service, and no agent-gateway pod runs. This
requires a backend image with embedded gateway support. Size
`platformBackend.deployment.resources` and its scaling for the extra load, and attach
provider IAM permissions to the platform-backend service account. Set
`agentGateway.topology: cluster` for a separate agent-gateway pod when gateway
traffic needs its own scaling. Switching modes restarts the affected workloads and
may interrupt in-flight model streams.

With `unified`, the chart fails if these agentGateway values are set. Move each one
to platform-backend:

| Agent Gateway value | Platform Backend value |
|---|---|
| `agentGateway.deployment.extraEnv` | `platformBackend.deployment.extraEnv` |
| `agentGateway.deployment.volumes` | `platformBackend.deployment.volumes` |
| `agentGateway.deployment.volumeMounts` | `platformBackend.deployment.volumeMounts` |
| `agentGateway.deployment.labels`, `.annotations` | `platformBackend.deployment.labels`, `.annotations` |
| `agentGateway.deployment.sidecars`, `.initContainers` | `platformBackend.deployment.sidecars`, `.initContainers` |
| `agentGateway.deployment.extraContainerConfig` | `platformBackend.deployment.extraContainerConfig` |
| `agentGateway.serviceAccount.create`, `.name`, `.annotations` | `platformBackend.serviceAccount.create`, `.name`, `.annotations` |

Sizing and placement values (`resources`, `autoscaling`, `nodeSelector`, and similar)
do not fail: platform-backend's own values apply. Presidio Analyzer remains a
separate service.

| Key | Type | Default | Description |
|-----|------|---------|-------------|
| agentGateway.autoscaling.createHpa | bool | `true` |  |
| agentGateway.autoscaling.enabled | bool | `true` |  |
| agentGateway.autoscaling.maxReplicas | int | `5` |  |
| agentGateway.autoscaling.minReplicas | int | `1` |  |
| agentGateway.autoscaling.targetCPUUtilizationPercentage | int | `50` |  |
| agentGateway.autoscaling.targetMemoryUtilizationPercentage | int | `70` |  |
| agentGateway.containerPort | int | `8083` |  |
| agentGateway.deployment.affinity | object | `{}` |  |
| agentGateway.deployment.annotations | object | `{}` |  |
| agentGateway.deployment.command[0] | string | `"agent_gateway_entrypoint.sh"` |  |
| agentGateway.deployment.extraContainerConfig | object | `{}` |  |
| agentGateway.deployment.extraEnv | list | `[]` |  |
| agentGateway.deployment.initContainers | list | `[]` |  |
| agentGateway.deployment.labels | object | `{}` |  |
| agentGateway.deployment.lifecycle | object | `{}` |  |
| agentGateway.deployment.livenessProbe.failureThreshold | int | `6` |  |
| agentGateway.deployment.livenessProbe.httpGet.path | string | `"/health"` |  |
| agentGateway.deployment.livenessProbe.httpGet.port | int | `8083` |  |
| agentGateway.deployment.livenessProbe.periodSeconds | int | `10` |  |
| agentGateway.deployment.livenessProbe.timeoutSeconds | int | `3` |  |
| agentGateway.deployment.nodeSelector | object | `{}` |  |
| agentGateway.deployment.podSecurityContext | object | `{}` |  |
| agentGateway.deployment.priorityClassName | string | `""` |  |
| agentGateway.deployment.readinessProbe.failureThreshold | int | `6` |  |
| agentGateway.deployment.readinessProbe.httpGet.path | string | `"/health"` |  |
| agentGateway.deployment.readinessProbe.httpGet.port | int | `8083` |  |
| agentGateway.deployment.readinessProbe.periodSeconds | int | `10` |  |
| agentGateway.deployment.readinessProbe.timeoutSeconds | int | `3` |  |
| agentGateway.deployment.replicas | int | `1` |  |
| agentGateway.deployment.resources.limits.cpu | int | `2` |  |
| agentGateway.deployment.resources.limits.memory | string | `"2Gi"` |  |
| agentGateway.deployment.resources.requests.cpu | int | `1` |  |
| agentGateway.deployment.resources.requests.memory | string | `"1Gi"` |  |
| agentGateway.deployment.securityContext | object | `{}` |  |
| agentGateway.deployment.sidecars | list | `[]` |  |
| agentGateway.deployment.startupProbe.failureThreshold | int | `6` |  |
| agentGateway.deployment.startupProbe.httpGet.path | string | `"/health"` |  |
| agentGateway.deployment.startupProbe.httpGet.port | int | `8083` |  |
| agentGateway.deployment.startupProbe.periodSeconds | int | `10` |  |
| agentGateway.deployment.startupProbe.timeoutSeconds | int | `3` |  |
| agentGateway.deployment.terminationGracePeriodSeconds | int | `30` |  |
| agentGateway.deployment.tolerations | list | `[]` |  |
| agentGateway.deployment.volumeMounts | list | `[]` |  |
| agentGateway.deployment.volumes | list | `[]` |  |
| agentGateway.enabled | bool | `false` |  |
| agentGateway.name | string | `"agent-gateway"` |  |
| agentGateway.service.annotations | object | `{}` |  |
| agentGateway.service.labels | object | `{}` |  |
| agentGateway.service.port | int | `8083` |  |
| agentGateway.service.type | string | `"ClusterIP"` |  |
| agentGateway.serviceAccount.annotations | object | `{}` |  |
| agentGateway.serviceAccount.automountServiceAccountToken | bool | `true` |  |
| agentGateway.serviceAccount.create | bool | `true` |  |
| agentGateway.serviceAccount.labels | object | `{}` |  |
| agentGateway.serviceAccount.name | string | `""` |  |
| agentGateway.topology | string | `"unified"` | `unified` serves the gateway from platform-backend at /gateway and is good for most installations. `cluster` runs a separate agent-gateway pod; use it when gateway traffic needs its own scaling. |

## Presidio Analyzer (Optional)

| Key | Type | Default | Description |
|-----|------|---------|-------------|
| presidioAnalyzer.autoscaling.enabled | bool | `false` |  |
| presidioAnalyzer.autoscaling.maxReplicas | int | `10` |  |
| presidioAnalyzer.autoscaling.minReplicas | int | `1` |  |
| presidioAnalyzer.autoscaling.targetCPUUtilizationPercentage | int | `80` |  |
| presidioAnalyzer.containerPort | int | `3000` |  |
| presidioAnalyzer.deployment.affinity | object | `{}` |  |
| presidioAnalyzer.deployment.annotations | object | `{}` |  |
| presidioAnalyzer.deployment.extraContainerConfig | object | `{}` |  |
| presidioAnalyzer.deployment.extraEnv | list | `[]` |  |
| presidioAnalyzer.deployment.initContainers | list | `[]` |  |
| presidioAnalyzer.deployment.labels | object | `{}` |  |
| presidioAnalyzer.deployment.lifecycle | object | `{}` |  |
| presidioAnalyzer.deployment.livenessProbe.failureThreshold | int | `6` |  |
| presidioAnalyzer.deployment.livenessProbe.httpGet.path | string | `"/health"` |  |
| presidioAnalyzer.deployment.livenessProbe.httpGet.port | int | `3000` |  |
| presidioAnalyzer.deployment.livenessProbe.periodSeconds | int | `10` |  |
| presidioAnalyzer.deployment.livenessProbe.timeoutSeconds | int | `3` |  |
| presidioAnalyzer.deployment.nodeSelector | object | `{}` |  |
| presidioAnalyzer.deployment.podSecurityContext | object | `{}` |  |
| presidioAnalyzer.deployment.priorityClassName | string | `""` |  |
| presidioAnalyzer.deployment.readinessProbe.failureThreshold | int | `6` |  |
| presidioAnalyzer.deployment.readinessProbe.httpGet.path | string | `"/health"` |  |
| presidioAnalyzer.deployment.readinessProbe.httpGet.port | int | `3000` |  |
| presidioAnalyzer.deployment.readinessProbe.periodSeconds | int | `10` |  |
| presidioAnalyzer.deployment.readinessProbe.timeoutSeconds | int | `3` |  |
| presidioAnalyzer.deployment.replicas | int | `1` |  |
| presidioAnalyzer.deployment.resources.limits.cpu | int | `1` |  |
| presidioAnalyzer.deployment.resources.limits.memory | string | `"4Gi"` |  |
| presidioAnalyzer.deployment.resources.requests.cpu | string | `"250m"` |  |
| presidioAnalyzer.deployment.resources.requests.memory | string | `"2Gi"` |  |
| presidioAnalyzer.deployment.securityContext | object | `{}` |  |
| presidioAnalyzer.deployment.sidecars | list | `[]` |  |
| presidioAnalyzer.deployment.startupProbe.failureThreshold | int | `6` |  |
| presidioAnalyzer.deployment.startupProbe.httpGet.path | string | `"/health"` |  |
| presidioAnalyzer.deployment.startupProbe.httpGet.port | int | `3000` |  |
| presidioAnalyzer.deployment.startupProbe.periodSeconds | int | `10` |  |
| presidioAnalyzer.deployment.startupProbe.timeoutSeconds | int | `3` |  |
| presidioAnalyzer.deployment.terminationGracePeriodSeconds | int | `30` |  |
| presidioAnalyzer.deployment.tolerations | list | `[]` |  |
| presidioAnalyzer.deployment.volumeMounts | list | `[]` |  |
| presidioAnalyzer.deployment.volumes | list | `[]` |  |
| presidioAnalyzer.enabled | bool | `false` |  |
| presidioAnalyzer.name | string | `"presidio-analyzer"` |  |
| presidioAnalyzer.service.annotations | object | `{}` |  |
| presidioAnalyzer.service.labels | object | `{}` |  |
| presidioAnalyzer.service.port | int | `3000` |  |
| presidioAnalyzer.service.type | string | `"ClusterIP"` |  |
| presidioAnalyzer.serviceAccount.annotations | object | `{}` |  |
| presidioAnalyzer.serviceAccount.automountServiceAccountToken | bool | `true` |  |
| presidioAnalyzer.serviceAccount.create | bool | `true` |  |
| presidioAnalyzer.serviceAccount.labels | object | `{}` |  |
| presidioAnalyzer.serviceAccount.name | string | `""` |  |

## Operator (Optional)

| Key | Type | Default | Description |
|-----|------|---------|-------------|
| operator.createCRDs | bool | `true` |  |
| operator.deployment.affinity | object | `{}` |  |
| operator.deployment.annotations | object | `{}` |  |
| operator.deployment.extraContainerConfig | object | `{}` |  |
| operator.deployment.extraEnv | list | `[]` |  |
| operator.deployment.initContainers | list | `[]` |  |
| operator.deployment.labels | object | `{}` |  |
| operator.deployment.lifecycle | object | `{}` |  |
| operator.deployment.nodeSelector | object | `{}` |  |
| operator.deployment.podSecurityContext | object | `{}` |  |
| operator.deployment.priorityClassName | string | `""` |  |
| operator.deployment.replicas | int | `1` |  |
| operator.deployment.resources.limits.cpu | string | `"2000m"` |  |
| operator.deployment.resources.limits.memory | string | `"4Gi"` |  |
| operator.deployment.resources.requests.cpu | string | `"1000m"` |  |
| operator.deployment.resources.requests.memory | string | `"2Gi"` |  |
| operator.deployment.securityContext | object | `{}` |  |
| operator.deployment.sidecars | list | `[]` |  |
| operator.deployment.terminationGracePeriodSeconds | int | `30` |  |
| operator.deployment.tolerations | list | `[]` |  |
| operator.deployment.topologySpreadConstraints | list | `[]` |  |
| operator.deployment.volumeMounts | list | `[]` |  |
| operator.deployment.volumes | list | `[]` |  |
| operator.enabled | bool | `true` |  |
| operator.kedaEnabled | bool | `true` |  |
| operator.name | string | `"operator"` |  |
| operator.pdb.annotations | object | `{}` |  |
| operator.pdb.enabled | bool | `false` |  |
| operator.pdb.labels | object | `{}` |  |
| operator.pdb.minAvailable | int | `1` |  |
| operator.rbac.annotations | object | `{}` |  |
| operator.rbac.create | bool | `true` |  |
| operator.rbac.labels | object | `{}` |  |
| operator.rollout | object | `{"enabled":false,"strategy":{"canary":{"steps":[{"setWeight":100}]}}}` | ArgoCD Rollouts configuration. If enabled, will create a Rollout resource instead of a Deployment. See https://argo-rollouts.readthedocs.io/ |
| operator.rollout.strategy | object | `{"canary":{"steps":[{"setWeight":100}]}}` | Rollout strategy configuration. See https://argo-rollouts.readthedocs.io/en/stable/features/specification/ |
| operator.serviceAccount.annotations | object | `{}` |  |
| operator.serviceAccount.automountServiceAccountToken | bool | `true` |  |
| operator.serviceAccount.create | bool | `true` |  |
| operator.serviceAccount.labels | object | `{}` |  |
| operator.serviceAccount.name | string | `""` |  |
| operator.templates.db | string | `"apiVersion: apps/v1\nkind: StatefulSet\nmetadata:\n  name: ${service_name}\nspec:\n  serviceName: ${service_name}\n  selector:\n    matchLabels:\n      app: ${service_name}\n  persistentVolumeClaimRetentionPolicy:\n    whenDeleted: Delete\n    whenScaled: Retain\n  template:\n    metadata:\n      labels:\n        app: ${service_name}\n    spec:\n      {{- with .Values.images.imagePullSecrets }}\n      imagePullSecrets:\n        {{- toYaml . | nindent 8 }}\n      {{- end }}\n      containers:\n      - name: postgres\n        image: {{ include \"langsmith.image\" (dict \"Values\" .Values \"Chart\" .Chart \"component\" \"deploymentDbImage\") }}\n        ports:\n        - containerPort: 5432\n        command: [\"docker-entrypoint.sh\"]\n        args:\n          - postgres\n          - -c\n          - max_connections=${max_connections}\n        env:\n        - name: PGDATA\n          value: /var/lib/postgresql/data/pgdata\n        volumeMounts:\n        - name: postgres-data\n          mountPath: /var/lib/postgresql/data\n      enableServiceLinks: false\n  volumeClaimTemplates:\n  - metadata:\n      name: postgres-data\n    spec:\n      accessModes: [\"ReadWriteOnce\"]\n      resources:\n        requests:\n          storage: \"${storage_gi}Gi\"\n"` |  |
| operator.templates.deployment | string | `"apiVersion: apps/v1\nkind: Deployment\nmetadata:\n  name: ${name}\n  namespace: ${namespace}\nspec:\n  replicas: ${replicas}\n  revisionHistoryLimit: 10\n  selector:\n    matchLabels:\n      app: ${name}\n  template:\n    metadata:\n      labels:\n        app: ${name}\n    spec:\n      enableServiceLinks: false\n      {{- with .Values.images.imagePullSecrets }}\n      imagePullSecrets:\n        {{- toYaml . | nindent 8 }}\n      {{- end }}\n      containers:\n      - name: api-server\n        image: ${image}\n        ports:\n        - name: api-server\n          containerPort: 8000\n          protocol: TCP\n        livenessProbe:\n          httpGet:\n            path: /ok\n            port: 8000\n          periodSeconds: 15\n          timeoutSeconds: 5\n          failureThreshold: 6\n        readinessProbe:\n          httpGet:\n            path: /ok\n            port: 8000\n          periodSeconds: 15\n          timeoutSeconds: 5\n          failureThreshold: 6\n"` |  |
| operator.templates.redis | string | `"apiVersion: apps/v1\nkind: Deployment\nmetadata:\n  name: ${service_name}\n  namespace: ${namespace}\nspec:\n  replicas: 1\n  selector:\n    matchLabels:\n      app: ${service_name}\n  template:\n    metadata:\n      labels:\n        app: ${service_name}\n    spec:\n      enableServiceLinks: false\n      {{- with .Values.images.imagePullSecrets }}\n      imagePullSecrets:\n        {{- toYaml . | nindent 8 }}\n      {{- end }}\n      containers:\n      - name: redis\n        image: {{ include \"langsmith.image\" (dict \"Values\" .Values \"Chart\" .Chart \"component\" \"deploymentRedisImage\") }}\n        ports:\n        - containerPort: 6379\n          name: redis\n        livenessProbe:\n          exec:\n            command:\n            - redis-cli\n            - ping\n          initialDelaySeconds: 30\n          periodSeconds: 10\n        readinessProbe:\n          tcpSocket:\n            port: 6379\n          initialDelaySeconds: 10\n          periodSeconds: 5\n"` |  |
| operator.templates.service | string | `"apiVersion: v1\nkind: Service\nmetadata:\n  name: ${name}\n  namespace: ${namespace}\nspec:\n  type: ClusterIP\n  selector:\n    app: ${name}\n  ports:\n  - name: api-server\n    protocol: TCP\n    port: 8000\n    targetPort: 8000\n"` |  |
| operator.watchNamespaces | string | `""` | Comma-separated namespaces where the operator manages deployments, such as `"langsmith"` or `"langsmith,agents"`. Leave out spaces. Empty means the chart's namespace. The operator also manages the namespaces in `config.deployment.namespaces`. The chart grants it a Role in each of these namespaces and no cluster-wide access. See the Deployments operator scope section. |

## Platform Backend

| Key | Type | Default | Description |
|-----|------|---------|-------------|
| platformBackend.autoscaling.hpa.additionalMetrics | list | `[]` |  |
| platformBackend.autoscaling.hpa.enabled | bool | `false` |  |
| platformBackend.autoscaling.hpa.maxReplicas | int | `10` |  |
| platformBackend.autoscaling.hpa.minReplicas | int | `3` |  |
| platformBackend.autoscaling.hpa.targetCPUUtilizationPercentage | int | `50` |  |
| platformBackend.autoscaling.hpa.targetMemoryUtilizationPercentage | int | `80` |  |
| platformBackend.autoscaling.keda.annotations | object | `{}` |  |
| platformBackend.autoscaling.keda.cooldownPeriod | int | `300` |  |
| platformBackend.autoscaling.keda.enabled | bool | `false` |  |
| platformBackend.autoscaling.keda.initialCooldownPeriod | int | `0` |  |
| platformBackend.autoscaling.keda.labels | object | `{}` |  |
| platformBackend.autoscaling.keda.maxReplicaCount | int | `10` |  |
| platformBackend.autoscaling.keda.minReplicaCount | int | `3` |  |
| platformBackend.autoscaling.keda.pollingInterval | int | `30` |  |
| platformBackend.autoscaling.keda.scaleDownPolicy.periodSeconds | int | `300` |  |
| platformBackend.autoscaling.keda.scaleDownPolicy.value | int | `100` |  |
| platformBackend.autoscaling.keda.scaleDownStabilizationWindowSeconds | int | `1800` |  |
| platformBackend.autoscaling.keda.scaleUpPolicy.periodSeconds | int | `15` |  |
| platformBackend.autoscaling.keda.scaleUpPolicy.value | int | `100` |  |
| platformBackend.autoscaling.keda.targetCPUUtilizationPercentage | int | `50` |  |
| platformBackend.autoscaling.keda.targetMemoryUtilizationPercentage | int | `80` |  |
| platformBackend.containerPort | int | `1986` |  |
| platformBackend.deployment.affinity | object | `{}` |  |
| platformBackend.deployment.annotations | object | `{}` |  |
| platformBackend.deployment.command[0] | string | `"smith_go_entrypoint.sh"` |  |
| platformBackend.deployment.extraContainerConfig | object | `{}` |  |
| platformBackend.deployment.extraEnv | list | `[]` |  |
| platformBackend.deployment.initContainers | list | `[]` |  |
| platformBackend.deployment.labels | object | `{}` |  |
| platformBackend.deployment.lifecycle.preStop.exec.command[0] | string | `"sleep"` |  |
| platformBackend.deployment.lifecycle.preStop.exec.command[1] | string | `"10"` |  |
| platformBackend.deployment.livenessProbe.failureThreshold | int | `6` |  |
| platformBackend.deployment.livenessProbe.httpGet.path | string | `"/ok"` |  |
| platformBackend.deployment.livenessProbe.httpGet.port | int | `1986` |  |
| platformBackend.deployment.livenessProbe.periodSeconds | int | `10` |  |
| platformBackend.deployment.livenessProbe.timeoutSeconds | int | `1` |  |
| platformBackend.deployment.nodeSelector | object | `{}` |  |
| platformBackend.deployment.podSecurityContext | object | `{}` |  |
| platformBackend.deployment.priorityClassName | string | `""` |  |
| platformBackend.deployment.readinessProbe.failureThreshold | int | `6` |  |
| platformBackend.deployment.readinessProbe.httpGet.path | string | `"/ok"` |  |
| platformBackend.deployment.readinessProbe.httpGet.port | int | `1986` |  |
| platformBackend.deployment.readinessProbe.periodSeconds | int | `10` |  |
| platformBackend.deployment.readinessProbe.timeoutSeconds | int | `1` |  |
| platformBackend.deployment.replicas | int | `3` |  |
| platformBackend.deployment.resources.limits.cpu | string | `"2000m"` |  |
| platformBackend.deployment.resources.limits.memory | string | `"4Gi"` |  |
| platformBackend.deployment.resources.requests.cpu | string | `"1000m"` |  |
| platformBackend.deployment.resources.requests.memory | string | `"2Gi"` |  |
| platformBackend.deployment.securityContext | object | `{}` |  |
| platformBackend.deployment.sidecars | list | `[]` |  |
| platformBackend.deployment.startupProbe.failureThreshold | int | `6` |  |
| platformBackend.deployment.startupProbe.httpGet.path | string | `"/ok"` |  |
| platformBackend.deployment.startupProbe.httpGet.port | int | `1986` |  |
| platformBackend.deployment.startupProbe.periodSeconds | int | `10` |  |
| platformBackend.deployment.startupProbe.timeoutSeconds | int | `1` |  |
| platformBackend.deployment.terminationGracePeriodSeconds | int | `60` |  |
| platformBackend.deployment.tolerations | list | `[]` |  |
| platformBackend.deployment.topologySpreadConstraints | list | `[]` |  |
| platformBackend.deployment.volumeMounts | list | `[]` |  |
| platformBackend.deployment.volumes | list | `[]` |  |
| platformBackend.existingConfigMapName | string | `""` |  |
| platformBackend.name | string | `"platform-backend"` |  |
| platformBackend.pdb.annotations | object | `{}` |  |
| platformBackend.pdb.enabled | bool | `false` |  |
| platformBackend.pdb.labels | object | `{}` |  |
| platformBackend.pdb.minAvailable | int | `1` |  |
| platformBackend.rbac.annotations | object | `{}` |  |
| platformBackend.rbac.create | bool | `true` | Create the RBAC that lets platform-backend check pod tokens: a ClusterRole and ClusterRoleBinding to create TokenReviews and read the cluster's service account keys, and a Role and RoleBinding to read pods, ReplicaSets and Deployments in the release namespace. Used with `fleet.agentAccessToken.enabled` or `config.deployment.podIdentityEnabled`. Set to false to grant that access yourself. |
| platformBackend.rbac.labels | object | `{}` |  |
| platformBackend.rollout | object | `{"enabled":false,"strategy":{"canary":{"steps":[{"setWeight":100}]}}}` | ArgoCD Rollouts configuration. If enabled, will create a Rollout resource instead of a Deployment. See https://argo-rollouts.readthedocs.io/ |
| platformBackend.rollout.strategy | object | `{"canary":{"steps":[{"setWeight":100}]}}` | Rollout strategy configuration. See https://argo-rollouts.readthedocs.io/en/stable/features/specification/ |
| platformBackend.service.annotations | object | `{}` |  |
| platformBackend.service.labels | object | `{}` |  |
| platformBackend.service.loadBalancerIP | string | `""` |  |
| platformBackend.service.loadBalancerSourceRanges | list | `[]` |  |
| platformBackend.service.port | int | `1986` |  |
| platformBackend.service.type | string | `"ClusterIP"` |  |
| platformBackend.serviceAccount.annotations | object | `{}` |  |
| platformBackend.serviceAccount.automountServiceAccountToken | bool | `true` |  |
| platformBackend.serviceAccount.create | bool | `true` |  |
| platformBackend.serviceAccount.labels | object | `{}` |  |
| platformBackend.serviceAccount.name | string | `""` |  |
| platformBackend.walBatching.dir | string | `"/var/lib/smith-wal"` | WAL volume mount path. |
| platformBackend.walBatching.drainTimeoutSec | int | `180` | Time in seconds allowed for WAL drain after HTTP stops. |
| platformBackend.walBatching.enabled | bool | `false` | Enable disk-backed WAL batching for selected tenants. Requires a prepared WAL worker and SmithDB-only ingestion. |
| platformBackend.walBatching.enabledTenants | list | `[]` | Tenant IDs to canary. ["*"] includes all tenants. |
| platformBackend.walBatching.fsyncIntervalMs | string | `nil` | WAL fsync interval in milliseconds. Null keeps the application default (5). |
| platformBackend.walBatching.maxBatchAgeMs | int | `500` | Maximum age in milliseconds for an open batch before sealing it. Does not bound unuploaded backlog age. |
| platformBackend.walBatching.maxBatchMB | int | `64` | Target batch size in MiB. |
| platformBackend.walBatching.maxDiskGB | int | `10` | WAL disk budget in GiB. Above this, the app refuses additional WAL writes. |
| platformBackend.walBatching.preStopBudgetSec | int | `10` | Time in seconds budgeted for platformBackend.deployment.lifecycle.preStop. Increase for longer custom hooks. |
| platformBackend.walBatching.terminationGracePeriodSeconds | int | `330` | Minimum pod grace period in seconds while WAL is enabled; never lowers deployment.terminationGracePeriodSeconds or the computed drain budget. |
| platformBackend.walBatching.tmpBatchPrefix | string | `"ttl_1d/wal-batches"` | Object prefix for sealed WAL batches. Configure bucket lifecycle for this prefix. |
| platformBackend.walBatching.volume.logsBufferGB | int | `2` | Space in GiB for logs and the writable layer, added to the default emptyDir size when setting ephemeral-storage resources. |
| platformBackend.walBatching.volume.override | object | `{}` | Replace the default emptyDir with a Kubernetes volume source. Use separate storage per WAL pod, never a shared directory. |
| platformBackend.walBatching.volume.sizeLimitBufferGB | int | `2` | Space in GiB above the WAL disk budget in the default emptyDir. |

## Playground

| Key | Type | Default | Description |
|-----|------|---------|-------------|
| playground.autoscaling.hpa.additionalMetrics | list | `[]` |  |
| playground.autoscaling.hpa.enabled | bool | `false` |  |
| playground.autoscaling.hpa.maxReplicas | int | `5` |  |
| playground.autoscaling.hpa.minReplicas | int | `1` |  |
| playground.autoscaling.hpa.targetCPUUtilizationPercentage | int | `50` |  |
| playground.autoscaling.hpa.targetMemoryUtilizationPercentage | int | `80` |  |
| playground.autoscaling.keda.annotations | object | `{}` |  |
| playground.autoscaling.keda.cooldownPeriod | int | `300` |  |
| playground.autoscaling.keda.enabled | bool | `false` |  |
| playground.autoscaling.keda.initialCooldownPeriod | int | `0` |  |
| playground.autoscaling.keda.labels | object | `{}` |  |
| playground.autoscaling.keda.maxReplicaCount | int | `5` |  |
| playground.autoscaling.keda.minReplicaCount | int | `1` |  |
| playground.autoscaling.keda.pollingInterval | int | `30` |  |
| playground.autoscaling.keda.scaleDownPolicy.periodSeconds | int | `300` |  |
| playground.autoscaling.keda.scaleDownPolicy.value | int | `100` |  |
| playground.autoscaling.keda.scaleDownStabilizationWindowSeconds | int | `1800` |  |
| playground.autoscaling.keda.scaleUpPolicy.periodSeconds | int | `15` |  |
| playground.autoscaling.keda.scaleUpPolicy.value | int | `100` |  |
| playground.autoscaling.keda.targetCPUUtilizationPercentage | int | `50` |  |
| playground.autoscaling.keda.targetMemoryUtilizationPercentage | int | `80` |  |
| playground.containerPort | int | `1988` |  |
| playground.deployment.affinity | object | `{}` |  |
| playground.deployment.annotations | object | `{}` |  |
| playground.deployment.command[0] | string | `"smith_playground_entrypoint.sh"` |  |
| playground.deployment.extraContainerConfig | object | `{}` |  |
| playground.deployment.extraEnv | list | `[]` |  |
| playground.deployment.initContainers | list | `[]` |  |
| playground.deployment.labels | object | `{}` |  |
| playground.deployment.lifecycle | object | `{}` |  |
| playground.deployment.livenessProbe.failureThreshold | int | `6` |  |
| playground.deployment.livenessProbe.httpGet.path | string | `"/ok"` |  |
| playground.deployment.livenessProbe.httpGet.port | int | `1988` |  |
| playground.deployment.livenessProbe.periodSeconds | int | `10` |  |
| playground.deployment.livenessProbe.timeoutSeconds | int | `1` |  |
| playground.deployment.nodeSelector | object | `{}` |  |
| playground.deployment.podSecurityContext | object | `{}` |  |
| playground.deployment.priorityClassName | string | `""` |  |
| playground.deployment.readinessProbe.failureThreshold | int | `6` |  |
| playground.deployment.readinessProbe.httpGet.path | string | `"/ok"` |  |
| playground.deployment.readinessProbe.httpGet.port | int | `1988` |  |
| playground.deployment.readinessProbe.periodSeconds | int | `10` |  |
| playground.deployment.readinessProbe.timeoutSeconds | int | `1` |  |
| playground.deployment.replicas | int | `1` |  |
| playground.deployment.resources.limits.cpu | string | `"1000m"` |  |
| playground.deployment.resources.limits.memory | string | `"8Gi"` |  |
| playground.deployment.resources.requests.cpu | string | `"500m"` |  |
| playground.deployment.resources.requests.memory | string | `"1Gi"` |  |
| playground.deployment.securityContext | object | `{}` |  |
| playground.deployment.sidecars | list | `[]` |  |
| playground.deployment.startupProbe.failureThreshold | int | `6` |  |
| playground.deployment.startupProbe.httpGet.path | string | `"/ok"` |  |
| playground.deployment.startupProbe.httpGet.port | int | `1988` |  |
| playground.deployment.startupProbe.periodSeconds | int | `10` |  |
| playground.deployment.startupProbe.timeoutSeconds | int | `1` |  |
| playground.deployment.terminationGracePeriodSeconds | int | `30` |  |
| playground.deployment.tolerations | list | `[]` |  |
| playground.deployment.topologySpreadConstraints | list | `[]` |  |
| playground.deployment.volumeMounts | list | `[]` |  |
| playground.deployment.volumes | list | `[]` |  |
| playground.name | string | `"playground"` |  |
| playground.pdb.annotations | object | `{}` |  |
| playground.pdb.enabled | bool | `false` |  |
| playground.pdb.labels | object | `{}` |  |
| playground.pdb.minAvailable | int | `1` |  |
| playground.rollout | object | `{"enabled":false,"strategy":{"canary":{"steps":[{"setWeight":100}]}}}` | ArgoCD Rollouts configuration. If enabled, will create a Rollout resource instead of a Deployment. See https://argo-rollouts.readthedocs.io/ |
| playground.rollout.strategy | object | `{"canary":{"steps":[{"setWeight":100}]}}` | Rollout strategy configuration. See https://argo-rollouts.readthedocs.io/en/stable/features/specification/ |
| playground.service.annotations | object | `{}` |  |
| playground.service.labels | object | `{}` |  |
| playground.service.loadBalancerIP | string | `""` |  |
| playground.service.loadBalancerSourceRanges | list | `[]` |  |
| playground.service.port | int | `1988` |  |
| playground.service.type | string | `"ClusterIP"` |  |
| playground.serviceAccount.annotations | object | `{}` |  |
| playground.serviceAccount.automountServiceAccountToken | bool | `true` |  |
| playground.serviceAccount.create | bool | `true` |  |
| playground.serviceAccount.labels | object | `{}` |  |
| playground.serviceAccount.name | string | `""` |  |

## Postgres

| Key | Type | Default | Description |
|-----|------|---------|-------------|
| postgres.containerPort | int | `5432` |  |
| postgres.disableSecretCreation | bool | `false` |  |
| postgres.external.clientCert.certSecretKey | string | `"tls.crt"` |  |
| postgres.external.clientCert.keySecretKey | string | `"tls.key"` |  |
| postgres.external.clientCert.secretName | string | `""` |  |
| postgres.external.connectionUrl | string | `""` |  |
| postgres.external.connectionUrlSecretKey | string | `"connection_url"` |  |
| postgres.external.customTls | bool | `false` |  |
| postgres.external.database | string | `"postgres"` |  |
| postgres.external.enabled | bool | `false` |  |
| postgres.external.existingSecretName | string | `""` |  |
| postgres.external.host | string | `""` |  |
| postgres.external.iamAuthProvider | string | `""` |  |
| postgres.external.password | string | `"postgres"` |  |
| postgres.external.port | string | `"5432"` |  |
| postgres.external.schema | string | `"public"` |  |
| postgres.external.user | string | `"postgres"` |  |
| postgres.name | string | `"postgres"` |  |
| postgres.pdb.annotations | object | `{}` |  |
| postgres.pdb.enabled | bool | `false` |  |
| postgres.pdb.labels | object | `{}` |  |
| postgres.pdb.minAvailable | int | `1` |  |
| postgres.service.annotations | object | `{}` |  |
| postgres.service.labels | object | `{}` |  |
| postgres.service.loadBalancerIP | string | `""` |  |
| postgres.service.loadBalancerSourceRanges | list | `[]` |  |
| postgres.service.port | int | `5432` |  |
| postgres.service.type | string | `"ClusterIP"` |  |
| postgres.serviceAccount.annotations | object | `{}` |  |
| postgres.serviceAccount.automountServiceAccountToken | bool | `true` |  |
| postgres.serviceAccount.create | bool | `true` |  |
| postgres.serviceAccount.labels | object | `{}` |  |
| postgres.serviceAccount.name | string | `""` |  |
| postgres.statefulSet.affinity | object | `{}` |  |
| postgres.statefulSet.annotations | object | `{}` |  |
| postgres.statefulSet.command | list | `[]` |  |
| postgres.statefulSet.extraContainerConfig | object | `{}` |  |
| postgres.statefulSet.extraEnv | list | `[]` |  |
| postgres.statefulSet.initContainers | list | `[]` |  |
| postgres.statefulSet.labels | object | `{}` |  |
| postgres.statefulSet.lifecycle | object | `{}` |  |
| postgres.statefulSet.livenessProbe.exec.command[0] | string | `"/bin/sh"` |  |
| postgres.statefulSet.livenessProbe.exec.command[1] | string | `"-c"` |  |
| postgres.statefulSet.livenessProbe.exec.command[2] | string | `"exec pg_isready -d postgres -U postgres"` |  |
| postgres.statefulSet.livenessProbe.failureThreshold | int | `6` |  |
| postgres.statefulSet.livenessProbe.periodSeconds | int | `10` |  |
| postgres.statefulSet.livenessProbe.timeoutSeconds | int | `1` |  |
| postgres.statefulSet.nodeSelector | object | `{}` |  |
| postgres.statefulSet.persistence.enabled | bool | `true` |  |
| postgres.statefulSet.persistence.size | string | `"8Gi"` |  |
| postgres.statefulSet.persistence.storageClassName | string | `""` |  |
| postgres.statefulSet.persistence.volumeSnapshot.deletionPolicy | string | `"Retain"` |  |
| postgres.statefulSet.persistence.volumeSnapshot.driver | string | `""` |  |
| postgres.statefulSet.persistence.volumeSnapshot.snapshotHandle | string | `""` | CSI snapshot handle. Restores a new in-chart Postgres volume from it. |
| postgres.statefulSet.persistentVolumeClaimRetentionPolicy | object | `{}` |  |
| postgres.statefulSet.podSecurityContext | object | `{}` |  |
| postgres.statefulSet.priorityClassName | string | `""` | Optional priority class for the in-chart PostgreSQL pod. |
| postgres.statefulSet.readinessProbe.exec.command[0] | string | `"/bin/sh"` |  |
| postgres.statefulSet.readinessProbe.exec.command[1] | string | `"-c"` |  |
| postgres.statefulSet.readinessProbe.exec.command[2] | string | `"exec pg_isready -d postgres -U postgres"` |  |
| postgres.statefulSet.readinessProbe.failureThreshold | int | `6` |  |
| postgres.statefulSet.readinessProbe.periodSeconds | int | `10` |  |
| postgres.statefulSet.readinessProbe.timeoutSeconds | int | `1` |  |
| postgres.statefulSet.resources.limits.cpu | string | `"4000m"` |  |
| postgres.statefulSet.resources.limits.memory | string | `"16Gi"` |  |
| postgres.statefulSet.resources.requests.cpu | string | `"2000m"` |  |
| postgres.statefulSet.resources.requests.memory | string | `"8Gi"` |  |
| postgres.statefulSet.securityContext | object | `{}` |  |
| postgres.statefulSet.sidecars | list | `[]` |  |
| postgres.statefulSet.startupProbe.exec.command[0] | string | `"/bin/sh"` |  |
| postgres.statefulSet.startupProbe.exec.command[1] | string | `"-c"` |  |
| postgres.statefulSet.startupProbe.exec.command[2] | string | `"exec pg_isready -d postgres -U postgres"` |  |
| postgres.statefulSet.startupProbe.failureThreshold | int | `6` |  |
| postgres.statefulSet.startupProbe.periodSeconds | int | `10` |  |
| postgres.statefulSet.startupProbe.timeoutSeconds | int | `1` |  |
| postgres.statefulSet.terminationGracePeriodSeconds | int | `30` |  |
| postgres.statefulSet.tolerations | list | `[]` |  |
| postgres.statefulSet.topologySpreadConstraints | list | `[]` |  |
| postgres.statefulSet.updateStrategy | object | `{}` | Optional StatefulSet update strategy for the in-chart PostgreSQL instance. Leave unset to keep the Kubernetes default RollingUpdate behavior. |
| postgres.statefulSet.volumeMounts | list | `[]` |  |
| postgres.statefulSet.volumes | list | `[]` |  |

## Queue

| Key | Type | Default | Description |
|-----|------|---------|-------------|
| queue.autoscaling.hpa.enabled | bool | `false` |  |
| queue.autoscaling.hpa.maxReplicas | int | `10` |  |
| queue.autoscaling.hpa.minReplicas | int | `1` |  |
| queue.autoscaling.hpa.targetCPUUtilizationPercentage | int | `50` |  |
| queue.autoscaling.hpa.targetMemoryUtilizationPercentage | int | `80` |  |
| queue.autoscaling.keda.annotations | object | `{}` |  |
| queue.autoscaling.keda.cooldownPeriod | int | `300` |  |
| queue.autoscaling.keda.enabled | bool | `false` |  |
| queue.autoscaling.keda.fallback.failureThreshold | int | `3` |  |
| queue.autoscaling.keda.fallback.replicas | int | `3` |  |
| queue.autoscaling.keda.initialCooldownPeriod | int | `0` |  |
| queue.autoscaling.keda.labels | object | `{}` |  |
| queue.autoscaling.keda.maxReplicaCount | int | `10` |  |
| queue.autoscaling.keda.minReplicaCount | int | `1` |  |
| queue.autoscaling.keda.pollingInterval | int | `30` |  |
| queue.autoscaling.keda.queueTargetSize | string | `"10"` |  |
| queue.autoscaling.keda.scaleDownPolicy.periodSeconds | int | `300` |  |
| queue.autoscaling.keda.scaleDownPolicy.value | int | `100` |  |
| queue.autoscaling.keda.scaleDownStabilizationWindowSeconds | int | `1800` |  |
| queue.autoscaling.keda.scaleUpPolicy.periodSeconds | int | `15` |  |
| queue.autoscaling.keda.scaleUpPolicy.value | int | `100` |  |
| queue.autoscaling.keda.targetCPUUtilizationPercentage | int | `50` |  |
| queue.autoscaling.keda.targetMemoryUtilizationPercentage | int | `80` |  |
| queue.containerPort | int | `8080` |  |
| queue.deployment.affinity | object | `{}` |  |
| queue.deployment.annotations | object | `{}` |  |
| queue.deployment.command[0] | string | `"./queue_entrypoint.sh"` |  |
| queue.deployment.extraContainerConfig | object | `{}` |  |
| queue.deployment.extraEnv | list | `[]` |  |
| queue.deployment.initContainers | list | `[]` |  |
| queue.deployment.labels | object | `{}` |  |
| queue.deployment.lifecycle | object | `{}` |  |
| queue.deployment.livenessProbe.exec.command[0] | string | `"saq"` |  |
| queue.deployment.livenessProbe.exec.command[1] | string | `"app.workers.queues.single_queue_worker.settings"` |  |
| queue.deployment.livenessProbe.exec.command[2] | string | `"--check"` |  |
| queue.deployment.livenessProbe.failureThreshold | int | `6` |  |
| queue.deployment.livenessProbe.periodSeconds | int | `60` |  |
| queue.deployment.livenessProbe.timeoutSeconds | int | `60` |  |
| queue.deployment.nodeSelector | object | `{}` |  |
| queue.deployment.podSecurityContext | object | `{}` |  |
| queue.deployment.priorityClassName | string | `""` |  |
| queue.deployment.readinessProbe.failureThreshold | int | `6` |  |
| queue.deployment.readinessProbe.httpGet.path | string | `"/health"` |  |
| queue.deployment.readinessProbe.httpGet.port | int | `8080` |  |
| queue.deployment.readinessProbe.periodSeconds | int | `10` |  |
| queue.deployment.readinessProbe.timeoutSeconds | int | `10` |  |
| queue.deployment.redisMaxConnections | int | `250` | Maximum Redis connections per pod. Keep replicas x this value below your Redis maxclients. |
| queue.deployment.replicas | int | `1` |  |
| queue.deployment.resources.limits.cpu | string | `"2000m"` |  |
| queue.deployment.resources.limits.memory | string | `"4Gi"` |  |
| queue.deployment.resources.requests.cpu | string | `"1000m"` |  |
| queue.deployment.resources.requests.memory | string | `"2Gi"` |  |
| queue.deployment.securityContext | object | `{}` |  |
| queue.deployment.sidecars | list | `[]` |  |
| queue.deployment.startupProbe.failureThreshold | int | `6` |  |
| queue.deployment.startupProbe.httpGet.path | string | `"/health"` |  |
| queue.deployment.startupProbe.httpGet.port | int | `8080` |  |
| queue.deployment.startupProbe.periodSeconds | int | `10` |  |
| queue.deployment.startupProbe.timeoutSeconds | int | `10` |  |
| queue.deployment.terminationGracePeriodSeconds | int | `30` |  |
| queue.deployment.tolerations | list | `[]` |  |
| queue.deployment.topologySpreadConstraints | list | `[]` |  |
| queue.deployment.volumeMounts | list | `[]` |  |
| queue.deployment.volumes | list | `[]` |  |
| queue.instanceHealth.persistence.enabled | bool | `false` | Enable a shared volume for queue instance health snapshots. Requires ReadWriteMany storage with file locking. |
| queue.instanceHealth.persistence.existingClaim | string | `""` | Reuse a ReadWriteMany claim in the queue namespace instead of creating one. |
| queue.instanceHealth.persistence.size | string | `"1Gi"` | Requested capacity for the generated claim. Does not change the snapshot file size limit. |
| queue.instanceHealth.persistence.storageClassName | string | `""` | Storage class for the generated claim. Empty uses the cluster default, which must support ReadWriteMany. |
| queue.name | string | `"queue"` |  |
| queue.pdb.annotations | object | `{}` |  |
| queue.pdb.enabled | bool | `false` |  |
| queue.pdb.labels | object | `{}` |  |
| queue.pdb.minAvailable | int | `1` |  |
| queue.rollout | object | `{"enabled":false,"strategy":{"canary":{"steps":[{"setWeight":100}]}}}` | ArgoCD Rollouts configuration. If enabled, will create a Rollout resource instead of a Deployment. See https://argo-rollouts.readthedocs.io/ |
| queue.rollout.strategy | object | `{"canary":{"steps":[{"setWeight":100}]}}` | Rollout strategy configuration. See https://argo-rollouts.readthedocs.io/en/stable/features/specification/ |
| queue.serviceAccount.annotations | object | `{}` |  |
| queue.serviceAccount.automountServiceAccountToken | bool | `true` |  |
| queue.serviceAccount.create | bool | `true` |  |
| queue.serviceAccount.labels | object | `{}` |  |
| queue.serviceAccount.name | string | `""` |  |

## Redis

| Key | Type | Default | Description |
|-----|------|---------|-------------|
| redis.containerPort | int | `6379` |  |
| redis.disableSecretCreation | bool | `false` |  |
| redis.external.clientCert.certSecretKey | string | `"tls.crt"` |  |
| redis.external.clientCert.keySecretKey | string | `"tls.key"` |  |
| redis.external.clientCert.secretName | string | `""` |  |
| redis.external.cluster.enabled | bool | `false` |  |
| redis.external.cluster.nodeUris | list | `[]` | Deprecated in v0.18, supported through v0.19: use `redis.external.connectionUrl`. Node URIs take precedence over the connection URL when set. Format: '["redis://host:port", "redis://host:port", "redis://host:port"]' |
| redis.external.cluster.nodeUrisSecretKey | string | `"redis_cluster_node_uris"` | Deprecated in v0.18, supported through v0.19: use `redis.external.connectionUrlSecretKey`. |
| redis.external.cluster.password | string | `""` | Deprecated in v0.18, supported through v0.19: put the password in `redis.external.connectionUrl`. |
| redis.external.cluster.passwordSecretKey | string | `"redis_cluster_password"` | Deprecated in v0.18, supported through v0.19: put the password in the URL under `redis.external.connectionUrlSecretKey`. |
| redis.external.cluster.tlsEnabled | bool | `true` | Deprecated in v0.18, supported through v0.19: applies only to `redis.external.cluster.nodeUris`. With `redis.external.connectionUrl`, TLS comes from the URL scheme (`rediss://`). |
| redis.external.clusterSafeMode | bool | `false` |  |
| redis.external.connectionUrl | string | `""` |  |
| redis.external.connectionUrlSecretKey | string | `"connection_url"` |  |
| redis.external.enabled | bool | `false` |  |
| redis.external.existingSecretName | string | `""` |  |
| redis.external.iamAuthProvider | string | `""` |  |
| redis.name | string | `"redis"` |  |
| redis.pdb.annotations | object | `{}` |  |
| redis.pdb.enabled | bool | `false` |  |
| redis.pdb.labels | object | `{}` |  |
| redis.pdb.minAvailable | int | `1` |  |
| redis.service.annotations | object | `{}` |  |
| redis.service.labels | object | `{}` |  |
| redis.service.loadBalancerIP | string | `""` |  |
| redis.service.loadBalancerSourceRanges | list | `[]` |  |
| redis.service.port | int | `6379` |  |
| redis.service.type | string | `"ClusterIP"` |  |
| redis.serviceAccount.annotations | object | `{}` |  |
| redis.serviceAccount.automountServiceAccountToken | bool | `true` |  |
| redis.serviceAccount.create | bool | `true` |  |
| redis.serviceAccount.labels | object | `{}` |  |
| redis.serviceAccount.name | string | `""` |  |
| redis.statefulSet.affinity | object | `{}` |  |
| redis.statefulSet.annotations | object | `{}` |  |
| redis.statefulSet.command | list | `[]` |  |
| redis.statefulSet.extraContainerConfig | object | `{}` |  |
| redis.statefulSet.extraEnv | list | `[]` |  |
| redis.statefulSet.initContainers | list | `[]` |  |
| redis.statefulSet.labels | object | `{}` |  |
| redis.statefulSet.lifecycle | object | `{}` |  |
| redis.statefulSet.livenessProbe.exec.command[0] | string | `"/bin/sh"` |  |
| redis.statefulSet.livenessProbe.exec.command[1] | string | `"-c"` |  |
| redis.statefulSet.livenessProbe.exec.command[2] | string | `"exec redis-cli ping"` |  |
| redis.statefulSet.livenessProbe.failureThreshold | int | `6` |  |
| redis.statefulSet.livenessProbe.periodSeconds | int | `10` |  |
| redis.statefulSet.livenessProbe.timeoutSeconds | int | `1` |  |
| redis.statefulSet.nodeSelector | object | `{}` |  |
| redis.statefulSet.persistence.enabled | bool | `true` |  |
| redis.statefulSet.persistence.size | string | `"8Gi"` |  |
| redis.statefulSet.persistence.storageClassName | string | `""` |  |
| redis.statefulSet.persistentVolumeClaimRetentionPolicy | object | `{}` |  |
| redis.statefulSet.podSecurityContext | object | `{}` |  |
| redis.statefulSet.priorityClassName | string | `""` | Optional priority class for the in-chart Redis pod. |
| redis.statefulSet.readinessProbe.exec.command[0] | string | `"/bin/sh"` |  |
| redis.statefulSet.readinessProbe.exec.command[1] | string | `"-c"` |  |
| redis.statefulSet.readinessProbe.exec.command[2] | string | `"exec redis-cli ping"` |  |
| redis.statefulSet.readinessProbe.failureThreshold | int | `6` |  |
| redis.statefulSet.readinessProbe.periodSeconds | int | `10` |  |
| redis.statefulSet.readinessProbe.timeoutSeconds | int | `1` |  |
| redis.statefulSet.resources.limits.cpu | string | `"4000m"` |  |
| redis.statefulSet.resources.limits.memory | string | `"8Gi"` |  |
| redis.statefulSet.resources.requests.cpu | string | `"2000m"` |  |
| redis.statefulSet.resources.requests.memory | string | `"4Gi"` |  |
| redis.statefulSet.securityContext | object | `{}` |  |
| redis.statefulSet.sidecars | list | `[]` |  |
| redis.statefulSet.startupProbe.exec.command[0] | string | `"/bin/sh"` |  |
| redis.statefulSet.startupProbe.exec.command[1] | string | `"-c"` |  |
| redis.statefulSet.startupProbe.exec.command[2] | string | `"exec redis-cli ping"` |  |
| redis.statefulSet.startupProbe.failureThreshold | int | `6` |  |
| redis.statefulSet.startupProbe.periodSeconds | int | `10` |  |
| redis.statefulSet.startupProbe.timeoutSeconds | int | `1` |  |
| redis.statefulSet.terminationGracePeriodSeconds | int | `30` |  |
| redis.statefulSet.tolerations | list | `[]` |  |
| redis.statefulSet.topologySpreadConstraints | list | `[]` |  |
| redis.statefulSet.updateStrategy | object | `{}` | Optional StatefulSet update strategy for the in-chart Redis instance. Leave unset to keep the Kubernetes default RollingUpdate behavior. |
| redis.statefulSet.volumeMounts | list | `[]` |  |
| redis.statefulSet.volumes | list | `[]` |  |

## Maintainers

| Name | Email | Url |
| ---- | ------ | --- |
| Ankush | <ankush@langchain.dev> |  |

----------------------------------------------
Autogenerated from chart metadata using [helm-docs](https://github.com/norwoodj/helm-docs)
