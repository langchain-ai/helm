# Signals

> Generated from `catalog/signals.py` by `generate_dashboards.py`. Edit the catalog, then regenerate.

Every row is one tile on the dashboard's Overview, one graph with its levels on its path's tab, and,
with a critical level, one alert rule in every file under `rules/`. Levels are reached at or above the
value, except where the comparison is marked below. The early level colours the dashboard and never
alerts; an alert fires once its expression has held at the critical level for the wait shown. Urgent
means runs are lost or users see errors now; non-urgent, respond within a working day. Numbered
alerts are the [recommended SmithDB alerts](https://docs.langchain.com/langsmith/self-host-smithdb-alerts).

Expressions read `{ns}` as the namespace selector: the dashboard's Namespace(s) picker, `.+` in the
rule files, the release's namespace in the chart's PrometheusRule.

## What each signal needs

| Requirement | Collected from |
|:--|:--|
| `langsmith` | LangSmith service metrics: platform-backend (1986) and ingest-queue (1989) |
| `smithdb` | SmithDB metrics from every SmithDB workload (the chart's default critical export set) |
| `kube-state-metrics` | kube-state-metrics: deployments, pods, restarts, autoscalers |
| `kubelet` | the kubelet's cAdvisor and volume statistics: container memory, CPU, PVC usage |
| `redis-exporter` | redis_exporter pointed at LangSmith's Redis, running in the LangSmith namespace |
| `postgres-exporter` | postgres_exporter pointed at SmithDB's metastore, running in the LangSmith namespace |
| `agent-server` | the LangGraph API server's metrics: each product's api-server and queue pods |
| `cert-manager` | cert-manager's controller metrics, where it issues the installation's certificates |
| `clickhouse` | ClickHouse's own metrics endpoint (the chart's ch-metrics port), where ClickHouse still runs |

## Overview

| Signal | Early | Alert | Wait | Severity | Needs | What to do |
|:--|--:|--:|:--|:--|:--|:--|
| <a id="targets-down"></a>**Metrics targets down**<br>`targets-down`, Dave Stampfli's AKS kit |  | 1 | 5m | urgent | `langsmith` | A pod's metrics endpoint stopped answering. Usually a NetworkPolicy that blocks the scraper, or a pod that restarts. Every other signal of that pod goes quiet with it. |
| <a id="metrics-missing"></a>**Components running without metrics**<br>`metrics-missing`, The bundle's 'check scraper health before reading an empty panel' |  | 1 | 10m | urgent | `kube-state-metrics` | SmithDB or platform-backend runs but no metric of it arrives: the collection settings were not applied, or the scraper cannot reach the pods. Until fixed, this dashboard cannot see them. |

## Write path

| Signal | Early | Alert | Wait | Severity | Needs | What to do |
|:--|--:|--:|:--|:--|:--|:--|
| <a id="runs-lost"></a>**Runs lost: ingestion tasks out of retries**<br>`runs-lost`, Alert 1 |  | 1 | 0m | urgent | `langsmith` | Runs are lost: writes have failed for about 2.5 hours. Read smithdb's and ingest-queue's logs. |
| <a id="redis-evictions"></a>**Runs lost: Redis evicted keys**<br>`redis-evictions`, Alert 1; a production installation, 2026-11 |  | 1 | 0m | urgent | `redis-exporter` | Redis dropped payloads before ingest-queue read them. Give Redis more memory, or ingest faster; one installation lost runs this way without an error anywhere. |
| <a id="feedback-lost"></a>**Feedback lost: tasks out of retries**<br>`feedback-lost`, Alert 2; a feedback retry loop in production, 2026-11 |  | 1 | 0m | urgent | `langsmith` | Feedback is lost. Often feedback that arrives before its run is written; read ingest-queue's logs. |
| <a id="ingest-api-errors"></a>**Ingest API errors (5xx)**<br>`ingest-api-errors`, Dave Stampfli's load test: Redis OOM-killed, every request 500 | 1 | 5 | 10m | urgent | `langsmith` | Clients cannot send traces and retry. Redis down or full is the usual cause (every request's auth lookup reads it); then platform-backend's logs. |
| <a id="ingest-api-latency"></a>**Ingest API latency, p99**<br>`ingest-api-latency`, Ben Nagengast's instance-health API latency (langchainplus#63910's routes) | 5 |  |  | shown only | `langsmith` | Accepting a trace should take well under a second; slow accepts hold SDK clients. Read Redis's latency and platform-backend's CPU. |
| <a id="redis-memory"></a>**Redis memory of maxmemory**<br>`redis-memory`, Alert 4; two production installations; Dave Stampfli's load test | 80 | 90 | 10m | urgent | `redis-exporter` | Redis holds every run's payload until its expiry (6 hours by default), so memory grows with throughput. Full, it refuses or evicts runs. Find why ingest is behind before adding memory. |
| <a id="redis-hours-to-full"></a>**Redis hours to full at the last hour's growth**<br>`redis-hours-to-full`, Dave Stampfli's Redis sizing (1.9 KB a run for 6 hours on 0.17) | 12 (below) | 3 (below) | 30m | non-urgent | `redis-exporter` | At the current growth Redis fills in this many hours. Growth flattens once the run expiry window is full; growth that does not flatten is a backlog. |
| <a id="redis-cpu"></a>**Redis CPU, of the one core it runs commands on**<br>`redis-cpu`, The bare-metal module's Redis sizing (throttled in 25% of periods at 1 CPU); Mission Control's Redis probe | 80 |  |  | shown only | `redis-exporter` | Redis runs every command on one thread; near a full core, every queue operation and auth lookup waits. Raise its CPU limit to at least 2, or ingest in larger batches. |
| <a id="redis-client-errors"></a>**LangSmith's Redis errors per second**<br>`redis-client-errors`, Datadog SmithDB tab, Redis section |  |  |  | shown only | `langsmith` | LangSmith's own view of Redis, with no exporter: timeouts and refused commands. |
| <a id="backlog-age"></a>**Oldest waiting ingestion task**<br>`backlog-age`, Alert 3; a KMS denial and a write backlog in production | 600 | 1800 | 5m | urgent | `langsmith` | Runs wait in Redis near their expiry. If ingest-queue's tasks run flat out, add replicas; if each task is slow, read SmithDB's write latency. |
| <a id="backlog-retries"></a>**Ingestion tasks waiting for a retry**<br>`backlog-retries`, Alert 3; a production installation, 2026-12 | 100 | 1000 | 30m | urgent | `langsmith` | Writes fail and are retried. Read ingest-queue's and smithdb's logs; one installation's grew from 6,112 to 16,304 behind one missing KMS permission. |
| <a id="feedback-backlog-age"></a>**Oldest waiting feedback task**<br>`feedback-backlog-age`, A feedback retry loop in production, 2026-11 | 600 | 1800 | 15m | non-urgent | `langsmith` | Feedback waits; its retries hold the worker slots runs need. Feedback before its run is the usual cause. |
| <a id="smithdb-write-failures"></a>**SmithDB writes that failed**<br>`smithdb-write-failures`, Alert 5 | 1 | 5 | 15m | urgent | `smithdb` | SmithDB cannot make data durable. Check the object store's credentials and the metastore. |
| <a id="slow-writes"></a>**SmithDB write latency, median**<br>`slow-writes`, Alert 8 | 1.6 | 2 | 15m | non-urgent | `smithdb` | A write waits for its flush: healthy is the flush interval plus about 0.2 s. Slow writes come before a backlog; check the object store's latency and the metastore. |
| <a id="object-store-latency"></a>**Object store operation time, mean**<br>`object-store-latency`, LangSmith Lite (SIZING.md, The disk) |  |  |  | shown only | `smithdb` | Each flush writes its objects one after another, so this sets how fast ingest drains. Local NVMe takes 3 to 5 ms; a cloud object store tens of milliseconds. Compare with your store's own baseline. |
| <a id="segments-not-draining"></a>**Segments waiting: rise of the low point in 30 minutes**<br>`segments-not-draining`, LangSmith Lite | 100 | 200 | 30m | non-urgent | `smithdb` | Merges are not keeping up with ingest, and every read scans the pile. Check the object store and SmithDB ingestion's CPU. |

## Read path

| Signal | Early | Alert | Wait | Severity | Needs | What to do |
|:--|--:|--:|:--|:--|:--|:--|
| <a id="api-errors"></a>**API errors users see (5xx), every service**<br>`api-errors`, Romain Priour's guidance: alert on every service's HTTP errors, 2026-03 | 1 | 5 | 10m | urgent | `langsmith` | The UI and API answer with errors. The breakdown names the service; its logs name the cause. Ingest's own errors are on the write path. |
| <a id="query-failures"></a>**SmithDB queries that failed, worst pool**<br>`query-failures`, Alert 6 | 5 | 10 | 15m | urgent | `smithdb` | Users see errors or empty pages. The breakdown names the pool; usually slow queries first: check compaction and that pool's memory. |
| <a id="slow-queries"></a>**SmithDB query latency, p95, slowest pool**<br>`slow-queries`, Alert 9 | 10 | 20 | 15m | non-urgent | `smithdb` | Pages load slowly. Usually compaction is behind; cheaper to fix early. |
| <a id="reads-refused"></a>**Reads refused for scan fanout**<br>`reads-refused`, LangSmith Lite | 1 | 50 | 10m | non-urgent | `smithdb` | A query would scan more than the partition limit: segments waiting for their merge, or one query across many projects. Ask per project; raising the limit trades refusals for memory. |
| <a id="admission-rejections"></a>**Queries rejected by a full admission queue**<br>`admission-rejections`, Datadog SmithDB tab; separate query pools in production, 2026-11 | 1 |  |  | shown only | `smithdb` | Query pods turn work away. More query replicas, or a separate stats-query pool for heavy reads. |

## Compaction

| Signal | Early | Alert | Wait | Severity | Needs | What to do |
|:--|--:|--:|:--|:--|:--|:--|
| <a id="compaction-backlog"></a>**Compaction jobs pending**<br>`compaction-backlog`, Alert 10 |  | 1000 | 2h | non-urgent | `smithdb` | Reads scan more segments each day. Add compaction workers or their CPU. A v0.18 upgrade rebuilds a lookup table and runs high for 7 to 10 days on purpose. |
| <a id="compaction-oldest-age"></a>**Oldest pending compaction job**<br>`compaction-oldest-age`, Dave Stampfli's AKS kit | 1800 | 7200 | 30m | non-urgent | `smithdb` | Jobs wait instead of running: too few workers, or workers too small for the jobs (see jobs skipped for capacity). |
| <a id="compaction-stopped"></a>**Compaction stopped: jobs waiting, none running**<br>`compaction-stopped`, Alert 11 |  | 1 | 30m | non-urgent | `smithdb` | Compaction makes no progress. Read the compaction workers' logs. |
| <a id="compaction-failures"></a>**Compaction jobs that failed, worst kind**<br>`compaction-failures`, Alert 11; a production installation, 2026-12 | 20 | 50 | 0m | non-urgent | `smithdb` | One kind of job fails again and again, often too large for a worker's memory. |
| <a id="compaction-workers-saturated"></a>**Compaction worker capacity in use**<br>`compaction-workers-saturated`, Dave Stampfli's AKS kit | 80 | 90 | 15m | non-urgent | `smithdb` | Workers are full; jobs queue behind them. Add workers before the backlog grows. |
| <a id="compaction-skipped-capacity"></a>**Jobs skipped: larger than a worker's free capacity**<br>`compaction-skipped-capacity`, Dave Stampfli's AKS kit | 1 |  |  | shown only | `smithdb` | A job did not fit on any worker. Repeated skips mean workers too small for the data: raise their memory, not their count. |

## Stores

| Signal | Early | Alert | Wait | Severity | Needs | What to do |
|:--|--:|--:|:--|:--|:--|:--|
| <a id="clickhouse-parts"></a>**ClickHouse parts in the busiest partition**<br>`clickhouse-parts`, Mission Control's ClickHouse probe (parts_to_throw_insert at 300) | 200 | 300 | 5m | urgent | `clickhouse` | At 300 parts in one partition ClickHouse refuses inserts and ingest stops. Merges are behind: check its disk and CPU. Only installations still writing to ClickHouse. |
| <a id="metastore-connections"></a>**Metastore connections of max_connections**<br>`metastore-connections`, Alert 7 | 80 | 90 | 5m | urgent | `postgres-exporter` | At the limit, writes fail. Raise max_connections, or run fewer SmithDB pods. |
| <a id="metastore-cpu"></a>**In-cluster Postgres CPU of its limit**<br>`metastore-cpu`, Alert 7; LangSmith Lite | 60 | 80 | 15m | urgent | `kubelet`, `kube-state-metrics` | A slow metastore slows ingestion, queries and compaction at once. A managed database reports this in its cloud's metrics instead. |
| <a id="volume-used"></a>**Fullest persistent volume**<br>`volume-used`, Alert 7 (storage); LangSmith Lite's data disk | 80 | 90 | 10m | urgent | `kubelet` | An in-cluster store (Postgres, Redis, ClickHouse) outgrew its volume. Grow the volume or shorten retention before it fills. Volumes on a node's own disk report nothing here; watch that disk. |
| <a id="object-store-errors"></a>**Object store operations that failed**<br>`object-store-errors`, A KMS denial in production; Dave Stampfli's AKS kit | 1 | 5 | 15m | non-urgent | `smithdb` | SmithDB's reads or writes to the bucket fail: credentials, a KMS key policy, or throttling. |

## Agents

| Signal | Early | Alert | Wait | Severity | Needs | What to do |
|:--|--:|--:|:--|:--|:--|:--|
| <a id="agent-run-wait"></a>**Agent runs waiting to start, p95**<br>`agent-run-wait`, The LangGraph API server's run queue alert at 300 s (langgraph_api/metrics_otlp.py) | 60 | 300 | 10m | non-urgent | `agent-server` | A run waits for a free worker before it starts: users wait for a Chat answer or an Insights report. Add queue replicas, or find the runs that hold workers. |
| <a id="agent-workers-busy"></a>**Agent workers busy, fullest product**<br>`agent-workers-busy`, The Deployments page's worker metrics | 90 |  |  | shown only | `agent-server` | Every worker is running a run; the next one waits. Add queue replicas for that product. |
| <a id="agent-api-errors"></a>**Agent API errors (5xx)**<br>`agent-api-errors`, The Deployments page's HTTP metrics | 1 | 5 | 10m | non-urgent | `agent-server` | Chat, Insights or Fleet answer with errors. The breakdown names the product; its api-server's logs name the cause, often its own Postgres or Redis. |
| <a id="agent-db-errors"></a>**Agent database pool errors in 15 minutes**<br>`agent-db-errors`, The Deployments page's pool metrics | 1 |  |  | shown only | `agent-server` | A product's api-server could not get a Postgres connection. Its own Postgres is down or full. |

## Egress

| Signal | Early | Alert | Wait | Severity | Needs | What to do |
|:--|--:|--:|:--|:--|:--|:--|
| <a id="licence-check-failing"></a>**LangSmith cannot start: platform-backend exits on its licence check**<br>`licence-check-failing`, A lab install whose key expired, 2026-12-10; a licence that expired in production, 2026-11 |  | 1 | 5m | urgent | `kube-state-metrics` | platform-backend verifies the licence with beacon.langchain.com at start and exits if it cannot; backend, ingest and every product fail behind it. kubectl logs --previous on platform-backend names the cause: an expired key (HTTP 403 from beacon) needs a new one in the config Secret; an unreachable beacon needs the proxy, the firewall, or TLS inspection fixed. |
| <a id="usage-reports-failing"></a>**Usage reports to LangChain that failed, last hour**<br>`usage-reports-failing`, A licence that expired in production, 2026-11; a TLS-inspecting proxy, 2026-11 | 1 |  |  | shown only | `langsmith` | The cluster cannot reach beacon.langchain.com. The licence check takes the same route, and when it fails platform-backend and ingest-queue exit. Check the proxy, the firewall, and TLS inspection, which broke the licence check at two customers whose proxy re-signed beacon's certificate. |
| <a id="engine-licence-rejected"></a>**Engine usage refused by the licence, last hour**<br>`engine-licence-rejected`, Engine's usage reporter (smith-go engine/usage) | 1 |  |  | shown only | `langsmith` | LangChain refused Engine's usage for this licence: Engine is not in it, or the key is wrong. |
| <a id="tool-call-errors"></a>**Tool server calls that failed (5xx)**<br>`tool-call-errors`, The tool gateway's own metrics (smith-go managedtools) | 5 |  |  | shown only | `langsmith` | MCP servers that agents call through LangSmith's tool gateway fail. The breakdown names the server; it is usually the server or its credentials, not LangSmith. |
| <a id="certificate-expiry"></a>**Days until the nearest certificate expires**<br>`certificate-expiry`, cert-manager's renewal window | 14 (below) | 7 (below) | 1h | non-urgent | `cert-manager` | The UI, the API and sandbox callbacks stop at expiry. cert-manager renews 30 days ahead by default, so under 14 days means renewal is failing: read the Certificate's events. |

## Resources

| Signal | Early | Alert | Wait | Severity | Needs | What to do |
|:--|--:|--:|:--|:--|:--|:--|
| <a id="no-pods"></a>**Deployments with no available pod**<br>`no-pods`, Alert 12; LangSmith Lite (every deployment, not SmithDB's alone) |  | 1 | 10m | urgent | `kube-state-metrics` | A component is down, and its own signals go quiet with it. kubectl get deploy shows which. |
| <a id="stores-down"></a>**StatefulSets with no ready pod**<br>`stores-down`, Mission Control's workload_unavailable rule |  | 1 | 5m | urgent | `kube-state-metrics` | An in-chart store is down: Redis, Postgres, ClickHouse or RustFS run as StatefulSets, which the deployments signal does not see. Everything that reads it fails next. |
| <a id="restarts"></a>**Most restarts of one container in 30 minutes**<br>`restarts`, Alert 13 | 1 | 3 | 0m | non-urgent | `kube-state-metrics` | Usually a container over its memory limit. The first sign a component is too small. |
| <a id="oom-killed"></a>**Containers OOM-killed in 30 minutes**<br>`oom-killed`, A production installation, 2026-11 |  | 1 | 0m | non-urgent | `kube-state-metrics` | A container ran out of memory. CPU autoscalers never react to this: one installation's query pods were OOM-killed at 7% CPU. Raise the memory limit, or scale on memory. |
| <a id="pod-memory"></a>**Memory of its limit, fullest container**<br>`pod-memory`, LangSmith Lite; Dave Stampfli's AKS kit | 80 | 95 | 10m | non-urgent | `kubelet`, `kube-state-metrics` | A container near its limit is OOM-killed next. Raise its limit, or add replicas. |
| <a id="cpu-throttled"></a>**CPU throttled, most throttled pod**<br>`cpu-throttled`, LangSmith Lite; a production installation |  |  |  | shown only | `kubelet` | A throttled Go pod stalls for the rest of its window. One installation's ingest-queue ran at a 1-CPU limit; raise the CPU limit of the pod that tops this. |
| <a id="autoscaler-at-max"></a>**Autoscalers at their maximum**<br>`autoscaler-at-max`, Datadog SmithDB tab; an autoscaler that never scaled, in production | 1 |  |  | shown only | `kube-state-metrics` | An autoscaler cannot add pods. Raise its maximum, or the nodes behind it. |
| <a id="pods-not-starting"></a>**Containers that cannot start**<br>`pods-not-starting`, Insights and Chat behind a TLS-inspecting proxy, 2026-11 |  | 1 | 10m | urgent | `kube-state-metrics` | A container crashes on start or never gets its image or its Secret. kubectl describe names the reason; a crash loop's logs name the cause. Insights and Chat exit on start when the licence check fails behind a TLS-inspecting proxy. |
| <a id="pods-unschedulable"></a>**Pods waiting for a node**<br>`pods-unschedulable`, OpenShift SmithDB and Fleet CPU shortfall (terraform#630 session log); bare-metal datastores Pending for ten minutes (2026-10-30) |  | 1 | 15m | non-urgent | `kube-state-metrics` | No node has the CPU, memory or volume a pod asks for. A rollout or an autoscaler stops there; add nodes or lower the requests. |
| <a id="pods-evicted"></a>**Pods evicted**<br>`pods-evicted`, Mission Control's evicted_pods rule | 1 |  |  | shown only | `kube-state-metrics` | The node ran short of memory or disk and removed a pod; evictions never show as restarts. Find the node's pressure, then the pod with no memory limit. |
| <a id="jobs-failed"></a>**Jobs that failed (migrations, hooks)**<br>`jobs-failed`, The module's deploy script, which reports failed hook Jobs for the same reason | 1 |  |  | shown only | `kube-state-metrics` | A migration or hook Job gave up. Helm reports only BackoffLimitExceeded; the Job's pod logs say why. An upgrade that continues past a failed migration serves on an old schema. |
| <a id="autoscaler-blind"></a>**Autoscalers that cannot read their metric**<br>`autoscaler-blind`, KEDA rejecting the queue ScaledObjects, 2026-12 | 1 |  |  | shown only | `kube-state-metrics` | An autoscaler is stuck at its current size: its metric is missing (metrics-server, or a KEDA scaler that fails to query Redis or SmithDB). Queue-depth scaling stops working without an error. |
| <a id="claims-unbound"></a>**Volume claims not bound**<br>`claims-unbound`, OpenShift's existing-cluster install, terraform#630 | 1 |  |  | shown only | `kube-state-metrics` | A store's volume was never provisioned: no default StorageClass, or one that cannot place it. Its pod stays Pending. |

## Scaling

| Signal | Early | Alert | Wait | Severity | Needs | What to do |
|:--|--:|--:|:--|:--|:--|:--|

## Not measurable yet

What production needs that LangSmith does not export. Each is shown on the dashboard where its
signal would be.

| Gap | Why it matters | Needed upstream | From |
|:--|:--|:--|:--|
| <a id="smithdb-panics"></a>`smithdb-panics` | SmithDB panics (alert 14) are only in its logs; Prometheus-only installs cannot see them. | A smithdb_panics_total counter, by component. | Steffen Hausmann's alert 14 |
| <a id="compaction-window-lag"></a>`compaction-window-lag` | Compaction windows that lag (seen in production, 2026-12) are visible only by querying the metastore. | A gauge of the oldest compaction window's age, in the critical export set. | Ben Nagengast |
| <a id="ingest-queue-concurrency"></a>`ingest-queue-concurrency` | Ingest-queue's task slots are its first ceiling (about 109 runs/s on one 1-CPU pod), but the configured concurrency is not exported, so saturation can only be inferred. | A langsmith_asynq_worker_concurrency gauge per pod, beside asynq_*_active. | Dave Stampfli's load test |
| <a id="worker-semaphores-off"></a>`worker-semaphores-off` | langsmith_asynq_worker_semaphore_* exist but are off by default (ASYNC_WORKER_SEMAPHORE_METRICS_ENABLED=false). | Enable them by default, or in the chart. | smith-go config |
| <a id="redis-runs-held"></a>`redis-runs-held` | Redis sizing rests on a measured 1.9 KB a run held for 6 hours (0.17); v0.18 deletes payloads on ingest when ClickHouse ingest is off, and nothing reports what Redis holds. | A gauge of runs and bytes held in Redis, by key family. | Dave Stampfli; a production installation's Redis cost |
| <a id="smithdb-memory-detail"></a>`smithdb-memory-detail` | SmithDB's cache and per-operation memory (foyer, operation_memory_limit_exceeded) are outside the critical export set, so memory growth has no cause on a default install. | Add foyer_memory_usage and operation_memory_limit_exceeded_total to the critical set. | Tobias Lindaaker |
| <a id="local-volumes"></a>`local-volumes` | Volumes on a node's own disk (k3s's local-path, any hostPath provisioner) report no usage to the kubelet, so volume fullness reads no data there; only a CSI driver reports it. | Watch the node's data disk with node-exporter (LangSmith Lite does), or a CSI driver that reports volume statistics. | The first live run on bare metal, 2026-12-10 |
| <a id="model-gateway"></a>`model-gateway` | The model gateway (agent-gateway) serves no metrics, only /health: model provider errors, latency and spend through it are invisible. | A /metrics endpoint with calls by provider, model and status. | This bundle's component survey, 2026-12-10 |
| <a id="licence-expiry"></a>`licence-expiry` | A licence's expiry is only in /api/v1/info (license_expiration_time); one installation's expired at 14:15 UTC and ingest stopped for 33 minutes with no warning a monitor could read. | A langsmith_license_expiry_timestamp_seconds gauge. | A production installation's ask, 2026-11 |
| <a id="licence-check"></a>`licence-check` | A failed licence check makes platform-backend and ingest-queue exit; only their restarts show it, and only after the fact (the licence-check-failing signal). | A counter of licence checks by result. | a TLS-inspecting proxy, 2026-11 |
| <a id="agent-deployments"></a>`agent-deployments` | Agent deployments the operator creates carry no app.kubernetes.io labels and may run outside the release's namespace, so the chart's PodMonitor cannot select them. | The chart's standard labels on operator-made pods. | This bundle's component survey, 2026-12-10 |
| <a id="silent-workers"></a>`silent-workers` | LangSmith's own queue workers, ace-backend, the frontend and the operator serve no metrics; only their pods' state is visible. | A /metrics endpoint on each, or the queue worker's SAQ_METRICS_PORT set by the chart. | This bundle's component survey, 2026-12-10 |
| <a id="clickhouse-read-share"></a>`clickhouse-read-share` | Whether ClickHouse can be turned off after a SmithDB migration cannot be read from any metric. | A counter of reads served by each store. | A production installation migrating to SmithDB |
