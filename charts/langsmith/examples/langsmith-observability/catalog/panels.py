"""Breakdown graphs: the detail behind the signals, shown and never alerted.

A panel names its tab and section; the dashboard places it after that section's signals. `{ns}` is the
namespace selector, `$__rate_interval` Grafana's rate window.
"""
from dataclasses import dataclass

from catalog.signals import AGENT_PODS, INGEST_PATHS, SMITHDB_READS, by_pool, by_product

R = "[$__rate_interval]"
# SmithDB reads users wait for: feedback writes and run deletes travel the query service too.
USER_READS = f'{SMITHDB_READS},path!~"(?i).*/(ingestfeedback|deleteruns)"'
FEEDBACK_WRITES = 'path=~"(?i)/query\\\\.queryservice/ingestfeedback"'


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
    # Of the 24-column grid. A component's four pod graphs take a quarter each, to sit on one line.
    width: int = 8


# Each component's pods beside the path it serves, as Steffen Hausmann's Datadog dashboard (#1410) groups
# them, so the same component reads the same in either tool on a screenshare (Ben Nagengast, 2026-12-11).
# The Resources tab keeps the view across the install. A component is a regex group matched after the
# release name; its pods add the ReplicaSet hash and suffix. Sections whose Deployments a release may not
# run (SmithDB's in the unified topology) show only where they run.
COMPONENT_PODS = (
    # tab, section, component, runs in every installation
    ("Write path", "Ingest pods", "(platform-backend|ingest-queue)", True),
    ("Write path", "SmithDB ingestion pods", "smithdb-(ingestion)", False),
    # The chart names it cluster-manager; older releases, clustermanager.
    ("Write path", "SmithDB cluster manager", "smithdb-(cluster-?manager)", False),
    ("Read path", "SmithDB query pods", "smithdb-(query|stats-query|export|mutations|run-rules)", False),
    ("Compaction", "Compaction pods", "smithdb-(compaction|compaction-worker)", False),
)
# Section -> the Deployments whose running shows it.
OPTIONAL_PODS = {section: f".*-{component}" for _, section, component, always in COMPONENT_PODS if not always}


def component_pods(tab, section, component):
    pod, deployment = f".*-{component}-[a-z0-9]+-[a-z0-9]+", f".*-{component}"
    sel = f'namespace=~"{{ns}}",pod=~"{pod}"'

    def by(expr, label="pod", regex=pod):
        return f'label_replace({expr}, "component", "$1", "{label}", "{regex}")'

    def replicas(metric, label):
        return 'sum by (namespace, component) (' + by(
            f'{metric}{{namespace=~"{{ns}}",{label}=~"{deployment}"}}', label, deployment) + ')'

    return (
        Panel(tab, section, "CPU of limit and throttled, busiest pod", (
            ('max by (namespace, component) (' + by(
                f'sum by (namespace, pod) (rate(container_cpu_usage_seconds_total{{{sel},container!=""}}{R}))'
                f' / sum by (namespace, pod) (kube_pod_container_resource_limits{{{sel},resource="cpu"}})') + ')',
             "{{namespace}} {{component}} CPU"),
            ('max by (namespace, component) (' + by(
                f'sum by (namespace, pod) (rate(container_cpu_cfs_throttled_periods_total{{{sel}}}{R}))'
                f' / sum by (namespace, pod) (rate(container_cpu_cfs_periods_total{{{sel}}}{R}))') + ')',
             "{{namespace}} {{component}} throttled"),
        ), "percentunit", "CPU used of the limit, and the share of periods the kernel held the pod back. "
           "Throttling with CPU below the limit is a burst the limit cuts off.", width=6),
        Panel(tab, section, "Memory of limit, fullest container", (
            ('max by (namespace, component) (' + by(
                f'max by (namespace, pod, container) (container_memory_working_set_bytes{{{sel},container!=""}})'
                f' / max by (namespace, pod, container) (kube_pod_container_resource_limits{{{sel},resource="memory"}})') + ')',
             "{{namespace}} {{component}}"),
        ), "percentunit", "At 100% the container is OOM-killed, whatever its CPU.", width=6),
        Panel(tab, section, "Restarts and OOM kills", (
            ('ceil(sum by (namespace, component) (' + by(
                f'increase(kube_pod_container_status_restarts_total{{{sel}}}{R})') + '))', "{{namespace}} {{component}} restarts"),
            ('ceil(sum by (namespace, component) (' + by(
                f'increase(kube_pod_container_status_restarts_total{{{sel}}}{R}) * on (namespace, pod, container)'
                ' group_left max by (namespace, pod, container) (kube_pod_container_status_last_terminated_reason'
                f'{{{sel},reason="OOMKilled"}})') + '))', "{{namespace}} {{component}} OOM kills"),
        ), "short", "Restarts in each interval, and those whose container ran out of memory.",
            empty_is_zero=True, width=6),
        Panel(tab, section, "Replicas and autoscaler maximum", (
            (replicas("kube_deployment_spec_replicas", "deployment"), "{{namespace}} {{component}} desired"),
            (replicas("kube_deployment_status_replicas_available", "deployment"), "{{namespace}} {{component}} available"),
            (replicas("kube_horizontalpodautoscaler_spec_max_replicas", "horizontalpodautoscaler"),
             "{{namespace}} {{component}} autoscaler maximum"),
        ), "short", "Available below desired is pods that cannot start or stay ready. Desired at the "
           "autoscaler's maximum can add nothing more.", width=6),
    )


INTROS = {
    "Overview": "Alerts firing now, then whether the scraper can see every component, then how much work the "
    "install is doing, then the trends that move first when ingestion or reads degrade, then one tile per alert "
    "by path. A tile turns peach at its early level and dark red when its alert fires; hover a tile for what it "
    "means and its docs.",
    "Write path": "Traces from the SDK to storage: the API writes them to Redis, ingest-queue moves them to "
    "SmithDB, and SmithDB flushes them to the object store. A backlog in one section points to the slow step; "
    "each step's pods follow it.",
    "Read path": "What users wait for: each service's errors and latency, then SmithDB's query pools, their "
    "admission queues and the partitions each query scans, then the query pods.",
    "Compaction": "SmithDB merging small segments into larger ones. When compaction falls behind, every read "
    "scans more segments. The scheduler's and workers' pods follow.",
    "Stores": "Where SmithDB and LangSmith keep state: the metastore, the object store, ClickHouse where it "
    "still runs, and the volumes of in-cluster stores. Managed databases report through their cloud's metrics.",
    "Agents": "Chat, Insights and Engine, and Fleet. Each runs an Agent Server: an api-server for requests and "
    "a queue whose workers run them. Shown only where the release runs one of them.",
    "Egress": "Calls LangSmith makes outside the cluster: LangChain's beacon for the licence and usage "
    "reports, and the MCP and OpenAPI servers that agents call through the tool gateway.",
    "Resources": "Pods against their limits: memory, OOM kills, restarts, CPU throttling and autoscalers.",
    "Scaling": "Each graph pairs a saturation with its symptom, to show which component needs capacity.",
}

PANELS = (
    # Overview
    Panel("Overview", "Collection", "Metrics targets, up and down", (
        ('count by (namespace) (up{namespace=~"{ns}"} == 1)', "{{namespace}} up"),
        ('count by (namespace) (up{namespace=~"{ns}"} == 0)', "{{namespace}} down"),
    ), "short", "Scrape targets in the selected namespaces. Down targets read as empty panels everywhere else."),
    # Rendered as tiles: how much work the install does, read before whether it is healthy.
    Panel("Overview", "Workload and availability", "Runs stored per second", (
        (f'max by (namespace) (sum by (namespace, store) (rate(langsmith_ingestion_e2e_latency_seconds_count{{namespace=~"{{ns}}"}}{R})))',
         "{{namespace}}"),
    ), "short", "Runs ingest-queue wrote, into the busiest store: with SmithDB and ClickHouse both "
       "written, each run counts once."),
    Panel("Overview", "Workload and availability", "Query requests per second", (
        (f'sum by (namespace) (rate(server_requests_duration_count{{namespace=~"{{ns}}",{USER_READS}}}{R}))', "{{namespace}}"),
    ), "reqps", "SmithDB reads from the UI, the API and automations; feedback writes and run deletes excluded."),
    Panel("Overview", "Workload and availability", "Feedback writes per second", (
        (f'sum by (namespace) (rate(server_requests_duration_count{{namespace=~"{{ns}}",{FEEDBACK_WRITES}}}{R}))', "{{namespace}}"),
    ), "reqps", "Feedback SmithDB stored."),
    Panel("Overview", "Workload and availability", "SmithDB: fewest pods available", (
        ('min by (namespace) (kube_deployment_status_replicas_available{namespace=~"{ns}",deployment=~".*-smithdb(-[a-z-]+)?"})',
         "{{namespace}}"),
    ), "short", "0 is a SmithDB component with nothing serving; the Resources tab names it."),
    Panel("Overview", "Trends", "Work arriving and work written", (
        ('sum by (namespace) (rate(langsmith_http_responses_total{namespace=~"{ns}",method=~"POST|PATCH",'
         f'path=~"{INGEST_PATHS}"}}{R}))', "{{namespace}} ingest API requests"),
        (f'sum by (namespace) (rate(langsmith_ingestion_e2e_latency_seconds_count{{namespace=~"{{ns}}"}}{R}))',
         "{{namespace}} runs written by ingest-queue"),
        (f'sum by (namespace) (rate(ingest_flush_rows_sum{{namespace=~"{{ns}}",level="L0",status!="failure"}}{R}))',
         "{{namespace}} rows flushed by SmithDB"),
    ), "short", "Per second. Runs written falling behind what arrives is a backlog building."),
    Panel("Overview", "Trends", "Queries per second", (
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
    Panel("Write path", "API and Redis", "Auth cache hit rate", (
        (f'100 * sum by (namespace) (rate(langsmith_auth_cache_hits_total{{namespace=~"{{ns}}"}}{R})) / (sum by (namespace) '
         f'(rate(langsmith_auth_cache_hits_total{{namespace=~"{{ns}}"}}{R})) + sum by (namespace) (rate(langsmith_auth_cache_misses_total{{namespace=~"{{ns}}"}}{R})))',
         "{{namespace}}"),
    ), "percent", "Every request's API key is checked through this cache. A falling hit rate sends each check "
       "to Redis and Postgres, and comes before the API errors when Redis struggles."),
    Panel("Write path", "API and Redis", "LangSmith's Redis errors by type", (
        (f'sum by (error_type) (rate(langsmith_redis_errors_total{{namespace=~"{{ns}}",error_type!="unknown"}}{R}))', "{{error_type}}"),
    ), "short", "Per second, as LangSmith's own clients see Redis, by the types its client names "
       "(smith-go redisutil boundedErrorType). Not \"unknown\", every type it does not name: about 240 a "
       "second on an idle install, an empty read rather than a failure, and it buried the real ones."),
    Panel("Write path", "Ingest queues", "Ingestion tasks: pending, running, waiting for retry", (
        ('max by (namespace) (langsmith_asynq_ingestion_queue_pending{namespace=~"{ns}"})', "{{namespace}} pending"),
        ('max by (namespace) (langsmith_asynq_ingestion_queue_active{namespace=~"{ns}"})', "{{namespace}} running"),
        ('max by (namespace) (langsmith_asynq_ingestion_queue_retry{namespace=~"{ns}"})', "{{namespace}} retry"),
    ), "short", "Every platform-backend pod reports the same queue, so the maximum is the queue."),
    Panel("Write path", "Ingest queues", "Priority lane against the standard queue, pending", (
        ('max by (namespace) (langsmith_asynq_ingestion_vip_queue_pending{namespace=~"{ns}"})', "{{namespace}} priority"),
        ('max by (namespace) (langsmith_asynq_ingestion_queue_pending{namespace=~"{ns}"})', "{{namespace}} standard"),
    ), "short", "Workspaces on the priority lane are served first; a priority backlog means ingest-queue "
       "is short of slots for everyone."),
    Panel("Write path", "Ingest queues", "Feedback tasks: pending and waiting for a retry", (
        ('max by (namespace) (langsmith_asynq_feedback_queue_pending{namespace=~"{ns}"})', "{{namespace}} pending"),
        ('max by (namespace) (langsmith_asynq_feedback_queue_retry{namespace=~"{ns}"})', "{{namespace}} waiting for a retry"),
    ), "short", "Retries are usually feedback that arrived before its run; they hold the worker slots runs "
       "need."),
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
    Panel("Write path", "SmithDB ingestion", "Feedback writes per second", (
        (f'sum by (namespace) (rate(server_requests_duration_count{{namespace=~"{{ns}}",{FEEDBACK_WRITES}}}{R}))', "{{namespace}}"),
    ), "reqps", "Feedback reaches SmithDB through its query service, not its ingestion service."),
    Panel("Write path", "SmithDB ingestion", "Flushes that failed", (
        (f'sum by (level) (increase(ingest_flush_count{{namespace=~"{{ns}}",status="failure"}}{R}))', "{{level}}"),
    ), "short", "A failed flush is retried; repeated failures surface as SmithDB write failures."),

    # Read path
    Panel("Read path", "Queries", "Query requests by pool", (
        (f'sum by (pool) (' + by_pool(f'rate(server_requests_duration_count{{namespace=~"{{ns}}",{USER_READS}}}{R})') + ')', "{{pool}}"),
    ), "reqps", "Reads each query pool serves: query for the UI, stats-query for charts and counts, export, "
       "mutations and run-rules for automations."),
    Panel("Read path", "Queries", "Query requests by type (top 10)", (
        (f'topk(10, sum by (path) (rate(server_requests_duration_count{{namespace=~"{{ns}}",{SMITHDB_READS}}}{R})))', "{{path}}"),
    ), "reqps", "The busiest query endpoints."),
    Panel("Read path", "Queries", "Queries refused, by cause", (
        (f'sum (increase(query_admission_queue_rejections_total{{namespace=~"{{ns}}"}}{R}))', "admission queue full"),
        (f'sum (increase(query_fanout_limit_exceeded_total{{namespace=~"{{ns}}"}}{R}))', "scan fanout limit"),
    ), "short", "Reads SmithDB refused before running them. A full admission queue is too few query pods; the "
       "fanout limit, too many segments waiting for compaction.", empty_is_zero=True),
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
    ), "bytes", "One heavy query can OOM a query pod at low CPU; route heavy reads to stats-query."),

    # Read path: API
    Panel("Read path", "API", "API errors by service", (
        (f'sum by (app_name) (rate(langsmith_http_responses_total{{namespace=~"{{ns}}",status_code=~"5.."}}{R}))', "{{app_name}}"),
    ), "reqps", "5xx responses per second from backend, platform-backend, playground and host-backend.", empty_is_zero=True),
    Panel("Read path", "API", "API latency, p95, by service", (
        (f'histogram_quantile(0.95, sum by (app_name, le) (rate(langsmith_http_requests_latency_seconds_bucket{{namespace=~"{{ns}}"}}{R})))',
         "{{app_name}}"),
    ), "s", "Across every route of each service; the write path breaks ingest out by route."),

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
    Panel("Stores", "Metastore", "LangSmith's Postgres connections, used and idle, mean", (
        (f'sum by (namespace) (rate(langsmith_pg_pool_used_sum{{namespace=~"{{ns}}"}}{R})) / sum by (namespace) (rate(langsmith_pg_pool_used_count{{namespace=~"{{ns}}"}}{R}))',
         "{{namespace}} used"),
        (f'sum by (namespace) (rate(langsmith_pg_pool_idle_sum{{namespace=~"{{ns}}"}}{R})) / sum by (namespace) (rate(langsmith_pg_pool_idle_count{{namespace=~"{{ns}}"}}{R}))',
         "{{namespace}} idle"),
    ), "short", "The Python services' pool, sampled as histograms: used near used plus idle is a pool at its size. "
       "A query on the bare name finds nothing; only its _sum and _count exist."),
    Panel("Stores", "Metastore", "In-cluster Postgres memory of its limit", (
        ('max by (namespace) (max by (namespace, pod, container) (container_memory_working_set_bytes{namespace=~"{ns}",pod=~".*postgres.*",container!=""})'
         ' / max by (namespace, pod, container) (kube_pod_container_resource_limits{namespace=~"{ns}",pod=~".*postgres.*",resource="memory"}))',
         "{{namespace}}"),
    ), "percentunit", "A managed database reports its memory in its cloud's metrics instead."),
    Panel("Stores", "Metastore", "Database size", (
        ('max by (datname) (pg_database_size_bytes{namespace=~"{ns}",datname!~"template.*"})', "{{datname}}"),
    ), "bytes", "Each database's size, from postgres_exporter: in-cluster or managed alike. Compare with "
       "the volume or the instance's storage."),
    Panel("Stores", "Object store", "Object store errors by operation", (
        (f'100 * sum by (op) (rate(object_store_op_duration_count{{namespace=~"{{ns}}",result!~"success|canceled"}}{R}))'
         f' / (sum by (op) (rate(object_store_op_duration_count{{namespace=~"{{ns}}"}}{R})) > 0)', "{{op}}"),
    ), "percent", "Which operation fails: puts point at write permissions or the KMS key, gets at reads.",
       empty_is_zero=True),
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

    # Agents
    Panel("Agents", "Runs", "Runs waiting and running, by product", (
        ('max by (product) (' + by_product(f'lg_api_num_pending_runs{{namespace=~"{{ns}}",{AGENT_PODS}}}') + ')', "{{product}} waiting"),
        ('max by (product) (' + by_product(f'lg_api_num_running_runs{{namespace=~"{{ns}}",{AGENT_PODS}}}') + ')', "{{product}} running"),
    ), "short", "polly is Chat, insights is Insights and Engine. Runs waiting that grow while running stays flat is a "
       "worker shortage."),
    Panel("Agents", "Runs", "Workers busy and available, by product", (
        ('sum by (product) (' + by_product(f'lg_api_workers_active{{namespace=~"{{ns}}",{AGENT_PODS}}}') + ')', "{{product}} busy"),
        ('sum by (product) (' + by_product(f'lg_api_workers_max{{namespace=~"{{ns}}",{AGENT_PODS}}}') + ')', "{{product}} maximum"),
    ), "short", "Workers across every queue pod of the product."),
    Panel("Agents", "Runs", "Run wait before start, p95, by product", (
        ('histogram_quantile(0.95, sum by (product, le) (' + by_product(f'rate(lg_api_run_queue_wait_time_1st_attempt_bucket{{namespace=~"{{ns}}",{AGENT_PODS}}}{R})') + ')) / 1000',
         "{{product}}"),
    ), "s", "From a run's creation to its first attempt starting."),
    Panel("Agents", "API", "Agent API requests by product and status", (
        ('sum by (product, status) (' + by_product(f'rate(lg_api_http_requests_total{{namespace=~"{{ns}}",{AGENT_PODS}}}{R})') + ')',
         "{{product}} {{status}}"),
    ), "reqps", "Requests each product's api-server answered."),
    Panel("Agents", "API", "Database and Redis connections in use, by product", (
        ('sum by (product) (' + by_product(f'lg_api_pg_pool_size{{namespace=~"{{ns}}",{AGENT_PODS}}}') + ') - sum by (product) ('
         + by_product(f'lg_api_pg_pool_available{{namespace=~"{{ns}}",{AGENT_PODS}}}') + ')', "{{product}} Postgres"),
        ('sum by (product) (' + by_product(f'lg_api_redis_pool_size{{namespace=~"{{ns}}",{AGENT_PODS}}}') + ') - sum by (product) ('
         + by_product(f'lg_api_redis_pool_available{{namespace=~"{{ns}}",{AGENT_PODS}}}') + ')', "{{product}} Redis"),
    ), "short", "Connections checked out of each product's pools; at the pool's maximum, requests queue for one."),

    # Egress
    Panel("Egress", "LangChain", "Usage report batches that failed, by reporter", (
        (f'sum(increase(langsmith_usage_report_batches_failed_total{{namespace=~"{{ns}}"}}{R}))', "LangSmith usage"),
        (f'sum(increase(langsmith_sandbox_usage_report_batches_failed_total{{namespace=~"{{ns}}"}}{R}))', "sandbox usage"),
        (f'sum(increase(langsmith_sandbox_usage_upload_batches_failed_total{{namespace=~"{{ns}}"}}{R}))', "sandbox upload"),
        (f'sum(increase(langsmith_issues_agent_usage_report_batches_failed_total{{namespace=~"{{ns}}"}}{R}))', "Engine usage"),
    ), "short", "Each failure is a batch that did not reach beacon; it is retried.", empty_is_zero=True),
    Panel("Egress", "LangChain", "Usage report rows sent", (
        (f'sum(rate(langsmith_usage_report_rows_sent_total{{namespace=~"{{ns}}"}}{R}))', "LangSmith usage"),
        (f'sum(rate(langsmith_sandbox_usage_report_rows_sent_total{{namespace=~"{{ns}}"}}{R}))', "sandbox usage"),
        (f'sum(rate(langsmith_issues_agent_usage_report_rows_sent_total{{namespace=~"{{ns}}"}}{R}))', "Engine usage"),
    ), "short", "Rows per second reaching beacon: the proof the route works."),
    Panel("Egress", "Tools", "Tool server calls by server and status", (
        (f'topk(8, sum by (server, status_code) (rate(langsmith_managed_tools_mcp_calls_total{{namespace=~"{{ns}}"}}{R})))',
         "{{server}} {{status_code}}"),
    ), "reqps", "MCP calls through the tool gateway in platform-backend."),
    Panel("Egress", "Tools", "OpenAPI tool calls by status class", (
        (f'sum by (status_class) (rate(langsmith_managed_tools_openapi_calls_total{{namespace=~"{{ns}}"}}{R}))', "{{status_class}}"),
    ), "reqps", "Calls to OpenAPI tool servers, by the upstream's answer."),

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
         ' / max by (horizontalpodautoscaler) (kube_horizontalpodautoscaler_spec_max_replicas{namespace=~"{ns}"})'
         ' and on (horizontalpodautoscaler) (max by (horizontalpodautoscaler) (kube_horizontalpodautoscaler_spec_max_replicas{namespace=~"{ns}"})'
         ' > max by (horizontalpodautoscaler) (kube_horizontalpodautoscaler_spec_min_replicas{namespace=~"{ns}"}))',
         "{{horizontalpodautoscaler}}"),
    ), "percentunit", "At 100% an autoscaler can add nothing. Only those that can grow: one pinned at its minimum is always at 100%."),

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

PANELS += tuple(panel for tab, section, component, _ in COMPONENT_PODS
                for panel in component_pods(tab, section, component))

# Where a tab's sections are not in the order their signals and panels first name them: each component's
# pods after the step they serve.
SECTION_ORDER = {
    "Write path": ("Data loss", "API and Redis", "Ingest queues", "Ingest pods", "SmithDB ingestion",
                   "SmithDB ingestion pods", "SmithDB cluster manager"),
}

# Signals whose graphs a tab repeats, with their levels, after its own panels.
REPEATS = {"Scaling": ("redis-hours-to-full", "compaction-workers-saturated", "autoscaler-at-max")}
