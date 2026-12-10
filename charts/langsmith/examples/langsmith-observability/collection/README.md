# Collecting LangSmith's metrics

The dashboards and alerts in this bundle are the same PromQL on every platform. What differs is how the
metrics are scraped and how the alert rules are loaded, and this page covers both for each platform.

Three things must hold wherever LangSmith runs:

1. **Every workload with metrics is scraped:** platform-backend (port 1986) and ingest-queue (1989), every
   SmithDB workload (its port named `http`), and optionally backend (1984), playground (1988) and
   host-backend (1985). Where they run: each LangGraph product's api-server and queue (Chat, Insights and
   Engine, Fleet; ports `api-server` and `queue`), Fleet's trigger server and sandbox-host (`http`), and the
   in-chart ClickHouse (`ch-metrics`). The chart's PodMonitor selects exactly what the release renders.
2. **Every series carries `namespace`.** Each signal groups by it, so one alert and one graph line is one
   installation.
3. **The supporting metrics are collected:** kube-state-metrics and the kubelet for pods and volumes, and
   the Redis and Postgres exporters for the stores. [SIGNALS.md](../SIGNALS.md) lists what each signal needs.
   Without one of them, its signals read "No data" while the rest still work.

## By platform

| Platform | Scrape | Alerts | Watch for |
|:--|:--|:--|:--|
| Prometheus that discovers pods by annotation (LangSmith Lite, the `prometheus-community/prometheus` chart) | [`components/smithdb/prometheus-values.yaml`](../components/smithdb/prometheus-values.yaml), plus [`components/langsmith/prometheus-values.yaml`](../components/langsmith/prometheus-values.yaml) for backend, playground and host-backend | [`rules/prometheus-rules.yaml`](../rules/prometheus-rules.yaml) as a rule file | The annotations change the pod templates: pods restart on the next upgrade |
| Prometheus Operator, kube-prometheus-stack | The chart's `monitoring.podMonitor` | The chart's `monitoring.prometheusRule` | Set `labels` to what your Prometheus selects by (often `release: kube-prometheus-stack`), or nothing is picked up |
| OpenShift user-workload monitoring | The chart's `monitoring.podMonitor` | The chart's `monitoring.prometheusRule` | User-workload monitoring must be enabled; with a default-deny policy, `monitoring.networkPolicy.from` admits `openshift-user-workload-monitoring` |
| AKS, Azure Monitor managed Prometheus | The chart's `monitoring.podMonitor` with `apiVersion: azmonitoring.coreos.com/v1` | [`rules/azure-rules.json`](../rules/azure-rules.json), loaded as a rule group (below); a PrometheusRule does nothing here | A default-deny policy blocks the `ama-metrics` pods in `kube-system`; admit them with `monitoring.networkPolicy.from` |
| GKE, Google Cloud Managed Service for Prometheus | [`gke-podmonitoring.yaml`](gke-podmonitoring.yaml) | [`rules/gmp-rules.yaml`](../rules/gmp-rules.yaml) | It reads neither annotations nor PodMonitors; enable kube-state-metrics in the cluster's managed collection |
| EKS, Amazon Managed Service for Prometheus | A managed scraper with [`prometheus-scrape-job.yaml`](prometheus-scrape-job.yaml) as its `scrape_configs` | [`rules/prometheus-rules.yaml`](../rules/prometheus-rules.yaml) as a rule groups namespace (below) | The scraper needs kube-state-metrics running in the cluster |
| Any OpenTelemetry Collector (Splunk, New Relic, Dynatrace and others) | The collector's `prometheus` receiver with [`prometheus-scrape-job.yaml`](prometheus-scrape-job.yaml) | Translate [`rules/prometheus-rules.yaml`](../rules/prometheus-rules.yaml) into the backend's own alerts | Keep `namespace` and `pod` through the pipeline |
| Grafana Alloy | `prometheus.operator.podmonitors` reads the chart's PodMonitor | [`rules/prometheus-rules.yaml`](../rules/prometheus-rules.yaml) into Mimir or Prometheus | none |
| Datadog | [`components/smithdb/datadog-values.yaml`](../components/smithdb/datadog-values.yaml) | Monitors from the [recommended alerts](https://docs.langchain.com/langsmith/self-host-smithdb-alerts) | Datadog bills custom metrics: collect only what the dashboard uses, as the values file does |

The store signals need [`components/langsmith/redis-exporter-values.yaml`](../components/langsmith/redis-exporter-values.yaml)
and [`components/langsmith/postgres-exporter-values.yaml`](../components/langsmith/postgres-exporter-values.yaml),
installed in the LangSmith namespace. On a managed Redis or Postgres, point the exporters at it, or read
the cloud's own metrics for CPU and storage.

### Loading the alerts on Azure and AWS

Azure Monitor keeps Prometheus rules as a rule group resource, with one minute as its shortest wait (Dave
Stampfli's AKS kit). The rule file already uses that minimum:

```bash
az alerts-management prometheus-rule-group create -n langsmith -g <resource-group> -l <region> \
  --enabled --interval PT1M --cluster-name <aks-cluster> \
  --scopes <azure-monitor-workspace-id> --rules @rules/azure-rules.json
```

Amazon Managed Service for Prometheus takes the rule file as it is:

```bash
aws amp create-rule-groups-namespace --workspace-id <workspace-id> --name langsmith \
  --data fileb://rules/prometheus-rules.yaml
```

## In Grafana

Set the Prometheus data source's scrape interval (**Scrape interval** in the data source, `timeInterval`
when provisioned) to the interval the targets are scraped at. Grafana sizes the dashboards' rate windows
from it; at its default of 15 seconds, targets scraped every 60 seconds leave the breakdown graphs empty.

## Checking that it works

`verify_live.py` asks the install. It lists every scrape target in the namespace (up or down), whether
each signal and panel has data, which collection requirement a missing one needs, and whether every
alert evaluates:

```bash
python3 verify_live.py --prometheus http://localhost:9090 --namespace langsmith
# OpenShift: port-forward thanos-querier in openshift-monitoring and pass a token with cluster-monitoring-view
python3 verify_live.py --prometheus https://localhost:9091 --namespace langsmith --bearer-token-file token
```

A missing metric for a component the release does not run is expected; the dashboard hides that tab. It
exits 1 when a target is down or an alert does not evaluate. Then:

1. On the dashboard's Overview, **Metrics targets down** and **Components running without metrics** read
   0 for your namespace. Anything else names the gap before any other panel can be trusted.
2. Every Overview tile shows a value. A tile that reads "No data" is missing the requirement its
   description names.
3. To prove the alerts fire, stop ingest for ten minutes on a non-production installation:
   `kubectl -n <namespace> scale deploy/<release>-ingest-queue --replicas=0`. **Oldest waiting ingestion
   task** turns orange at 10 minutes and its alert fires at 30. Scale it back to its usual replica count.

## What has been verified

| Platform | Checked |
|:--|:--|
| All | Every rule parses with `promtool check rules` and every dashboard query with `promtool test rules`; alert behaviour is unit-tested at and below each level ([`promql_test_cases.py`](../promql_test_cases.py)). The chart's objects render and are unit-tested, and the default render is unchanged. |
| Grafana 13.4, Prometheus 3.5 | Both dashboards import and render against six hours of synthetic LangSmith metrics, through an ingest backlog |
| AKS | The PodMonitor group and the NetworkPolicy are from Dave Stampfli's live AKS installation (2026-11-04) |
| OpenShift, GKE, EKS, Alloy, an OpenTelemetry Collector | Not yet run against a live installation |
