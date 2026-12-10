"""Refreshes catalog/metric_names.json from the source of LangSmith and SmithDB.

    python3 catalog/refresh_metric_names.py --langchainplus PATH --smithdb PATH

The catalog's tests refuse a query on a metric outside this list, so a renamed metric fails here rather
than as an empty panel at a customer. SmithDB contributes only its critical export set: the chart runs
SmithDB with SMITHDB__METRICS__MODE=critical, and anything else is absent on a default installation.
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
        "kube_horizontalpodautoscaler_spec_max_replicas", "kube_horizontalpodautoscaler_status_current_replicas",
        "kube_pod_container_resource_limits", "kube_pod_container_status_last_terminated_reason",
        "kube_pod_container_status_restarts_total", "kube_pod_status_phase",
    ],
    "kubelet": [
        "container_cpu_cfs_periods_total", "container_cpu_cfs_throttled_periods_total",
        "container_cpu_usage_seconds_total", "container_memory_working_set_bytes",
        "kubelet_volume_stats_capacity_bytes", "kubelet_volume_stats_used_bytes",
    ],
    "redis-exporter": ["redis_evicted_keys_total", "redis_memory_max_bytes", "redis_memory_used_bytes"],
    "postgres-exporter": ["pg_settings_max_connections", "pg_stat_activity_count"],
}


def smithdb(root):
    source = (root / "crates/smithdb-common/src/metrics_export.rs").read_text()
    block = source.split("const CRITICAL_METRICS: &[&str] = &[", 1)[1].split("];", 1)[0]
    return sorted(re.findall(r'"([a-z0-9_]+)"', block))


def langsmith(root):
    names = set()
    for path in (root / "smith-go").rglob("*.go"):
        if path.name.endswith("_test.go"):
            continue
        text = path.read_text(errors="ignore")
        names.update(re.findall(r'NewPromOtel\w+\(\s*"([a-z0-9_]+)"', text))
        names.update(re.findall(r'Name:\s*"([a-z0-9_]+)"', text))
    for path in (root / "lc_metrics").rglob("*.py"):
        names.update(re.findall(r'name="([a-z0-9_]+)"', path.read_text(errors="ignore")))
    return sorted("langsmith_" + name for name in names)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--langchainplus", type=Path, required=True)
    parser.add_argument("--smithdb", type=Path, required=True)
    args = parser.parse_args()
    data = {"smithdb": smithdb(args.smithdb), "langsmith": langsmith(args.langchainplus), "external": EXTERNAL}
    OUT.write_text(json.dumps(data, indent=2) + "\n")


if __name__ == "__main__":
    main()
