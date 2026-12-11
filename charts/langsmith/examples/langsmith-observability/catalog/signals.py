"""Signals: one entry is one health tile, one graph with its levels, and (with a critical level) one alert.

Sources, credited where each signal came from:
- LangSmith's recommended SmithDB alerts (docs, self-host-smithdb-alerts; Steffen Hausmann), whose
  numbered anchors every imported Datadog dashboard links to, so `docs` keeps them verbatim.
- LangSmith Lite's health signals (langchain-ai/terraform modules/lite, install/health.yaml), measured
  on boxes on bare metal and three clouds.
- Dave Stampfli's AKS monitoring kit and load test (2026-11-04): compaction age and capacity, scrape
  health, and ingest-queue's concurrency as the first ceiling.
- Field incidents, 2026-10 to 2026-12: Redis eviction and query pods OOM-killed at low CPU, an ingest
  backlog and CPU throttling, writes retried behind a KMS denial, and an autoscaler
  that never scaled).

`{ns}` in an expression is the namespace selector: the dashboard's Namespace(s) picker, `.+` in the
generic rule files, and the release's namespace in the chart's PrometheusRule. Every expression groups
by namespace, so one alert and one graph line is one installation, and one Grafana can watch many.
"""
from dataclasses import dataclass

DOCS = "https://docs.langchain.com/langsmith/self-host-smithdb-alerts"
LANGSMITH_DOCS = "https://docs.langchain.com/langsmith/"
# The public docs for each part of the dashboard, a tab or a tab's section: the hover of every panel there and
# its tab's introduction link them, so a person reading a panel reaches LangChain's own guidance in one click.
# A section's own pages come first; the tab's follow. check_links.py --online holds every page and anchor.
GUIDES = {
    "Overview": (("Monitor self-hosted LangSmith", "self-host-observability-dashboards"),
                 ("SmithDB's recommended alerts", "self-host-smithdb-alerts")),
    "Write path": (("Scale the write path", "self-host-scale#trace-ingestion-write-path"),
                   ("Ingestion falls behind", "self-host-smithdb-common-issues#langsmith-ingestion-falls-behind")),
    ("Write path", "API and Redis"): (("Redis for LangSmith", "self-host-external-redis"),),
    ("Write path", "SmithDB ingestion"): (("Writes to SmithDB fail or are slow", "self-host-smithdb-common-issues#writes-to-smithdb-fail-or-are-slow"),),
    "Read path": (("Scale the read path", "self-host-scale#trace-querying-read-path"),
                  ("Queries get slow", "self-host-smithdb-common-issues#compaction-falls-behind-and-queries-get-slow")),
    "Compaction": (("Compaction falls behind", "self-host-smithdb-common-issues#compaction-falls-behind-and-queries-get-slow"),
                   ("SmithDB's architecture", "self-host-smithdb-architecture")),
    "Stores": (("SmithDB's infrastructure", "self-host-smithdb-infrastructure"),),
    ("Stores", "ClickHouse"): (("External ClickHouse", "self-host-external-clickhouse"),),
    ("Stores", "Metastore"): (("The metastore runs out of capacity", "self-host-smithdb-common-issues#the-metastore-runs-out-of-capacity"),
                              ("Metastore capacity", "self-host-smithdb-scale#metastore-capacity")),
    ("Stores", "Volumes"): (("Data retention", "self-host-ttl"),),
    ("Stores", "Object store"): (("Blob storage", "self-host-blob-storage"),),
    "Agents": (("Agent Server metrics", "self-hosted-agent-server-metrics"),
               ("Insights and Chat on self-hosted", "self-host-insights-chat"),
               ("Fleet on self-hosted", "enable-self-hosted-fleet")),
    "Egress": (("What LangSmith sends out", "self-host-egress"),),
    ("Egress", "Certificates"): (("Custom TLS certificates", "self-host-custom-tls-certificates"),),
    "Resources": (("Default requests, limits and autoscaling", "self-host-scale#default-resource-requests-and-limits"),
                  ("Autoscaling overrides", "self-hosted-autoscaling-overrides")),
    "Scaling": (("Scale LangSmith", "self-host-scale"), ("Scale SmithDB", "self-host-smithdb-scale")),
}


def guides(tab, section=None):
    """The public docs for a tab, or a section of it: the section's own first, then the tab's."""
    pages = GUIDES.get((tab, section), ()) + GUIDES.get(tab, ())
    return [(title, LANGSMITH_DOCS + path) for title, path in pages]

REFERENCE = "https://github.com/langchain-ai/helm/blob/main/charts/langsmith/examples/langsmith-observability/SIGNALS.md"

# What each requirement means for collection; the README and SIGNALS.md print this table.
NEEDS = {
    "langsmith": "LangSmith service metrics: platform-backend (1986) and ingest-queue (1989)",
    "smithdb": "SmithDB metrics from every SmithDB workload (the chart's default critical export set)",
    "kube-state-metrics": "kube-state-metrics: deployments, pods, restarts, autoscalers",
    "kubelet": "the kubelet's cAdvisor and volume statistics: container memory, CPU, PVC usage",
    "redis-exporter": "redis_exporter pointed at LangSmith's Redis, running in the LangSmith namespace",
    "postgres-exporter": "postgres_exporter pointed at SmithDB's metastore, running in the LangSmith namespace",
    "agent-server": "the LangGraph API server's metrics: each product's api-server and queue pods",
    "cert-manager": "cert-manager's controller metrics, where it issues the installation's certificates",
    "clickhouse": "ClickHouse's own metrics endpoint (the chart's ch-metrics port), where ClickHouse still runs",
}

# The namespaces LangSmith runs in: platform-backend runs in every installation, scraped or not; these
# metrics come only from LangSmith; and the bare-metal module runs its stores in a data namespace of their
# own, by these names in either runtime (its datastores chart). A shared cluster's other namespaces
# (OpenShift's own among them) are not installations: the dashboard's picker lists only these, and rules
# over every namespace join them. Managed stores have no pods here, and in-chart ones share the release's.
LANGSMITH_NAMESPACES = ('count by (namespace) (kube_deployment_spec_replicas{deployment=~".+-platform-backend"})'
                        ' or count by (namespace) ({__name__=~"langsmith_asynq_ingestion_queue_pending'
                        '|sys_jemalloc_resident_bytes|langsmith_sandbox_host_live_sandboxes"})'
                        ' or count by (namespace) (kube_pod_info{pod=~"(postgres-(langsmith|smithdb)|redis-(langsmith|juicefs)|rustfs)-.+"})')

TABS = ("Overview", "Write path", "Read path", "Compaction", "Stores", "Agents", "Egress", "Resources", "Scaling")
# Tabs whose workloads a release may not run (Chat, Insights and Engine, Fleet are switched in the chart):
# Grafana hides them, and their Overview row, where the release does not run them.
OPTIONAL_TABS = ("Agents",)
# Sections of a tab the same way: ClickHouse runs only until an installation has moved to SmithDB, and a
# row of "No data" on one that never ran it read as a missing scrape (reed-lab, 2026-12-11).
OPTIONAL_SECTIONS = ("ClickHouse",)

RUN_TASKS = "persist_run_or_parent|persist_batched_runs|upgrade_batched_runs|otel_rootless_topology"
# chi route patterns of the trace ingest endpoints, with or without the /api/v1 prefix.
INGEST_PATHS = "(/api)?(/v1)?/runs(/batch|/multipart|/.run_id.)?"
SMITHDB_WRITES = 'type="grpc",path=~"(?i)/ingestion\\\\.ingestionservice/.*"'
SMITHDB_READS = 'path=~"(?i)/query\\\\.queryservice/.*"'
# Chat (polly), Insights and Engine (insights) and Fleet run the LangGraph API server as
# <release>-standalone-<product>-{api-server,queue} pods; the product is read off the pod name, which
# every scrape method keeps.
AGENT_PODS = 'pod=~".*-standalone-[a-z]+-(api-server|queue)-.*"'


def by_product(expr):
    return f'label_replace({expr}, "product", "$1", "pod", ".*-standalone-([a-z]+)-(api-server|queue)-.*")'


# SmithDB's read pools (query, stats-query, export, mutations, run-rules), read off the pod name. A query
# signal summed over every pool averaged one failing pool away; the Datadog tab already split them.
def by_pool(expr):
    return f'label_replace({expr}, "pool", "$1", "pod", ".*-smithdb-(query|stats-query|export|mutations|run-rules)-.*")'


# What LangSmith reports to LangChain (beacon): usage for billing, from platform-backend, sandboxes and
# Engine. A failed batch means the cluster cannot reach beacon, the same route the licence check takes.
USAGE_FAILURES = "langsmith_(usage_report|sandbox_usage_report|sandbox_usage_upload|issues_agent_usage_report)_batches_failed_total"


@dataclass(frozen=True)
class Signal:
    id: str
    tab: str
    section: str
    title: str
    expr: str
    unit: str
    action: str
    credit: str
    needs: tuple
    warn: float = None
    crit: float = None
    # Levels are reached at or above the value; `below` reverses that (hours of Redis headroom left).
    below: bool = False
    for_: str = "0m"
    # urgent: runs are lost or users see errors now. non-urgent: respond within a working day.
    severity: str = "non-urgent"
    # The anchor of the matching alert on the docs page; the alert's runbook link.
    docs: str = None
    # Healthy is an empty result (no error series yet, or `unless` matched nothing): the tile reads 0.
    zero_when_absent: bool = False
    # The missing series is itself the failure: the alert fires on no data.
    no_data: bool = False
    # A minimum the alert also requires, so a few failures at little traffic do not page.
    guard: str = None

    @property
    def alerting(self):
        return self.crit is not None

    @property
    def runbook(self):
        return f"{DOCS}#{self.docs}" if self.docs else f"{REFERENCE}#{self.id}"


SIGNALS = (
    # Overview: collection
    Signal("targets-down", "Overview", "Collection", "Metrics targets down",
      'sum by (namespace) (up{namespace=~"{ns}"} == bool 0)',
      "short", "A pod's metrics endpoint stopped answering. Usually a NetworkPolicy that blocks the scraper, "
      "or a pod that restarts. Every other signal of that pod goes quiet with it.",
      "Dave Stampfli's AKS kit", ("langsmith",), crit=1, for_="5m", severity="urgent"),
    Signal("metrics-missing", "Overview", "Collection", "Components running without metrics",
      # A Deployment's pod (its ReplicaSet hash and suffix): the bare-metal module's metastore is the
      # StatefulSet pod postgres-smithdb-0, which exports no SmithDB metric and read as one missing.
      'count by (namespace) (kube_pod_status_phase{namespace=~"{ns}",pod=~".+-smithdb-[a-z-]+-[a-z0-9]+-[a-z0-9]{5}",phase="Running"} == 1)'
      ' unless on (namespace) count by (namespace) (sys_jemalloc_resident_bytes{namespace=~"{ns}"})'
      ' or count by (namespace) (kube_pod_status_phase{namespace=~"{ns}",pod=~".*-platform-backend-.*",phase="Running"} == 1)'
      ' unless on (namespace) count by (namespace) (langsmith_asynq_ingestion_queue_pending{namespace=~"{ns}"})',
      "short", "SmithDB or platform-backend runs but no metric of it arrives: the collection settings were "
      "not applied, or the scraper cannot reach the pods. Until fixed, this dashboard cannot see them.",
      "The bundle's 'check scraper health before reading an empty panel'", ("kube-state-metrics",),
      crit=1, for_="10m", severity="urgent", zero_when_absent=True),

    # Write path: data loss
    Signal("runs-lost", "Write path", "Data loss", "Runs lost: ingestion tasks out of retries",
      'ceil(sum by (namespace) (increase(langsmith_ingest_task_failures_total{namespace=~"{ns}",'
      f'task=~"{RUN_TASKS}",attempt="12"}}[15m])))',
      "short", "Runs are lost: writes have failed for about 2.5 hours. Read smithdb's and ingest-queue's logs.",
      "Alert 1", ("langsmith",), crit=1, severity="urgent", docs="1-runs-are-lost", zero_when_absent=True),
    Signal("redis-evictions", "Write path", "Data loss", "Runs lost: Redis evicted keys",
      'ceil(sum by (namespace) (increase(redis_evicted_keys_total{namespace=~"{ns}"}[15m])))',
      "short", "Redis dropped payloads before ingest-queue read them. Give Redis more memory, or ingest "
      "faster; one installation lost runs this way without an error anywhere.",
      "Alert 1; a production installation, 2026-11", ("redis-exporter",), crit=1, severity="urgent", docs="1-runs-are-lost",
      zero_when_absent=True),
    Signal("feedback-lost", "Write path", "Data loss", "Feedback lost: tasks out of retries",
      'ceil(sum by (namespace) ('
      'increase(langsmith_ingest_task_failures_total{namespace=~"{ns}",task="persist_batched_feedbacks",attempt="12"}[15m])'
      ' or increase(langsmith_ingest_task_failures_total{namespace=~"{ns}",'
      'task=~"smithdb_feedback_mutation|coalesced_smithdb_feedbacks",attempt="25"}[15m])))',
      "short", "Feedback is lost. Often feedback that arrives before its run is written; read ingest-queue's logs.",
      "Alert 2; a feedback retry loop in production, 2026-11", ("langsmith",), crit=1, severity="urgent",
      docs="2-feedback-is-lost", zero_when_absent=True),

    # Write path: API and Redis
    Signal("ingest-api-errors", "Write path", "API and Redis", "Ingest API errors (5xx)",
      '100 * sum by (namespace) (rate(langsmith_http_responses_total{namespace=~"{ns}",method=~"POST|PATCH",'
      f'path=~"{INGEST_PATHS}",status_code=~"5.."}}[5m]))'
      ' / sum by (namespace) (rate(langsmith_http_responses_total{namespace=~"{ns}",method=~"POST|PATCH",'
      f'path=~"{INGEST_PATHS}"}}[5m]))',
      "percent", "Clients cannot send traces and retry. Redis down or full is the usual cause (every "
      "request's auth lookup reads it); then platform-backend's logs.",
      "Dave Stampfli's load test: Redis OOM-killed, every request 500", ("langsmith",),
      warn=1, crit=5, for_="10m", severity="urgent",
      guard='sum by (namespace) (increase(langsmith_http_responses_total{namespace=~"{ns}",method=~"POST|PATCH",'
            f'path=~"{INGEST_PATHS}",status_code=~"5.."}}[10m])) >= 50', zero_when_absent=True),
    Signal("ingest-api-latency", "Write path", "API and Redis", "Ingest API latency, p99",
      'histogram_quantile(0.99, sum by (namespace, le) (rate(langsmith_http_requests_latency_seconds_bucket{'
      f'namespace=~"{{ns}}",method=~"POST|PATCH",path=~"{INGEST_PATHS}"}}[5m])))',
      "s", "Accepting a trace should take well under a second; slow accepts hold SDK clients. Read Redis's "
      "latency and platform-backend's CPU.", "Ben Nagengast's instance-health API latency (langchainplus#63910's routes)",
      ("langsmith",), warn=5, for_="10m"),
    Signal("redis-memory", "Write path", "API and Redis", "Redis memory of maxmemory",
      '100 * max by (namespace) (redis_memory_used_bytes{namespace=~"{ns}"})'
      ' / max by (namespace) (redis_memory_max_bytes{namespace=~"{ns}"} > 0)',
      "percent", "Redis holds every run's payload until its expiry (6 hours by default), so memory grows with "
      "throughput. Full, it refuses or evicts runs. Find why ingest is behind before adding memory.",
      "Alert 4; two production installations; Dave Stampfli's load test", ("redis-exporter",),
      warn=80, crit=90, for_="10m", severity="urgent", docs="4-redis-is-almost-full"),
    Signal("redis-hours-to-full", "Write path", "API and Redis", "Redis hours to full at the last hour's growth",
      '(max by (namespace) (redis_memory_max_bytes{namespace=~"{ns}"} > 0)'
      ' - max by (namespace) (redis_memory_used_bytes{namespace=~"{ns}"}))'
      ' / (max by (namespace) (deriv(redis_memory_used_bytes{namespace=~"{ns}"}[1h])) > 0) / 3600',
      "h", "At the current growth Redis fills in this many hours. Growth flattens once the run expiry "
      "window is full; growth that does not flatten is a backlog.",
      "Dave Stampfli's Redis sizing (1.9 KB a run for 6 hours on 0.17)", ("redis-exporter",),
      warn=12, crit=3, below=True, for_="30m"),
    Signal("redis-cpu", "Write path", "API and Redis", "Redis CPU, of the one core it runs commands on",
      '100 * max by (namespace) (rate(redis_cpu_user_seconds_total{namespace=~"{ns}"}[5m])'
      ' + rate(redis_cpu_sys_seconds_total{namespace=~"{ns}"}[5m]))',
      "percent", "Redis runs every command on one thread; near a full core, every queue operation and auth "
      "lookup waits. Raise its CPU limit to at least 2, or ingest in larger batches.",
      "The bare-metal module's Redis sizing (throttled in 25% of periods at 1 CPU); Mission Control's Redis "
      "probe", ("redis-exporter",), warn=80, for_="15m"),
    Signal("redis-client-errors", "Write path", "API and Redis", "LangSmith's Redis errors per second",
      'sum by (namespace) (rate(langsmith_redis_errors_total{namespace=~"{ns}",error_type=~"timeout|network|err"}[5m]))',
      "short", "LangSmith's own view of Redis, with no exporter: timeouts and refused commands.",
      "Datadog SmithDB tab, Redis section", ("langsmith",), zero_when_absent=True),

    # Write path: queues
    Signal("backlog-age", "Write path", "Ingest queues", "Oldest waiting ingestion task",
      'max by (namespace) (langsmith_asynq_queue_latency_seconds{namespace=~"{ns}",queue=~"ingestion.*"})',
      "s", "Runs wait in Redis near their expiry. If ingest-queue's tasks run flat out, add replicas; if each "
      "task is slow, read SmithDB's write latency.",
      "Alert 3; a KMS denial and a write backlog in production", ("langsmith",),
      warn=600, crit=1800, for_="5m", severity="urgent", docs="3-the-ingestion-backlog-gets-old"),
    Signal("backlog-retries", "Write path", "Ingest queues", "Ingestion tasks waiting for a retry",
      'max by (namespace) (langsmith_asynq_ingestion_queue_retry{namespace=~"{ns}"})',
      "short", "Writes fail and are retried. Read ingest-queue's and smithdb's logs; one installation's grew from "
      "6,112 to 16,304 behind one missing KMS permission.",
      "Alert 3; a production installation, 2026-12", ("langsmith",),
      warn=100, crit=1000, for_="30m", severity="urgent", docs="3-the-ingestion-backlog-gets-old"),
    Signal("feedback-backlog-age", "Write path", "Ingest queues", "Oldest waiting feedback task",
      'max by (namespace) (langsmith_asynq_queue_latency_seconds{namespace=~"{ns}",queue="feedback"})',
      "s", "Feedback waits; its retries hold the worker slots runs need. Feedback before its run is the "
      "usual cause.", "A feedback retry loop in production, 2026-11", ("langsmith",),
      warn=600, crit=1800, for_="15m", zero_when_absent=True),

    # Write path: SmithDB ingestion
    Signal("smithdb-write-failures", "Write path", "SmithDB ingestion", "SmithDB writes that failed",
      f'100 * sum by (namespace) (increase(server_requests_duration_count{{namespace=~"{{ns}}",{SMITHDB_WRITES},status!="0"}}[15m]))'
      f' / sum by (namespace) (increase(server_requests_duration_count{{namespace=~"{{ns}}",{SMITHDB_WRITES}}}[15m]))',
      "percent", "SmithDB cannot make data durable. Check the object store's credentials and the metastore.",
      "Alert 5", ("smithdb",), warn=1, crit=5, for_="15m", severity="urgent", docs="5-writes-fail",
      guard=f'sum by (namespace) (increase(server_requests_duration_count{{namespace=~"{{ns}}",{SMITHDB_WRITES},status!="0"}}[15m])) >= 50', zero_when_absent=True),
    Signal("slow-writes", "Write path", "SmithDB ingestion", "SmithDB write latency, median",
      'histogram_quantile(0.5, sum by (namespace, le) (rate(ingest_batch_latency_bucket{namespace=~"{ns}"}[15m])))',
      "s", "A write waits for its flush: healthy is the flush interval plus about 0.2 s. Slow writes come "
      "before a backlog; check the object store's latency and the metastore.",
      "Alert 8", ("smithdb",), warn=1.6, crit=2, for_="15m", docs="8-writes-are-slow"),
    Signal("object-store-latency", "Write path", "SmithDB ingestion", "Object store operation time, mean",
      'sum by (namespace) (rate(object_store_op_duration_sum{namespace=~"{ns}"}[15m]))'
      ' / sum by (namespace) (rate(object_store_op_duration_count{namespace=~"{ns}"}[15m]))',
      "s", "Each flush writes its objects one after another, so this sets how fast ingest drains. Local NVMe "
      "takes 3 to 5 ms; a cloud object store tens of milliseconds. Compare with your store's own baseline.",
      "LangSmith Lite (SIZING.md, The disk)", ("smithdb",)),
    Signal("segments-not-draining", "Write path", "SmithDB ingestion", "Segments waiting: rise of the low point in 30 minutes",
      # A falling pile read as a negative rise on the tile (local Grafana, 2026-12-10); it is healthy.
      'clamp_min(min by (namespace) (min_over_time((sum by (namespace) (ingest_pending_segment_entry_count{namespace=~"{ns}",level="L1"}))[10m:1m]))'
      ' - min by (namespace) (min_over_time((sum by (namespace) (ingest_pending_segment_entry_count{namespace=~"{ns}",level="L1"}))[10m:1m] offset 30m)), 0)',
      "short", "Merges are not keeping up with ingest, and every read scans the pile. Check the object store "
      "and SmithDB ingestion's CPU.", "LangSmith Lite", ("smithdb",), warn=100, crit=200, for_="30m"),

    # Read path
    Signal("api-errors", "Read path", "API", "API errors users see (5xx), every service",
      '100 * sum by (namespace) (rate(langsmith_http_responses_total{namespace=~"{ns}",status_code=~"5.."}[5m]))'
      ' / sum by (namespace) (rate(langsmith_http_responses_total{namespace=~"{ns}"}[5m]))',
      "percent", "The UI and API answer with errors. The breakdown names the service; its logs name the cause. "
      "Ingest's own errors are on the write path.",
      "Romain Priour's guidance: alert on every service's HTTP errors, 2026-03", ("langsmith",),
      warn=1, crit=5, for_="10m", severity="urgent",
      guard='sum by (namespace) (increase(langsmith_http_responses_total{namespace=~"{ns}",status_code=~"5.."}[10m])) >= 50',
      zero_when_absent=True),
    Signal("query-failures", "Read path", "Queries", "SmithDB queries that failed, worst pool",
      '100 * max by (namespace) (sum by (namespace, pool) (' + by_pool(f'increase(server_requests_duration_count{{namespace=~"{{ns}}",{SMITHDB_READS},status=~"2|4|8|13|14|15|error|timeout"}}[15m])') + ')'
      ' / sum by (namespace, pool) (' + by_pool(f'increase(server_requests_duration_count{{namespace=~"{{ns}}",{SMITHDB_READS}}}[15m])') + '))',
      "percent", "Users see errors or empty pages. The breakdown names the pool; usually slow queries first: "
      "check compaction and that pool's memory.", "Alert 6", ("smithdb",), warn=5, crit=10, for_="15m", severity="urgent", docs="6-queries-fail", zero_when_absent=True),
    Signal("slow-queries", "Read path", "Queries", "SmithDB query latency, p95, slowest pool",
      'max by (namespace) (histogram_quantile(0.95, sum by (namespace, pool, le) (' + by_pool('rate(server_requests_duration_bucket{namespace=~"{ns}",'
      f'{SMITHDB_READS},path!~"(?i).*/(ingestfeedback|deleteruns)"}}[15m])') + ')))',
      "s", "Pages load slowly. Usually compaction is behind; cheaper to fix early.",
      "Alert 9", ("smithdb",), warn=10, crit=20, for_="15m", docs="9-queries-are-slow"),
    Signal("reads-refused", "Read path", "Queries", "Reads refused for scan fanout",
      'ceil(sum by (namespace) (increase(query_fanout_limit_exceeded_total{namespace=~"{ns}"}[10m])))',
      "short", "A query would scan more than the partition limit: segments waiting for their merge, or one "
      "query across many projects. Ask per project; raising the limit trades refusals for memory.",
      "LangSmith Lite", ("smithdb",), warn=1, crit=50, for_="10m", zero_when_absent=True),
    Signal("admission-rejections", "Read path", "Queries", "Queries rejected by a full admission queue",
      'ceil(sum by (namespace) (increase(query_admission_queue_rejections_total{namespace=~"{ns}"}[10m])))',
      "short", "Query pods turn work away. More query replicas, or a separate stats-query pool for heavy reads.",
      "Datadog SmithDB tab; separate query pools in production, 2026-11", ("smithdb",), warn=1, zero_when_absent=True),

    # Compaction
    Signal("compaction-backlog", "Compaction", "Queue", "Compaction jobs pending",
      'sum by (namespace) (compaction_queue_job_count{namespace=~"{ns}",status="pending"})',
      "short", "Reads scan more segments each day. Add compaction workers or their CPU. A v0.18 upgrade "
      "rebuilds a lookup table and runs high for 7 to 10 days on purpose.",
      "Alert 10", ("smithdb",), crit=1000, for_="2h", docs="10-compaction-falls-behind"),
    Signal("compaction-oldest-age", "Compaction", "Queue", "Oldest pending compaction job",
      'max by (namespace) (time() - (compaction_queue_oldest_pending_created_at_seconds{namespace=~"{ns}"} > 0))',
      "s", "Jobs wait instead of running: too few workers, or workers too small for the jobs (see jobs "
      "skipped for capacity).", "Dave Stampfli's AKS kit", ("smithdb",), warn=1800, crit=7200, for_="30m",
      docs="10-compaction-falls-behind"),
    Signal("compaction-stopped", "Compaction", "Queue", "Compaction stopped: jobs waiting, none running",
      '(sum by (namespace) (compaction_queue_job_count{namespace=~"{ns}",status="pending"}) > bool 0)'
      ' unless on (namespace) (sum by (namespace) (compaction_worker_running_tasks{namespace=~"{ns}"}) > 0)',
      "short", "Compaction makes no progress. Read the compaction workers' logs.",
      "Alert 11", ("smithdb",), crit=1, for_="30m", docs="11-compaction-stops-or-fails", zero_when_absent=True),
    Signal("compaction-failures", "Compaction", "Workers", "Compaction jobs that failed, worst kind",
      '100 * max by (namespace) (sum by (namespace, job_kind) (increase(compaction_job_completion{namespace=~"{ns}",'
      'status="failure",job_kind=~".*_compaction"}[1h])) / sum by (namespace, job_kind) (increase('
      'compaction_job_completion{namespace=~"{ns}",job_kind=~".*_compaction"}[1h])))',
      "percent", "One kind of job fails again and again, often too large for a worker's memory.",
      "Alert 11; a production installation, 2026-12", ("smithdb",), warn=20, crit=50, docs="11-compaction-stops-or-fails", zero_when_absent=True),
    Signal("compaction-workers-saturated", "Compaction", "Workers", "Compaction worker capacity in use",
      '100 * sum by (namespace) (compaction_worker_capacity_used{namespace=~"{ns}"})'
      ' / sum by (namespace) (compaction_worker_capacity_limit{namespace=~"{ns}"} > 0)',
      "percent", "Workers are full; jobs queue behind them. Add workers before the backlog grows.",
      "Dave Stampfli's AKS kit", ("smithdb",), warn=80, crit=90, for_="15m"),
    Signal("compaction-skipped-capacity", "Compaction", "Workers", "Jobs skipped: larger than a worker's free capacity",
      'ceil(sum by (namespace) (increase(compaction_queue_jobs_skipped_capacity{namespace=~"{ns}"}[15m])))',
      "short", "A job did not fit on any worker. Repeated skips mean workers too small for the data: raise "
      "their memory, not their count.", "Dave Stampfli's AKS kit", ("smithdb",), warn=1, zero_when_absent=True),

    # Stores
    Signal("clickhouse-parts", "Stores", "ClickHouse", "ClickHouse parts in the busiest partition",
      'max by (namespace) (ClickHouseAsyncMetrics_MaxPartCountForPartition{namespace=~"{ns}"})',
      "short", "At 300 parts in one partition ClickHouse refuses inserts and ingest stops. Merges are behind: "
      "check its disk and CPU. Only installations still writing to ClickHouse.",
      "Mission Control's ClickHouse probe (parts_to_throw_insert at 300)", ("clickhouse",),
      warn=200, crit=300, for_="5m", severity="urgent"),
    Signal("metastore-connections", "Stores", "Metastore", "Metastore connections of max_connections",
      '100 * sum by (namespace) (pg_stat_activity_count{namespace=~"{ns}"})'
      ' / max by (namespace) (pg_settings_max_connections{namespace=~"{ns}"})',
      "percent", "At the limit, writes fail. Raise max_connections, or run fewer SmithDB pods.",
      "Alert 7", ("postgres-exporter",), warn=80, crit=90, for_="5m", severity="urgent",
      docs="7-the-metastore-is-saturated"),
    Signal("metastore-cpu", "Stores", "Metastore", "In-cluster Postgres CPU of its limit",
      '100 * max by (namespace) (sum by (namespace, pod) (rate(container_cpu_usage_seconds_total{namespace=~"{ns}",'
      'pod=~".*postgres.*",container!=""}[15m])) / sum by (namespace, pod) (kube_pod_container_resource_limits{'
      'namespace=~"{ns}",pod=~".*postgres.*",resource="cpu"}))',
      "percent", "A slow metastore slows ingestion, queries and compaction at once. A managed database "
      "reports this in its cloud's metrics instead.", "Alert 7; LangSmith Lite", ("kubelet", "kube-state-metrics"),
      warn=60, crit=80, for_="15m", severity="urgent", docs="7-the-metastore-is-saturated"),
    Signal("volume-used", "Stores", "Volumes", "Fullest persistent volume",
      '100 * max by (namespace) (kubelet_volume_stats_used_bytes{namespace=~"{ns}"}'
      ' / kubelet_volume_stats_capacity_bytes{namespace=~"{ns}"})',
      "percent", "An in-cluster store (Postgres, Redis, ClickHouse) outgrew its volume. Grow the volume or "
      "shorten retention before it fills. Volumes on a node's own disk report nothing here; watch that disk.", "Alert 7 (storage); LangSmith Lite's data disk", ("kubelet",),
      warn=80, crit=90, for_="10m", severity="urgent", docs="7-the-metastore-is-saturated"),
    Signal("object-store-errors", "Stores", "Object store", "Object store operations that failed",
      '100 * sum by (namespace) (rate(object_store_op_duration_count{namespace=~"{ns}",result!~"success|canceled"}[15m]))'
      ' / sum by (namespace) (rate(object_store_op_duration_count{namespace=~"{ns}"}[15m]))',
      "percent", "SmithDB's reads or writes to the bucket fail: credentials, a KMS key policy, or throttling.",
      "A KMS denial in production; Dave Stampfli's AKS kit", ("smithdb",), warn=1, crit=5, for_="15m", zero_when_absent=True),

    # Agents: Chat, Insights and Engine, Fleet on the LangGraph API server
    Signal("agent-run-wait", "Agents", "Runs", "Agent runs waiting to start, p95",
      'histogram_quantile(0.95, sum by (namespace, le) (rate(lg_api_run_queue_wait_time_1st_attempt_bucket{'
      f'namespace=~"{{ns}}",{AGENT_PODS}}}[15m]))) / 1000',
      "s", "A run waits for a free worker before it starts: users wait for a Chat answer or an Insights report. "
      "Add queue replicas, or find the runs that hold workers.",
      "The LangGraph API server's run queue alert at 300 s (langgraph_api/metrics_otlp.py)", ("agent-server",),
      warn=60, crit=300, for_="10m", zero_when_absent=True),
    Signal("agent-workers-busy", "Agents", "Runs", "Agent workers busy, fullest product",
      '100 * max by (namespace) (sum by (namespace, product) (' + by_product(f'lg_api_workers_active{{namespace=~"{{ns}}",{AGENT_PODS}}}') + ')'
      ' / (sum by (namespace, product) (' + by_product(f'lg_api_workers_max{{namespace=~"{{ns}}",{AGENT_PODS}}}') + ') > 0))',
      "percent", "Every worker is running a run; the next one waits. Add queue replicas for that product.",
      "The Deployments page's worker metrics", ("agent-server",), warn=90, for_="15m"),
    Signal("agent-api-errors", "Agents", "API", "Agent API errors (5xx)",
      '100 * sum by (namespace) (rate(lg_api_http_requests_total{namespace=~"{ns}",status=~"5.."}[5m]))'
      ' / sum by (namespace) (rate(lg_api_http_requests_total{namespace=~"{ns}"}[5m]))',
      "percent", "Chat, Insights or Fleet answer with errors. The breakdown names the product; its api-server's "
      "logs name the cause, often its own Postgres or Redis.",
      "The Deployments page's HTTP metrics", ("agent-server",), warn=1, crit=5, for_="10m",
      guard='sum by (namespace) (increase(lg_api_http_requests_total{namespace=~"{ns}",status=~"5.."}[10m])) >= 50',
      zero_when_absent=True),
    Signal("agent-db-errors", "Agents", "API", "Agent database pool errors in 15 minutes",
      'ceil(sum by (namespace) (increase(lg_api_pg_pool_requests_errors_total{namespace=~"{ns}"}[15m])))',
      "short", "A product's api-server could not get a Postgres connection. Its own Postgres is down or full.",
      "The Deployments page's pool metrics", ("agent-server",), warn=1, zero_when_absent=True),

    # Egress: what LangSmith calls outside the cluster
    Signal("licence-check-failing", "Egress", "LangChain", "LangSmith cannot start: platform-backend exits on its licence check",
      'count by (namespace) (kube_pod_container_status_waiting_reason{namespace=~"{ns}",'
      'pod=~".*-platform-backend-.*",reason="CrashLoopBackOff"} == 1)',
      "short", "platform-backend verifies the licence with beacon.langchain.com at start and exits if it cannot; "
      "backend, ingest and every product fail behind it. kubectl logs --previous on platform-backend names the "
      "cause: an expired key (HTTP 403 from beacon) needs a new one in the config Secret; an unreachable "
      "beacon needs the proxy, the firewall, or TLS inspection fixed.",
      "A lab install whose key expired, 2026-12-10; a licence that expired in production, 2026-11",
      ("kube-state-metrics",), crit=1, for_="5m", severity="urgent", zero_when_absent=True),
    Signal("usage-reports-failing", "Egress", "LangChain", "Usage reports to LangChain that failed, last hour",
      f'ceil(sum by (namespace) (increase({{__name__=~"{USAGE_FAILURES}",namespace=~"{{ns}}"}}[1h])))',
      "short", "The cluster cannot reach beacon.langchain.com. The licence check takes the same route, and when "
      "it fails platform-backend and ingest-queue exit. Check the proxy, the firewall, and TLS inspection, "
      "which broke the licence check at two customers whose proxy re-signed beacon's certificate.",
      "A licence that expired in production, 2026-11; a TLS-inspecting proxy, 2026-11", ("langsmith",),
      warn=1, for_="1h", zero_when_absent=True),
    Signal("engine-licence-rejected", "Egress", "LangChain", "Engine usage refused by the licence, last hour",
      'ceil(sum by (namespace) (increase(langsmith_engine_lsi_usage_license_rejected_total{namespace=~"{ns}"}[1h])))',
      "short", "LangChain refused Engine's usage for this licence: Engine is not in it, or the key is wrong.",
      "Engine's usage reporter (smith-go engine/usage)", ("langsmith",), warn=1, zero_when_absent=True),
    Signal("tool-call-errors", "Egress", "Tools", "Tool server calls that failed (5xx)",
      '100 * sum by (namespace) (rate(langsmith_managed_tools_mcp_calls_total{namespace=~"{ns}",status_code=~"5.."}[15m]))'
      ' / sum by (namespace) (rate(langsmith_managed_tools_mcp_calls_total{namespace=~"{ns}"}[15m]))',
      "percent", "MCP servers that agents call through LangSmith's tool gateway fail. The breakdown names the "
      "server; it is usually the server or its credentials, not LangSmith.",
      "The tool gateway's own metrics (smith-go managedtools)", ("langsmith",), warn=5, for_="15m",
      zero_when_absent=True),

    # Resources
    Signal("no-pods", "Resources", "Pods", "Deployments with no available pod",
      'count by (namespace) ((kube_deployment_status_replicas_available{namespace=~"{ns}"} < 1)'
      ' unless on (namespace, deployment) (kube_deployment_spec_replicas{namespace=~"{ns}"} == 0))'
      ' or on (namespace) (0 * count by (namespace) (kube_deployment_spec_replicas{namespace=~"{ns}"}))',
      "short", "A component is down, and its own signals go quiet with it. kubectl get deploy shows which.",
      "Alert 12; LangSmith Lite (every deployment, not SmithDB's alone)", ("kube-state-metrics",),
      crit=1, for_="10m", severity="urgent", docs="12-a-component-has-no-pods", no_data=True),
    Signal("stores-down", "Resources", "Pods", "StatefulSets with no ready pod",
      'count by (namespace) ((kube_statefulset_status_replicas_ready{namespace=~"{ns}"} < 1)'
      ' unless on (namespace, statefulset) (kube_statefulset_replicas{namespace=~"{ns}"} == 0))'
      ' or on (namespace) (0 * count by (namespace) (kube_statefulset_replicas{namespace=~"{ns}"}))',
      "short", "An in-chart store is down: Redis, Postgres, ClickHouse or RustFS run as StatefulSets, which "
      "the deployments signal does not see. Everything that reads it fails next.",
      "Mission Control's workload_unavailable rule", ("kube-state-metrics",),
      crit=1, for_="5m", severity="urgent"),
    Signal("restarts", "Resources", "Pods", "Most restarts of one container in 30 minutes",
      'max by (namespace) (round(increase(kube_pod_container_status_restarts_total{namespace=~"{ns}"}[30m])))',
      "short", "Usually a container over its memory limit. The first sign a component is too small.",
      "Alert 13", ("kube-state-metrics",), warn=1, crit=3, docs="13-pods-restart-often"),
    Signal("oom-killed", "Resources", "Pods", "Containers OOM-killed in 30 minutes",
      'ceil(sum by (namespace) (increase(kube_pod_container_status_restarts_total{namespace=~"{ns}"}[30m])'
      ' * on (namespace, pod, container) group_left max by (namespace, pod, container)'
      ' (kube_pod_container_status_last_terminated_reason{namespace=~"{ns}",reason="OOMKilled"})))',
      "short", "A container ran out of memory. CPU autoscalers never react to this: one installation's query pods were "
      "OOM-killed at 7% CPU. Raise the memory limit, or scale on memory.",
      "A production installation, 2026-11", ("kube-state-metrics",), crit=1, zero_when_absent=True),
    Signal("pod-memory", "Resources", "Pods", "Memory of its limit, fullest container",
      '100 * max by (namespace) (max by (namespace, pod, container) (container_memory_working_set_bytes{'
      'namespace=~"{ns}",container!=""}) / max by (namespace, pod, container) (kube_pod_container_resource_limits{'
      'namespace=~"{ns}",resource="memory"}))',
      "percent", "A container near its limit is OOM-killed next. Raise its limit, or add replicas.",
      "LangSmith Lite; Dave Stampfli's AKS kit", ("kubelet", "kube-state-metrics"), warn=80, crit=95, for_="10m"),
    Signal("cpu-throttled", "Resources", "Pods", "CPU throttled, most throttled pod",
      '100 * max by (namespace) (sum by (namespace, pod) (rate(container_cpu_cfs_throttled_periods_total{namespace=~"{ns}"}[5m]))'
      ' / sum by (namespace, pod) (rate(container_cpu_cfs_periods_total{namespace=~"{ns}"}[5m])))',
      "percent", "A throttled Go pod stalls for the rest of its window. One installation's ingest-queue ran at a 1-CPU "
      "limit; raise the CPU limit of the pod that tops this.", "LangSmith Lite; a production installation", ("kubelet",)),
    # Only an autoscaler that can grow: one pinned at its minimum (a bare-metal design leaves no room) is always
    # at its maximum, and six of them read as six warnings on reed-lab with nothing under pressure (2026-12-11).
    Signal("autoscaler-at-max", "Resources", "Pods", "Autoscalers at their maximum",
      'count by (namespace) ((kube_horizontalpodautoscaler_status_current_replicas{namespace=~"{ns}"}'
      ' >= on (namespace, horizontalpodautoscaler) kube_horizontalpodautoscaler_spec_max_replicas{namespace=~"{ns}"})'
      ' and on (namespace, horizontalpodautoscaler) (kube_horizontalpodautoscaler_spec_max_replicas{namespace=~"{ns}"}'
      ' > on (namespace, horizontalpodautoscaler) kube_horizontalpodautoscaler_spec_min_replicas{namespace=~"{ns}"}))',
      "short", "An autoscaler cannot add pods. Raise its maximum, or the nodes behind it.",
      "Datadog SmithDB tab; an autoscaler that never scaled, in production", ("kube-state-metrics",), warn=1, for_="15m", zero_when_absent=True),

    # Resources: what stops a component before any of its own metrics can move
    Signal("pods-not-starting", "Resources", "Startup", "Containers that cannot start",
      'count by (namespace) (kube_pod_container_status_waiting_reason{namespace=~"{ns}",'
      'reason=~"CrashLoopBackOff|ImagePullBackOff|ErrImagePull|CreateContainerConfigError|CreateContainerError"} == 1)',
      "short", "A container crashes on start or never gets its image or its Secret. kubectl describe names "
      "the reason; a crash loop's logs name the cause. Insights and Chat exit on start when the licence check "
      "fails behind a TLS-inspecting proxy.",
      "Insights and Chat behind a TLS-inspecting proxy, 2026-11", ("kube-state-metrics",),
      crit=1, for_="10m", severity="urgent", zero_when_absent=True),
    Signal("pods-unschedulable", "Resources", "Startup", "Pods waiting for a node",
      'count by (namespace) (kube_pod_status_phase{namespace=~"{ns}",phase="Pending"} == 1)',
      "short", "No node has the CPU, memory or volume a pod asks for. A rollout or an autoscaler stops "
      "there; add nodes or lower the requests.",
      "OpenShift SmithDB and Fleet CPU shortfall (terraform#630 session log); bare-metal datastores Pending for "
      "ten minutes (2026-10-30)", ("kube-state-metrics",), crit=1, for_="15m", zero_when_absent=True),
    Signal("pods-evicted", "Resources", "Startup", "Pods evicted",
      'count by (namespace) (kube_pod_status_reason{namespace=~"{ns}",reason="Evicted"} == 1)',
      "short", "The node ran short of memory or disk and removed a pod; evictions never show as restarts. "
      "Find the node's pressure, then the pod with no memory limit.",
      "Mission Control's evicted_pods rule", ("kube-state-metrics",), warn=1, zero_when_absent=True),
    Signal("jobs-failed", "Resources", "Startup", "Jobs that failed (migrations, hooks)",
      'count by (namespace) (kube_job_status_failed{namespace=~"{ns}"} > 0)',
      "short", "A migration or hook Job gave up. Helm reports only BackoffLimitExceeded; the Job's pod logs "
      "say why. An upgrade that continues past a failed migration serves on an old schema.",
      "The module's deploy script, which reports failed hook Jobs for the same reason", ("kube-state-metrics",),
      warn=1, zero_when_absent=True),
    Signal("autoscaler-blind", "Resources", "Startup", "Autoscalers that cannot read their metric",
      'count by (namespace) (kube_horizontalpodautoscaler_status_condition{namespace=~"{ns}",'
      'condition="ScalingActive",status="false"} == 1)',
      "short", "An autoscaler is stuck at its current size: its metric is missing (metrics-server, or a KEDA "
      "scaler that fails to query Redis or SmithDB). Queue-depth scaling stops working without an error.",
      "KEDA rejecting the queue ScaledObjects, 2026-12", ("kube-state-metrics",),
      warn=1, for_="15m", zero_when_absent=True),
    Signal("claims-unbound", "Resources", "Startup", "Volume claims not bound",
      'count by (namespace) (kube_persistentvolumeclaim_status_phase{namespace=~"{ns}",phase!="Bound"} == 1)',
      "short", "A store's volume was never provisioned: no default StorageClass, or one that cannot place it. "
      "Its pod stays Pending.", "OpenShift's existing-cluster install, terraform#630", ("kube-state-metrics",),
      warn=1, for_="10m", zero_when_absent=True),
    Signal("certificate-expiry", "Egress", "Certificates", "Days until the nearest certificate expires",
      'min by (namespace) (certmanager_certificate_expiration_timestamp_seconds{namespace=~"{ns}"} - time()) / 86400',
      "short", "The UI, the API and sandbox callbacks stop at expiry. cert-manager renews 30 days ahead by "
      "default, so under 14 days means renewal is failing: read the Certificate's events.",
      "cert-manager's renewal window", ("cert-manager",), warn=14, crit=7, below=True, for_="1h"),
)


@dataclass(frozen=True)
class Gap:
    id: str
    tab: str
    need: str
    ask: str
    who: str


# What production needs that LangSmith does not export yet. Each is shown on the dashboard where its
# signal would be, and listed in SIGNALS.md, so the gap is visible rather than silently absent.
GAPS = (
    Gap("smithdb-panics", "Resources", "SmithDB panics (alert 14) are only in its logs; Prometheus-only installs cannot see them.",
        "A smithdb_panics_total counter, by component.", "Steffen Hausmann's alert 14"),
    Gap("compaction-window-lag", "Compaction", "Compaction windows that lag (seen in production, 2026-12) are visible only by querying the metastore.",
        "A gauge of the oldest compaction window's age, in the critical export set.", "Ben Nagengast"),
    Gap("ingest-queue-concurrency", "Scaling", "Ingest-queue's task slots are its first ceiling (about 109 runs/s on one 1-CPU pod), "
        "but the configured concurrency is not exported, so saturation can only be inferred.",
        "A langsmith_asynq_worker_concurrency gauge per pod, beside asynq_*_active.", "Dave Stampfli's load test"),
    Gap("worker-semaphores-off", "Write path", "langsmith_asynq_worker_semaphore_* exist but are off by default "
        "(ASYNC_WORKER_SEMAPHORE_METRICS_ENABLED=false).", "Enable them by default, or in the chart.", "smith-go config"),
    Gap("redis-runs-held", "Scaling", "Redis sizing rests on a measured 1.9 KB a run held for 6 hours (0.17); v0.18 deletes "
        "payloads on ingest when ClickHouse ingest is off, and nothing reports what Redis holds.",
        "A gauge of runs and bytes held in Redis, by key family.", "Dave Stampfli; a production installation's Redis cost"),
    Gap("smithdb-memory-detail", "Resources", "SmithDB's cache and per-operation memory (foyer, operation_memory_limit_exceeded) "
        "are outside the critical export set, so memory growth has no cause on a default install.",
        "Add foyer_memory_usage and operation_memory_limit_exceeded_total to the critical set.",
        "Tobias Lindaaker"),
    Gap("local-volumes", "Stores", "Volumes on a node's own disk (k3s's local-path, any hostPath provisioner) report no "
        "usage to the kubelet, so volume fullness reads no data there; only a CSI driver reports it.",
        "Watch the node's data disk with node-exporter (LangSmith Lite does), or a CSI driver that reports volume statistics.",
        "The first live run on bare metal, 2026-12-10"),
    Gap("model-gateway", "Egress", "The model gateway (agent-gateway) serves no metrics, only /health: model provider "
        "errors, latency and spend through it are invisible.", "A /metrics endpoint with calls by provider, model and status.",
        "This bundle's component survey, 2026-12-10"),
    Gap("licence-expiry", "Egress", "A licence's expiry is only in /api/v1/info (license_expiration_time); one installation's "
        "expired at 14:15 UTC and ingest stopped for 33 minutes with no warning a monitor could read.",
        "A langsmith_license_expiry_timestamp_seconds gauge.", "A production installation's ask, 2026-11"),
    Gap("licence-check", "Egress", "A failed licence check makes platform-backend and ingest-queue exit; only their "
        "restarts show it, and only after the fact (the licence-check-failing signal).", "A counter of licence checks by result.", "a TLS-inspecting proxy, 2026-11"),
    Gap("agent-deployments", "Agents", "Agent deployments the operator creates carry no app.kubernetes.io labels and "
        "may run outside the release's namespace, so the chart's PodMonitor cannot select them.",
        "The chart's standard labels on operator-made pods.", "This bundle's component survey, 2026-12-10"),
    Gap("silent-workers", "Agents", "LangSmith's own queue workers, ace-backend, the frontend and the operator serve "
        "no metrics; only their pods' state is visible.", "A /metrics endpoint on each, or the queue worker's "
        "SAQ_METRICS_PORT set by the chart.", "This bundle's component survey, 2026-12-10"),
    Gap("clickhouse-read-share", "Read path", "Whether ClickHouse can be turned off after a SmithDB migration cannot be read from any metric.",
        "A counter of reads served by each store.", "A production installation migrating to SmithDB"),
)
