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

## Overview

| Signal | Early | Alert | Wait | Severity | Needs | What to do |
|:--|--:|--:|:--|:--|:--|:--|
| <a id="targets-down"></a>**Metrics targets down**<br>`targets-down`, Dave Stampfli's AKS kit |  | 1 | 5m | urgent | `langsmith` | A pod's metrics endpoint stopped answering. Usually a NetworkPolicy that blocks the scraper, or a pod that restarts. Every other signal of that pod goes quiet with it. |
| <a id="metrics-missing"></a>**Components running without metrics**<br>`metrics-missing`, The bundle's 'check scraper health before reading an empty panel' |  | 1 | 10m | urgent | `kube-state-metrics` | SmithDB or platform-backend runs but no metric of it arrives: the collection settings were not applied, or the scraper cannot reach the pods. Until fixed, this dashboard cannot see them. |

## Write path

| Signal | Early | Alert | Wait | Severity | Needs | What to do |
|:--|--:|--:|:--|:--|:--|:--|
| <a id="runs-lost"></a>**Runs lost: ingestion tasks out of retries**<br>`runs-lost`, Alert 1 |  | 1 | 0m | urgent | `langsmith` | Runs are lost: writes have failed for about 2.5 hours. Read smithdb's and ingest-queue's logs. |
| <a id="redis-evictions"></a>**Runs lost: Redis evicted keys**<br>`redis-evictions`, Alert 1; Klarna, 2026-11-06 |  | 1 | 0m | urgent | `redis-exporter` | Redis dropped payloads before ingest-queue read them. Give Redis more memory, or ingest faster; Klarna lost runs this way without an error anywhere. |
| <a id="feedback-lost"></a>**Feedback lost: tasks out of retries**<br>`feedback-lost`, Alert 2; Klarna's feedback retry loop, 2026-11-09 |  | 1 | 0m | urgent | `langsmith` | Feedback is lost. Often feedback that arrives before its run is written; read ingest-queue's logs. |
| <a id="ingest-api-errors"></a>**Ingest API errors (5xx)**<br>`ingest-api-errors`, Dave Stampfli's load test: Redis OOM-killed, every request 500 | 1 | 5 | 10m | urgent | `langsmith` | Clients cannot send traces and retry. Redis down or full is the usual cause (every request's auth lookup reads it); then platform-backend's logs. |
| <a id="ingest-api-latency"></a>**Ingest API latency, p99**<br>`ingest-api-latency`, Ben Nagengast's instance-health API latency (langchainplus#63910's routes) | 5 |  |  | shown only | `langsmith` | Accepting a trace should take well under a second; slow accepts hold SDK clients. Read Redis's latency and platform-backend's CPU. |
| <a id="redis-memory"></a>**Redis memory of maxmemory**<br>`redis-memory`, Alert 4; Klarna, Abridge, Dave Stampfli's load test | 80 | 90 | 10m | urgent | `redis-exporter` | Redis holds every run's payload until its expiry (6 hours by default), so memory grows with throughput. Full, it refuses or evicts runs. Find why ingest is behind before adding memory. |
| <a id="redis-hours-to-full"></a>**Redis hours to full at the last hour's growth**<br>`redis-hours-to-full`, Dave Stampfli's Redis sizing (1.9 KB a run for 6 hours on 0.17) | 12 (below) | 3 (below) | 30m | non-urgent | `redis-exporter` | At the current growth Redis fills in this many hours. Growth flattens once the run expiry window is full; growth that does not flatten is a backlog. |
| <a id="redis-client-errors"></a>**LangSmith's Redis errors per second**<br>`redis-client-errors`, Datadog SmithDB tab, Redis section |  |  |  | shown only | `langsmith` | LangSmith's own view of Redis, with no exporter: timeouts and refused commands. |
| <a id="backlog-age"></a>**Oldest waiting ingestion task**<br>`backlog-age`, Alert 3; S&P Global's KMS denial, Abridge | 600 | 1800 | 5m | urgent | `langsmith` | Runs wait in Redis near their expiry. If ingest-queue's tasks run flat out, add replicas; if each task is slow, read SmithDB's write latency. |
| <a id="backlog-retries"></a>**Ingestion tasks waiting for a retry**<br>`backlog-retries`, Alert 3; S&P Global, 2026-12-08 | 100 | 1000 | 30m | urgent | `langsmith` | Writes fail and are retried. Read ingest-queue's and smithdb's logs; S&P Global's grew from 6,112 to 16,304 behind one missing KMS permission. |
| <a id="feedback-backlog-age"></a>**Oldest waiting feedback task**<br>`feedback-backlog-age`, Klarna's feedback retry loop, 2026-11-09 | 600 | 1800 | 15m | non-urgent | `langsmith` | Feedback waits; its retries hold the worker slots runs need. Feedback before its run is the usual cause. |
| <a id="smithdb-write-failures"></a>**SmithDB writes that failed**<br>`smithdb-write-failures`, Alert 5 | 1 | 5 | 15m | urgent | `smithdb` | SmithDB cannot make data durable. Check the object store's credentials and the metastore. |
| <a id="slow-writes"></a>**SmithDB write latency, median**<br>`slow-writes`, Alert 8 | 1.6 | 2 | 15m | non-urgent | `smithdb` | A write waits for its flush: healthy is the flush interval plus about 0.2 s. Slow writes come before a backlog; check the object store's latency and the metastore. |
| <a id="object-store-latency"></a>**Object store operation time, mean**<br>`object-store-latency`, LangSmith Lite (SIZING.md, The disk) |  |  |  | shown only | `smithdb` | Each flush writes its objects one after another, so this sets how fast ingest drains. Local NVMe takes 3 to 5 ms; a cloud object store tens of milliseconds. Compare with your store's own baseline. |
| <a id="segments-not-draining"></a>**Segments waiting: rise of the low point in 30 minutes**<br>`segments-not-draining`, LangSmith Lite | 100 | 200 | 30m | non-urgent | `smithdb` | Merges are not keeping up with ingest, and every read scans the pile. Check the object store and SmithDB ingestion's CPU. |

## Read path

| Signal | Early | Alert | Wait | Severity | Needs | What to do |
|:--|--:|--:|:--|:--|:--|:--|
| <a id="query-failures"></a>**SmithDB queries that failed**<br>`query-failures`, Alert 6 | 5 | 10 | 15m | urgent | `smithdb` | Users see errors or empty pages. Usually slow queries first: check compaction and the query pods' memory. |
| <a id="slow-queries"></a>**SmithDB query latency, p95**<br>`slow-queries`, Alert 9 | 10 | 20 | 15m | non-urgent | `smithdb` | Pages load slowly. Usually compaction is behind; cheaper to fix early. |
| <a id="reads-refused"></a>**Reads refused for scan fanout**<br>`reads-refused`, LangSmith Lite | 1 | 50 | 10m | non-urgent | `smithdb` | A query would scan more than the partition limit: segments waiting for their merge, or one query across many projects. Ask per project; raising the limit trades refusals for memory. |
| <a id="admission-rejections"></a>**Queries rejected by a full admission queue**<br>`admission-rejections`, Datadog SmithDB tab; Klarna's query pools, 2026-11-17 | 1 |  |  | shown only | `smithdb` | Query pods turn work away. More query replicas, or a separate stats-query pool for heavy reads. |

## Compaction

| Signal | Early | Alert | Wait | Severity | Needs | What to do |
|:--|--:|--:|:--|:--|:--|:--|
| <a id="compaction-backlog"></a>**Compaction jobs pending**<br>`compaction-backlog`, Alert 10 |  | 1000 | 2h | non-urgent | `smithdb` | Reads scan more segments each day. Add compaction workers or their CPU. A v0.18 upgrade rebuilds a lookup table and runs high for 7 to 10 days on purpose. |
| <a id="compaction-oldest-age"></a>**Oldest pending compaction job**<br>`compaction-oldest-age`, Dave Stampfli's AKS kit | 1800 | 7200 | 30m | non-urgent | `smithdb` | Jobs wait instead of running: too few workers, or workers too small for the jobs (see jobs skipped for capacity). |
| <a id="compaction-stopped"></a>**Compaction stopped: jobs waiting, none running**<br>`compaction-stopped`, Alert 11 |  | 1 | 30m | non-urgent | `smithdb` | Compaction makes no progress. Read the compaction workers' logs. |
| <a id="compaction-failures"></a>**Compaction jobs that failed, worst kind**<br>`compaction-failures`, Alert 11; Abridge, 2026-12-02 | 20 | 50 | 0m | non-urgent | `smithdb` | One kind of job fails again and again, often too large for a worker's memory. |
| <a id="compaction-workers-saturated"></a>**Compaction worker capacity in use**<br>`compaction-workers-saturated`, Dave Stampfli's AKS kit | 80 | 90 | 15m | non-urgent | `smithdb` | Workers are full; jobs queue behind them. Add workers before the backlog grows. |
| <a id="compaction-skipped-capacity"></a>**Jobs skipped: larger than a worker's free capacity**<br>`compaction-skipped-capacity`, Dave Stampfli's AKS kit | 1 |  |  | shown only | `smithdb` | A job did not fit on any worker. Repeated skips mean workers too small for the data: raise their memory, not their count. |

## Stores

| Signal | Early | Alert | Wait | Severity | Needs | What to do |
|:--|--:|--:|:--|:--|:--|:--|
| <a id="metastore-connections"></a>**Metastore connections of max_connections**<br>`metastore-connections`, Alert 7 | 80 | 90 | 5m | urgent | `postgres-exporter` | At the limit, writes fail. Raise max_connections, or run fewer SmithDB pods. |
| <a id="metastore-cpu"></a>**In-cluster Postgres CPU of its limit**<br>`metastore-cpu`, Alert 7; LangSmith Lite | 60 | 80 | 15m | urgent | `kubelet`, `kube-state-metrics` | A slow metastore slows ingestion, queries and compaction at once. A managed database reports this in its cloud's metrics instead. |
| <a id="volume-used"></a>**Fullest persistent volume**<br>`volume-used`, Alert 7 (storage); LangSmith Lite's data disk | 80 | 90 | 10m | urgent | `kubelet` | An in-cluster store (Postgres, Redis, ClickHouse) outgrew its volume. Grow the volume or shorten retention before it fills. |
| <a id="object-store-errors"></a>**Object store operations that failed**<br>`object-store-errors`, S&P Global's KMS denial; Dave Stampfli's AKS kit | 1 | 5 | 15m | non-urgent | `smithdb` | SmithDB's reads or writes to the bucket fail: credentials, a KMS key policy, or throttling. |

## Resources

| Signal | Early | Alert | Wait | Severity | Needs | What to do |
|:--|--:|--:|:--|:--|:--|:--|
| <a id="no-pods"></a>**Deployments with no available pod**<br>`no-pods`, Alert 12; LangSmith Lite (every deployment, not SmithDB's alone) |  | 1 | 10m | urgent | `kube-state-metrics` | A component is down, and its own signals go quiet with it. kubectl get deploy shows which. |
| <a id="restarts"></a>**Most restarts of one container in 30 minutes**<br>`restarts`, Alert 13 | 1 | 3 | 0m | non-urgent | `kube-state-metrics` | Usually a container over its memory limit. The first sign a component is too small. |
| <a id="oom-killed"></a>**Containers OOM-killed in 30 minutes**<br>`oom-killed`, Klarna, 2026-11-17 |  | 1 | 0m | non-urgent | `kube-state-metrics` | A container ran out of memory. CPU autoscalers never react to this: Klarna's query pods were OOM-killed at 7% CPU. Raise the memory limit, or scale on memory. |
| <a id="pod-memory"></a>**Memory of its limit, fullest container**<br>`pod-memory`, LangSmith Lite; Dave Stampfli's AKS kit | 80 | 95 | 10m | non-urgent | `kubelet`, `kube-state-metrics` | A container near its limit is OOM-killed next. Raise its limit, or add replicas. |
| <a id="cpu-throttled"></a>**CPU throttled, most throttled pod**<br>`cpu-throttled`, LangSmith Lite; Abridge |  |  |  | shown only | `kubelet` | A throttled Go pod stalls for the rest of its window. Abridge's ingest-queue ran at a 1-CPU limit; raise the CPU limit of the pod that tops this. |
| <a id="autoscaler-at-max"></a>**Autoscalers at their maximum**<br>`autoscaler-at-max`, Datadog SmithDB tab; Pylon #35121 | 1 |  |  | shown only | `kube-state-metrics` | An autoscaler cannot add pods. Raise its maximum, or the nodes behind it. |

## Scaling

| Signal | Early | Alert | Wait | Severity | Needs | What to do |
|:--|--:|--:|:--|:--|:--|:--|

## Not measurable yet

What production needs that LangSmith does not export. Each is shown on the dashboard where its
signal would be.

| Gap | Why it matters | Needed upstream | From |
|:--|:--|:--|:--|
| <a id="smithdb-panics"></a>`smithdb-panics` | SmithDB panics (alert 14) are only in its logs; Prometheus-only installs cannot see them. | A smithdb_panics_total counter, by component. | Steffen Hausmann's alert 14 |
| <a id="compaction-window-lag"></a>`compaction-window-lag` | Compaction windows that lag (Abridge, 2026-12-02) are visible only by querying the metastore. | A gauge of the oldest compaction window's age, in the critical export set. | Ben Nagengast, #internal-abridge |
| <a id="ingest-queue-concurrency"></a>`ingest-queue-concurrency` | Ingest-queue's task slots are its first ceiling (about 109 runs/s on one 1-CPU pod), but the configured concurrency is not exported, so saturation can only be inferred. | A langsmith_asynq_worker_concurrency gauge per pod, beside asynq_*_active. | Dave Stampfli's load test |
| <a id="worker-semaphores-off"></a>`worker-semaphores-off` | langsmith_asynq_worker_semaphore_* exist but are off by default (ASYNC_WORKER_SEMAPHORE_METRICS_ENABLED=false). | Enable them by default, or in the chart. | smith-go config |
| <a id="redis-runs-held"></a>`redis-runs-held` | Redis sizing rests on a measured 1.9 KB a run held for 6 hours (0.17); v0.18 deletes payloads on ingest when ClickHouse ingest is off, and nothing reports what Redis holds. | A gauge of runs and bytes held in Redis, by key family. | Dave Stampfli; Abridge's Redis cost |
| <a id="smithdb-memory-detail"></a>`smithdb-memory-detail` | SmithDB's cache and per-operation memory (foyer, operation_memory_limit_exceeded) are outside the critical export set, so memory growth has no cause on a default install. | Add foyer_memory_usage and operation_memory_limit_exceeded_total to the critical set. | Tobias Lindaaker, Pylon #37610 |
| <a id="clickhouse-read-share"></a>`clickhouse-read-share` | Whether ClickHouse can be turned off after a SmithDB migration cannot be read from any metric. | A counter of reads served by each store. | Quentin Brosse, Klarna |
