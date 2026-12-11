# LangSmith observability

Dashboards, alerts and collection settings for a self-hosted LangSmith, for Grafana, Datadog and any
Prometheus-compatible backend. Everything here is queries and configuration: no telemetry leaves your
installation, and the dashboards' filters are not access controls.

One catalog of signals, [`catalog/signals.py`](catalog/signals.py), defines what a healthy installation
looks like. Each signal becomes a tile on the Grafana dashboard, a graph with its levels, and (when it has a
critical level) an alert rule for every platform, so the three never disagree. [SIGNALS.md](SIGNALS.md)
lists every signal, its levels, what it needs collected and what to do when it turns red. The signals come
from LangSmith's [recommended SmithDB alerts](https://docs.langchain.com/langsmith/self-host-smithdb-alerts),
from LangSmith Lite's measurements on bare metal and three clouds, and from production incidents.

## Start here

| You want to | Use |
|:--|:--|
| Watch an installation in Grafana 13 or later | [`grafana-dashboard.json`](grafana-dashboard.json), the V2 format with tabs |
| Watch it in Grafana 10 to 12, or Azure Monitor's dashboards with Grafana | [`components/smithdb/grafana.json`](components/smithdb/grafana.json), the same tabs as rows in the Classic format |
| Watch it in Datadog | [`datadog-dashboard.json`](datadog-dashboard.json) |
| Collect the metrics on your platform | [`collection/README.md`](collection/README.md): Prometheus, the Prometheus Operator, OpenShift, AKS, GKE, EKS, OpenTelemetry, Alloy, Datadog |
| Alert | The chart's `monitoring.prometheusRule`, or a file under [`rules/`](rules/) for your backend |
| Know what each tile means and what to do | [SIGNALS.md](SIGNALS.md), and each tile's "What to do" link |

Download these files from the repository, not the Helm chart archive: the bundle is left out of the
chart's package so the dashboards do not inflate Helm's release Secret. The chart carries its own copy of
the alert rules for `monitoring.prometheusRule`.

## The Grafana dashboard

Read it left to right, the order an operator asks the questions in:

| Tab | Answers |
|:--|:--|
| Overview | Can we see the installation at all (collection), is anything wrong (one tile per signal, green, orange for the early level, red where the alert fires), and how much work arrives |
| Write path | Where a trace goes after the SDK sends it: the API and Redis, the ingest queues, SmithDB ingestion and the object store |
| Read path | What users wait for: every service's errors and latency, then SmithDB's query pools, admission queues and scan fanout |
| Compaction | Whether SmithDB keeps up merging segments: pending jobs, their age, and the workers' room |
| Stores | The metastore, the object store and in-cluster volumes |
| Agents | Chat, Insights and Engine, and Fleet on the LangGraph API server: runs waiting, workers busy, errors and connection pools, by product |
| Egress | What LangSmith calls outside the cluster: usage reports to LangChain's beacon (the licence check's route) and tool servers through the tool gateway |
| Resources | Memory against limits, OOM kills, restarts, throttling and autoscalers |
| Scaling | Where to add capacity: each saturation beside its symptom |
| Sandboxes | Sandbox hosts, pools and JuiceFS; see the [Sandbox collection guide](components/sandboxes/README.md) |

Colour means a problem and nothing else. A tile at its normal level is dark; peach is the early level and
deep red is where the alert fires, so the eye lands on what needs action. **Firing now**, at the top of the
Overview, lists every alert of this bundle's rules that fires, with its installation, how long, and what
to do, and every timeline marks the same alerts as red bands, so when each began reads off any graph. Both
need the rules loaded in Prometheus (the chart's `monitoring.prometheusRule`, or a file under
[`rules/`](rules/)); without them the table stays empty and the bands do not draw.

The dashboard fits the installation it watches: the Agents and Sandboxes tabs, and their rows on the
Overview, appear only where the selected namespaces run those Deployments (read from kube-state-metrics,
so a product that runs without its metrics collected still appears, and reads "No data"). This needs
Grafana 13's dashboard layouts; the Classic dashboard shows every row.

A tab that cannot measure something because LangSmith does not export it says so at its end. The same
gaps are listed in [SIGNALS.md](SIGNALS.md#not-measurable-yet), each with the metric it needs.

Select one Prometheus **Data source** and the **Namespace(s)** to watch; each graph draws one line per
namespace, so one Grafana can watch several installations. Set the data source's scrape interval to the
interval your targets are scraped at, or the breakdown graphs' rate windows come out empty
([collection guide](collection/README.md#in-grafana)). **Sandbox cluster** applies only to the Sandboxes
tab. Its hidden `sandbox_job` and `juicefs_job` variables default to All and stay editable in the
dashboard's variable settings.

## The Datadog dashboard

The Datadog SmithDB tab starts with health tiles that turn yellow or red when an area needs action. Its
sections cover data loss, the LangSmith ingestion path, SmithDB ingestion, queries, compaction, the cluster
manager, Redis, the metastore and object storage, and each links to the matching recommended alert. Its
levels are the catalog's: a test fails if a tile or threshold line disagrees with
[`catalog/signals.py`](catalog/signals.py).

The Datadog Sandboxes tab adds host capacity, lifecycle, execution, resources, networking, health, and
optional APM, JuiceFS and cloud storage panels. Both tabs share `env`, `cluster` and `namespace`. Cluster
queries keep their original tag keys: `cluster_name` for SmithDB, `kube_cluster_name` for Sandbox hosts and
JuiceFS. Both use `kube_namespace` for namespace. APM uses only `env` and `api_service`; cloud panels use
their bucket selectors.

Import the JSON with Datadog's JSON import action, then select `env`, `cluster` and `namespace`, and on the
SmithDB tab your Redis with `redis` and your metastore with `metastore`, each by one tag of the resource
(for example `cacheclusterid:<node>` or `dbclusteridentifier:<name>`). SmithDB queries use `$cluster`, so
Datadog drops the cluster filter at `*`; Sandbox queries use `kube_cluster_name:$cluster.value`.

[`components/smithdb/datadog-values.yaml`](components/smithdb/datadog-values.yaml) collects every metric
the SmithDB tab uses, and one widget reads SmithDB's panics from its logs. The Redis and metastore charts
need the Redis, PostgreSQL or cloud provider integration, and the infrastructure charts the Kubernetes
integration. With `smithdb.topology: unified`, the `unified` entry scrapes the SmithDB pod on port 8060.

### Customize the SmithDB metric prefix

The Datadog download queries SmithDB's metrics under the `smithdb.` prefix. If your collector uses another
namespace, regenerate your local copy from the repository root:

```bash
python3 charts/langsmith/examples/langsmith-observability/generate_dashboards.py \
  --smithdb-metrics-prefix custom_smithdb.
```

Include the trailing dot, or pass `--smithdb-metrics-prefix ''` for unprefixed SmithDB metrics. A nonempty
prefix starts with an ASCII letter and holds dot-separated letters, digits or underscores, at most 100
characters with the final dot. Use the same prefix with `--check` to validate a customized export; omitting
the option restores the default. Only SmithDB metric names and the prefix note change. Configure the
SmithDB OpenMetrics checks to match: the example above needs `namespace: custom_smithdb`, unprefixed
metrics an empty namespace.

## Update an existing installation

Back up a dashboard before importing its replacement: an import replaces the dashboard and any local
changes to it. Each download keeps its identity, so it replaces the dashboard you imported before: the V2
dashboard is `langsmith-self-hosted`, the Classic one uid `smithdb-vitals`, and both keep the `datasource`
and `namespace` variables. The Datadog dashboard is unchanged by this release.

The former `smithdb-observability/` directory is gone; update bookmarks and automation to these paths. The
deprecated `langsmith-observability` Helm chart is unrelated to this bundle and not required.

## Maintain the definitions

Edit the catalog, never a generated file:

| Edit | To change |
|:--|:--|
| [`catalog/signals.py`](catalog/signals.py) | A signal: its expression, levels, wait, severity, requirements or advice; a gap |
| [`catalog/panels.py`](catalog/panels.py) | A breakdown graph, or a tab's introduction |
| [`components/langsmith/grafana.py`](components/langsmith/grafana.py) | The Grafana layout and its brand colours |
| [`catalog/render.py`](catalog/render.py) | The rule files, `signals.json` and SIGNALS.md |
| [`components/smithdb/build_datadog.py`](components/smithdb/build_datadog.py) and its tooltips | The Datadog SmithDB tab |

Then regenerate and test from the repository root:

```bash
python3 charts/langsmith/examples/langsmith-observability/components/smithdb/build_datadog.py
python3 charts/langsmith/examples/langsmith-observability/generate_dashboards.py
python3 charts/langsmith/examples/langsmith-observability/generate_dashboards.py --check
python3 -m unittest discover -s charts/langsmith/examples/langsmith-observability -p 'test_*.py'
```

`generate_dashboards.py` writes both Grafana dashboards, the Datadog dashboard, [`signals.json`](signals.json)
(the catalog for other tools, such as LangSmith Lite), SIGNALS.md, the files under `rules/`, and the chart's
`monitoring/rules.yaml`. The generator runs offline on Python's standard library.

The tests hold the catalog to what LangSmith exports. A query on a metric missing from
[`catalog/metric_names.json`](catalog/metric_names.json) fails, so a renamed metric fails here and not as
an empty panel at a customer. When LangSmith or SmithDB changes its metrics, refresh the list from their
source and read the diff:

```bash
python3 charts/langsmith/examples/langsmith-observability/catalog/refresh_metric_names.py \
  --langchainplus <path> --smithdb <path>
```

SmithDB counts only its critical export set, which the chart runs by default; a metric outside it is
absent on a default installation. CI also parses every query and alert with `promtool` and runs the alert
behaviour tests in [`promql_test_cases.py`](promql_test_cases.py).

## Credits

The SmithDB alerts and the Datadog health layout are Steffen Hausmann's. The first Grafana and Datadog
companion dashboards are Ben Nagengast's. The AKS collection, the compaction and capacity signals and the
load test behind the ingest-queue signals are Dave Stampfli's. The capacity signals, the namespace-per-line
design and the measurements behind several levels come from LangSmith Lite. The auth cache and priority lane
panels, and the review that kept credits and dead links off the dashboard, are Dzmitry Dubarau's.
