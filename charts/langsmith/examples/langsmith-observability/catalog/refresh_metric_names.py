"""Refreshes catalog/metric_names.json from the source of LangSmith and SmithDB.

    python3 catalog/refresh_metric_names.py --langchainplus PATH --smithdb PATH

The catalog's tests refuse a query on a metric outside this list, so a renamed metric fails here rather
than as an empty panel at a customer. SmithDB contributes only its critical export set: the chart runs
SmithDB with SMITHDB__METRICS__MODE=critical, and anything else is absent on a default installation.
The LangGraph API server (Chat, Insights, Engine, Fleet, Deployments) contributes only what its /metrics
serves: the metrics marked for the Deployments page (lsd_web_metric); the rest go to Datadog only.
Run it when either source changes its metrics; the diff shows what moved.
"""
import argparse
import json
import re
from pathlib import Path

OUT = Path(__file__).resolve().parent / "metric_names.json"

# Not LangSmith's: what Kubernetes and the stores' exporters report, by their documented names.
EXTERNAL = {
    "prometheus": ["up"],
    "kube-state-metrics": [
        "kube_deployment_spec_replicas", "kube_deployment_status_replicas_available",
        "kube_horizontalpodautoscaler_spec_max_replicas", "kube_horizontalpodautoscaler_spec_min_replicas",
        "kube_horizontalpodautoscaler_status_current_replicas",
        "kube_pod_container_resource_limits", "kube_pod_container_status_last_terminated_reason",
        "kube_pod_container_status_restarts_total", "kube_pod_status_phase",
        "kube_pod_container_status_waiting_reason", "kube_job_status_failed",
        "kube_horizontalpodautoscaler_status_condition", "kube_persistentvolumeclaim_status_phase",
        "kube_statefulset_replicas", "kube_statefulset_status_replicas_ready", "kube_pod_status_reason", "kube_pod_info",
    ],
    # ClickHouse's own Prometheus endpoint (the chart's ch-metrics port): system.asynchronous_metrics.
    "clickhouse": ["ClickHouseAsyncMetrics_MaxPartCountForPartition"],
    "cert-manager": ["certmanager_certificate_expiration_timestamp_seconds", "certmanager_certificate_ready_status"],
    "kubelet": [
        "container_cpu_cfs_periods_total", "container_cpu_cfs_throttled_periods_total",
        "container_cpu_usage_seconds_total", "container_memory_working_set_bytes",
        "kubelet_volume_stats_capacity_bytes", "kubelet_volume_stats_used_bytes",
    ],
    "redis-exporter": ["redis_evicted_keys_total", "redis_memory_max_bytes", "redis_memory_used_bytes",
                       "redis_cpu_user_seconds_total", "redis_cpu_sys_seconds_total"],
    "postgres-exporter": ["pg_settings_max_connections", "pg_stat_activity_count", "pg_database_size_bytes"],
}


def smithdb(root):
    source = (root / "crates/smithdb-common/src/metrics_export.rs").read_text()
    block = source.split("const CRITICAL_METRICS: &[&str] = &[", 1)[1].split("];", 1)[0]
    return sorted(re.findall(r'"([a-z0-9_]+)"', block))


def go_opts(text):
    """Full names from prometheus Opts literals that split them: sandbox-host's are Namespace "langsmith",
    Subsystem "sandbox_host", and were missing from the list as bare Names."""
    out = set()
    for block in re.findall(r"prometheus\.\w*Opts\{(.*?)\n\s*\}", text, re.S):
        parts = {k: v for k, v in re.findall(r'(Namespace|Subsystem|Name):\s*"([a-z0-9_]+)"', block)}
        if "Namespace" in parts and "Name" in parts:
            out.add("_".join(parts[k] for k in ("Namespace", "Subsystem", "Name") if k in parts))
    return out


def langsmith(root):
    names, full = set(), set()
    for path in (root / "smith-go").rglob("*.go"):
        if path.name.endswith("_test.go"):
            continue
        text = path.read_text(errors="ignore")
        names.update(re.findall(r'NewPromOtel\w+\(\s*"([a-z0-9_]+)"', text))
        names.update(re.findall(r'Name:\s*"([a-z0-9_]+)"', text))
        full.update(go_opts(text))
    # lc_database holds the Postgres pool gauges (pg_pool_used, pg_pool_idle), which the list missed
    # while it read lc_metrics alone (Dzmitry Dubarau's OCP dashboard queries them, terraform#630).
    for path in [*(root / "lc_metrics").rglob("*.py"), *(root / "lc_database").rglob("*.py")]:
        names.update(re.findall(r'name="([a-z0-9_]+)"', path.read_text(errors="ignore")))
    return sorted({"langsmith_" + name for name in names} | full)


def agent_server(root):
    """The LangGraph API server's scraped metrics, as Prometheus names them: lg_api_ prefix, counters with
    _total, histograms (def_latency, in milliseconds) by family name."""
    text = (root / "langgraph-api/api/langgraph_api/metrics_otlp.py").read_text()
    names = set()
    for kind, name, rest in re.findall(r'= def_(\w+)\(\s*"(\w+)",([^)]*)\)', text):
        if "lsd_web_metric=True" not in rest:
            continue
        if kind == "counter" and not name.endswith("_total"):
            name += "_total"
        names.add("lg_api_" + name)
    return sorted(names)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--langchainplus", type=Path, required=True)
    parser.add_argument("--smithdb", type=Path, required=True)
    args = parser.parse_args()
    data = {
        "smithdb": smithdb(args.smithdb),
        "langsmith": langsmith(args.langchainplus),
        "agent-server": agent_server(args.langchainplus),
        "external": EXTERNAL,
    }
    OUT.write_text(json.dumps(data, indent=2) + "\n")


if __name__ == "__main__":
    main()
