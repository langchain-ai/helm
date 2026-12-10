"""Breakdown graphs: the detail behind the signals, shown and never alerted.

A panel names its tab and section; the dashboard places it after that section's signals. `{ns}` is the
namespace selector, `$__rate_interval` Grafana's rate window.
"""
from dataclasses import dataclass

from catalog.signals import INGEST_PATHS, SMITHDB_READS

R = "[$__rate_interval]"


@dataclass(frozen=True)
class Panel:
    tab: str
    section: str
    title: str
    queries: tuple  # (expr, legend) pairs
    unit: str
    description: str
    stack: bool = False
    # The query keeps only problems (`> 0`), so healthy is an empty result: show 0.
    empty_is_zero: bool = False


INTROS = {
    "Overview": "**Is anything wrong, and can we see it?** Collection first: an empty panel means nothing "
    "until the targets are up. Then one tile per alert, grouped by path; orange is the early level, red "
    "fires the alert. Each tile's link opens what to do.",
    "Write path": "**Where a trace goes after the SDK sends it.** The API accepts it into Redis, ingest-queue "
    "moves it to SmithDB, SmithDB flushes it to the object store. Read left to right: a backlog shows where "
    "the path is slow, the next section says why.",
    "Read path": "**What users wait for.** SmithDB's query pools, their admission queues and the partitions "
    "each query scans. Slow reads usually trace back to compaction.",
    "Compaction": "**SmithDB merging small segments into large ones.** Behind compaction, every read scans "
    "more. Pending jobs, their age, and whether the workers have room.",
    "Stores": "**What SmithDB and LangSmith keep their state in:** the metastore, the object store, and "
    "the volumes of any in-cluster store. Managed databases report CPU and storage in their cloud's metrics.",
    "Resources": "**The pods themselves.** Memory against limits, OOM kills, restarts, throttling and "
    "autoscalers. Memory runs out long before CPU: a CPU autoscaler never sees it.",
    "Scaling": "**Where to add capacity.** Each graph pairs a saturation with its symptom. "
    "Ingest-queue: tasks running flat while the backlog grows means its replicas or concurrency, not "
    "SmithDB. Redis: hours to full. Query pools: memory near the limit at low CPU needs a memory trigger. "
    "Compaction: capacity in use against pending jobs. KEDA scales ingest-queue on the backlog, "
    "compaction workers on pending jobs.",
}

PANELS = (
    # Overview
    Panel("Overview", "Collection", "Metrics targets, up and down", (
        ('count by (namespace) (up{namespace=~"{ns}"} == 1)', "{{namespace}} up"),
        ('count by (namespace) (up{namespace=~"{ns}"} == 0)', "{{namespace}} down"),
    ), "short", "Scrape targets in the selected namespaces. Down targets read as empty panels everywhere else."),
    Panel("Overview", "Load", "Work arriving and work written", (
        ('sum by (namespace) (rate(langsmith_http_responses_total{namespace=~"{ns}",method=~"POST|PATCH",'
         f'path=~"{INGEST_PATHS}"}}{R}))', "{{namespace}} ingest API requests"),
        (f'sum by (namespace) (rate(langsmith_ingestion_e2e_latency_seconds_count{{namespace=~"{{ns}}"}}{R}))',
         "{{namespace}} runs written by ingest-queue"),
        (f'sum by (namespace) (rate(ingest_flush_rows_sum{{namespace=~"{{ns}}",level="L0",status!="failure"}}{R}))',
         "{{namespace}} rows flushed by SmithDB"),
    ), "short", "Per second. Runs written falling behind what arrives is a backlog building (Dave "
       "Stampfli's load test: a flat 109 runs/s against 208 sent)."),
    Panel("Overview", "Load", "Queries per second", (
        (f'sum by (namespace) (rate(server_requests_duration_count{{namespace=~"{{ns}}",{SMITHDB_READS}}}{R}))',
         "{{namespace}}"),
    ), "reqps", "SmithDB reads from the UI, the API and automations."),

    # Write path
    Panel("Write path", "API and Redis", "Ingest API requests by route", (
        ('sum by (path) (rate(langsmith_http_responses_total{namespace=~"{ns}",method=~"POST|PATCH",'
         f'path=~"{INGEST_PATHS}"}}{R}))', "{{path}}"),
    ), "reqps", "Trace ingest requests that platform-backend accepted, by route."),
    Panel("Write path", "API and Redis", "Redis memory, used and maximum", (
        ('max by (namespace) (redis_memory_used_bytes{namespace=~"{ns}"})', "{{namespace}} used"),
        ('max by (namespace) (redis_memory_max_bytes{namespace=~"{ns}"})', "{{namespace}} maxmemory"),
    ), "bytes", "A maxmemory of 0 is unlimited: Redis then grows until its container's limit kills it."),
    Panel("Write path", "API and Redis", "LangSmith's Redis errors by type", (
        (f'sum by (error_type) (rate(langsmith_redis_errors_total{{namespace=~"{{ns}}"}}{R}))', "{{error_type}}"),
    ), "short", "Per second, as LangSmith's own clients see Redis."),
    Panel("Write path", "Ingest queues", "Ingestion tasks: pending, running, waiting for retry", (
        ('max by (namespace) (langsmith_asynq_ingestion_queue_pending{namespace=~"{ns}"})', "{{namespace}} pending"),
        ('max by (namespace) (langsmith_asynq_ingestion_queue_active{namespace=~"{ns}"})', "{{namespace}} running"),
        ('max by (namespace) (langsmith_asynq_ingestion_queue_retry{namespace=~"{ns}"})', "{{namespace}} retry"),
    ), "short", "Every platform-backend pod reports the same queue, so the maximum is the queue."),
    Panel("Write path", "Ingest queues", "Oldest waiting task by queue", (
        ('max by (queue) (langsmith_asynq_queue_latency_seconds{namespace=~"{ns}"})', "{{queue}}"),
    ), "s", "Every asynq queue: ingestion and its partitions, feedback, upgrades, webhooks."),
    Panel("Write path", "Ingest queues", "Ingest-queue: waiting versus writing, p95", (
        (f'histogram_quantile(0.95, sum by (le, store) (rate(langsmith_ingestion_api_to_worker_latency_seconds_bucket{{namespace=~"{{ns}}"}}{R})))',
         "waiting for a worker ({{store}})"),
        (f'histogram_quantile(0.95, sum by (le, store) (rate(langsmith_ingestion_worker_to_store_latency_seconds_bucket{{namespace=~"{{ns}}"}}{R})))',
         "writing to the store ({{store}})"),
    ), "s", "Waiting rises with writing flat: too few ingest-queue workers. Writing rises: the store is slow."),
    Panel("Write path", "Ingest queues", "End-to-end ingestion latency, p95, by store", (
        (f'histogram_quantile(0.95, sum by (le, store) (rate(langsmith_ingestion_e2e_latency_seconds_bucket{{namespace=~"{{ns}}"}}{R})))',
         "{{store}}"),
    ), "s", "From the API to the store. The histogram stops at 60 s; a longer delay reads as 60."),
    Panel("Write path", "Ingest queues", "Ingest task failures by attempt", (
        (f'sum by (attempt) (increase(langsmith_ingest_task_failures_total{{namespace=~"{{ns}}"}}{R}))', "attempt {{attempt}}"),
    ), "short", "Failed attempts that will be retried. Attempt 12 (25 for feedback mutations) is the last."),
    Panel("Write path", "Ingest queues", "Runs dropped by the project trace limit", (
        (f'sum by (reason) (increase(langsmith_runs_dropped_per_project_limit_total{{namespace=~"{{ns}}"}}{R}))', "{{reason}}"),
    ), "short", "Dropped on purpose by a configured limit, not lost."),
    Panel("Write path", "SmithDB ingestion", "Batch latency, received to flushed", (
        (f'histogram_quantile(0.5, sum by (le) (rate(ingest_batch_latency_bucket{{namespace=~"{{ns}}"}}{R})))', "p50"),
        (f'histogram_quantile(0.95, sum by (le) (rate(ingest_batch_latency_bucket{{namespace=~"{{ns}}"}}{R})))', "p95"),
    ), "s", "Includes the wait for the next flush."),
    Panel("Write path", "SmithDB ingestion", "Flushes by trigger and level", (
        (f'sum by (reason, level) (increase(ingest_flush_reason{{namespace=~"{{ns}}"}}{R}))', "{{level}} {{reason}}"),
    ), "short", "Mostly timer flushes means buffers flush well below their size limits: light load."),
    Panel("Write path", "SmithDB ingestion", "Rows per flush, mean, by level", (
        (f'sum by (level) (rate(ingest_flush_rows_sum{{namespace=~"{{ns}}"}}{R})) / sum by (level) (rate(ingest_flush_rows_count{{namespace=~"{{ns}}"}}{R}))',
         "{{level}}"),
    ), "short", "Rows written in each flush."),
    Panel("Write path", "SmithDB ingestion", "Pending segment entries by level", (
        ('sum by (level) (ingest_pending_segment_entry_count{namespace=~"{ns}"})', "{{level}}"),
    ), "short", "Rises with the write rate and the projects written at once, and falls at each merge."),
    Panel("Write path", "SmithDB ingestion", "Flushes that failed", (
        (f'sum by (level) (increase(ingest_flush_count{{namespace=~"{{ns}}",status="failure"}}{R}))', "{{level}}"),
    ), "short", "A failed flush is retried; repeated failures surface as SmithDB write failures."),

    # Read path
    Panel("Read path", "Queries", "Query latency, p95, by endpoint (top 8)", (
        (f'topk(8, histogram_quantile(0.95, sum by (le, path) (rate(server_requests_duration_bucket{{namespace=~"{{ns}}",{SMITHDB_READS}}}{R}))))',
         "{{path}}"),
    ), "s", "The slowest query endpoints."),
    Panel("Read path", "Queries", "Query requests by gRPC status", (
        (f'sum by (status) (rate(server_requests_duration_count{{namespace=~"{{ns}}",{SMITHDB_READS}}}{R}))', "{{status}}"),
    ), "reqps", "0 is success; 8 resource exhausted, 4 deadline exceeded, 14 unavailable."),
    Panel("Read path", "Queries", "Admission queue length by pod", (
        ('max by (pod) (query_admission_queue_length{namespace=~"{ns}"})', "{{pod}}"),
    ), "short", "Queries waiting for a slot on each query pod."),
    Panel("Read path", "Queries", "Partitions scanned per query, p99, by type (top 8)", (
        (f'topk(8, histogram_quantile(0.99, sum by (le, query_type) (rate(query_fanout_partitions_bucket{{namespace=~"{{ns}}"}}{R}))))',
         "{{query_type}}"),
    ), "short", "Near the fanout limit, reads are refused; segments waiting for their merge raise it."),
    Panel("Read path", "Queries", "Peak memory per query, p99, by source (top 8)", (
        (f'topk(8, histogram_quantile(0.99, sum by (le, query_source_name) (rate(query_execution_max_mem_used_bytes_bucket{{namespace=~"{{ns}}"}}{R}))))',
         "{{query_source_name}}"),
    ), "bytes", "One heavy query can OOM a query pod at low CPU (Klarna); route heavy reads to stats-query."),

    # Compaction
    Panel("Compaction", "Queue", "Pending jobs by kind", (
        ('sum by (job_kind) (compaction_queue_job_count{namespace=~"{ns}",status="pending"})', "{{job_kind}}"),
    ), "short", "Jobs waiting for a worker.", stack=True),
    Panel("Compaction", "Queue", "Jobs scheduled and executed", (
        (f'sum (increase(compaction_jobs_scheduled{{namespace=~"{{ns}}"}}{R}))', "scheduled"),
        (f'sum (increase(compaction_jobs_executed{{namespace=~"{{ns}}"}}{R}))', "executed"),
    ), "short", "Executed below scheduled, for long, is a growing backlog."),
    Panel("Compaction", "Workers", "Tasks running by kind", (
        ('sum by (job_kind) (compaction_worker_running_tasks{namespace=~"{ns}"})', "{{job_kind}}"),
    ), "short", "Compaction tasks running now.", stack=True),
    Panel("Compaction", "Workers", "Worker capacity, used and limit", (
        ('sum (compaction_worker_capacity_used{namespace=~"{ns}"})', "used"),
        ('sum (compaction_worker_capacity_limit{namespace=~"{ns}"})', "limit"),
    ), "bytes", "Bytes of jobs in flight against what the workers accept."),
    Panel("Compaction", "Workers", "Completions by outcome", (
        (f'sum by (status) (increase(compaction_job_completion{{namespace=~"{{ns}}"}}{R}))', "{{status}}"),
    ), "short", "Jobs finished in each interval."),
    Panel("Compaction", "Workers", "Job latency, p95, by kind", (
        (f'histogram_quantile(0.95, sum by (le, job_kind) (rate(compaction_job_latency_seconds_bucket{{namespace=~"{{ns}}"}}{R})))',
         "{{job_kind}}"),
    ), "s", "How long one job takes."),

    # Stores
    Panel("Stores", "Metastore", "Metastore connections, used and maximum", (
        ('sum by (namespace) (pg_stat_activity_count{namespace=~"{ns}"})', "{{namespace}} used"),
        ('max by (namespace) (pg_settings_max_connections{namespace=~"{ns}"})', "{{namespace}} max"),
    ), "short", "Every SmithDB pod holds a pool of metastore connections."),
    Panel("Stores", "Object store", "Object store latency, p99, by operation", (
        (f'histogram_quantile(0.99, sum by (le, op) (rate(object_store_op_duration_bucket{{namespace=~"{{ns}}"}}{R})))', "{{op}}"),
    ), "s", "SmithDB's view of the bucket."),
    Panel("Stores", "Object store", "Object store operations by result", (
        (f'sum by (result) (rate(object_store_op_duration_count{{namespace=~"{{ns}}"}}{R}))', "{{result}}"),
    ), "short", "Per second. Anything but success and canceled is an error."),
    Panel("Stores", "Volumes", "Volume used by claim", (
        ('100 * max by (persistentvolumeclaim) (kubelet_volume_stats_used_bytes{namespace=~"{ns}"}'
         ' / kubelet_volume_stats_capacity_bytes{namespace=~"{ns}"})', "{{persistentvolumeclaim}}"),
    ), "percent", "In-cluster stores' volumes."),

    # Resources
    Panel("Resources", "Pods", "Memory of limit by container (top 10)", (
        ('topk(10, max by (pod, container) (container_memory_working_set_bytes{namespace=~"{ns}",container!=""})'
         ' / max by (pod, container) (kube_pod_container_resource_limits{namespace=~"{ns}",resource="memory"}))',
         "{{pod}} {{container}}"),
    ), "percentunit", "The containers closest to an OOM kill."),
    Panel("Resources", "Pods", "SmithDB resident memory by pod", (
        ('max by (pod) (sys_jemalloc_resident_bytes{namespace=~"{ns}"})', "{{pod}}"),
    ), "bytes", "SmithDB's allocator view; compare with each pod's limit above."),
    Panel("Resources", "Pods", "CPU of limit by pod (top 10)", (
        (f'topk(10, sum by (pod) (rate(container_cpu_usage_seconds_total{{namespace=~"{{ns}}",container!=""}}{R}))'
         ' / sum by (pod) (kube_pod_container_resource_limits{namespace=~"{ns}",resource="cpu"}))', "{{pod}}"),
    ), "percentunit", "The pods closest to their CPU limit."),
    Panel("Resources", "Pods", "CPU throttled by pod (top 10)", (
        (f'topk(10, sum by (pod) (rate(container_cpu_cfs_throttled_periods_total{{namespace=~"{{ns}}"}}{R}))'
         f' / sum by (pod) (rate(container_cpu_cfs_periods_total{{namespace=~"{{ns}}"}}{R})))', "{{pod}}"),
    ), "percentunit", "Share of CPU periods each pod was throttled."),
    Panel("Resources", "Pods", "Restarts by container", (
        (f'sum by (pod, container) (increase(kube_pod_container_status_restarts_total{{namespace=~"{{ns}}"}}{R})) > 0',
         "{{pod}} {{container}}"),
    ), "short", "Only containers that restarted.", empty_is_zero=True),
    Panel("Resources", "Pods", "Unavailable replicas by deployment", (
        ('sum by (deployment) (kube_deployment_spec_replicas{namespace=~"{ns}"}'
         ' - kube_deployment_status_replicas_available{namespace=~"{ns}"}) > 0', "{{deployment}}"),
    ), "short", "Desired replicas not available.", empty_is_zero=True),
    Panel("Resources", "Pods", "Autoscalers: replicas of their maximum", (
        ('max by (horizontalpodautoscaler) (kube_horizontalpodautoscaler_status_current_replicas{namespace=~"{ns}"})'
         ' / max by (horizontalpodautoscaler) (kube_horizontalpodautoscaler_spec_max_replicas{namespace=~"{ns}"})',
         "{{horizontalpodautoscaler}}"),
    ), "percentunit", "At 100% an autoscaler can add nothing."),

    # Scaling
    Panel("Scaling", "Where to add capacity", "Ingest-queue: backlog against tasks running", (
        ('max by (namespace) (langsmith_asynq_ingestion_queue_pending{namespace=~"{ns}"})', "{{namespace}} pending"),
        ('max by (namespace) (langsmith_asynq_ingestion_queue_active{namespace=~"{ns}"})', "{{namespace}} running"),
    ), "short", "Running flat while pending grows: ingest-queue is at its concurrency (8 tasks a CPU of its "
       "limit by default). Add replicas, or GO_INGESTION_CONCURRENCY_PER_CPU."),
    Panel("Scaling", "Where to add capacity", "Query pools: memory against CPU of limit", (
        ('max by (namespace) (max by (namespace, pod) (container_memory_working_set_bytes{namespace=~"{ns}",pod=~".*-smithdb-.*query.*",container!=""})'
         ' / max by (namespace, pod) (kube_pod_container_resource_limits{namespace=~"{ns}",pod=~".*-smithdb-.*query.*",resource="memory"}))',
         "{{namespace}} memory"),
        (f'max by (namespace) (sum by (namespace, pod) (rate(container_cpu_usage_seconds_total{{namespace=~"{{ns}}",pod=~".*-smithdb-.*query.*",container!=""}}{R}))'
         ' / sum by (namespace, pod) (kube_pod_container_resource_limits{namespace=~"{ns}",pod=~".*-smithdb-.*query.*",resource="cpu"}))',
         "{{namespace}} CPU"),
    ), "percentunit", "Memory near the limit at low CPU: a CPU target never scales this pool."),
    Panel("Scaling", "Where to add capacity", "SmithDB ingestion: CPU of limit against batch latency", (
        (f'max by (namespace) (sum by (namespace, pod) (rate(container_cpu_usage_seconds_total{{namespace=~"{{ns}}",pod=~".*-smithdb-ingestion-.*",container!=""}}{R}))'
         ' / sum by (namespace, pod) (kube_pod_container_resource_limits{namespace=~"{ns}",pod=~".*-smithdb-ingestion-.*",resource="cpu"}))',
         "{{namespace}} CPU of limit"),
    ), "percentunit", "Batch latency (Write path) rising with CPU near the limit: more ingestion CPU."),
)

# Signals whose graphs a tab repeats, with their levels, after its own panels.
REPEATS = {"Scaling": ("redis-hours-to-full", "compaction-workers-saturated", "autoscaler-at-max")}
