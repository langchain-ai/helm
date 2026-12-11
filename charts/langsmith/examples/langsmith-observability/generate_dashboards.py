import argparse
from copy import deepcopy
import itertools
import json
from pathlib import Path
import re
import uuid


ROOT = Path(__file__).resolve().parent
TITLE = "LangSmith Self-Hosted"
DESCRIPTION = "Operational dashboards for your own LangSmith deployment. Each component requires its documented telemetry collection. Filters select data, not access rights."

from catalog.panels import OPTIONAL_PODS  # noqa: E402
from catalog.signals import OPTIONAL_SECTIONS, OPTIONAL_TABS as CATALOG_OPTIONAL  # noqa: E402
from components.langsmith.grafana import ALERT_ANNOTATION, DATASOURCE, OPTIONAL  # noqa: E402

# A tab for workloads a release may not run, and its Overview row, show only where the release runs them,
# so one dashboard fits every installation. A hidden variable lists those Deployments from
# kube-state-metrics: what runs, not what is scraped, so a product running without metrics still shows,
# and reads "No data". Grafana 13.4 applies a has-data rule to panels only, not to rows or tabs (tried
# 2026-12-10), so the rule is on the variable.
DEPLOYMENTS = 'label_values(kube_deployment_spec_replicas{{namespace=~"$namespace",deployment=~"{}"}}, deployment)'
OPTIONAL_TABS = {
    "Agents": ("agents", DEPLOYMENTS.format(".*-standalone-[a-z]+-(api-server|queue)")),
    "Sandboxes": ("sandboxes", DEPLOYMENTS.format(".*-sandbox-host.*")),
}
# A section's workload may be a StatefulSet, so it is read off the pods; in-chart ClickHouse is the only one.
RUNNING = OPTIONAL_TABS | {
    "ClickHouse": ("clickhouse", 'label_values(kube_pod_info{namespace=~"$namespace",pod=~".+-clickhouse-[0-9]+"}, pod)'),
}
# Each SmithDB component's pod section, from its Deployment: the unified topology runs none of them.
RUNNING |= {section: (section.lower().replace(" ", "_"), DEPLOYMENTS.format(deployment))
            for section, deployment in OPTIONAL_PODS.items()}
assert set(CATALOG_OPTIONAL) <= set(OPTIONAL_TABS) and set(OPTIONAL_SECTIONS) <= set(RUNNING)


def shown_when_running(tab):
    return {
        "kind": "ConditionalRenderingGroup",
        "spec": {
            "visibility": "show",
            "condition": "and",
            "items": [
                {
                    "kind": "ConditionalRenderingVariable",
                    "spec": {"variable": RUNNING[tab][0], "operator": "notEquals", "value": ""},
                }
            ],
        },
    }


def running_variable(tab):
    name, query = RUNNING[tab]
    return grafana_variable(
        {
            "name": name,
            "type": "query",
            "datasource": DATASOURCE,
            "query": {"query": query, "refId": name},
            "definition": query,
            "hide": 2,
            "refresh": 2,
            "skipUrlSync": True,
        }
    )


def local_path(relative):
    path = (ROOT / relative).resolve()
    path.relative_to(ROOT)
    return path


def load_source(component, backend):
    if component not in ("smithdb",) or backend not in ("datadog",):
        raise ValueError("Unknown dashboard source")
    path = local_path(f"components/{component}/{backend}.json")
    if path.stat().st_size > 4_000_000:
        raise ValueError("Dashboard source exceeds size limit")
    return json.loads(path.read_text())


def validate_metric_prefix(value):
    if len(value) > 100 or (
        value
        and not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z0-9_]+)*\.", value)
    ):
        raise argparse.ArgumentTypeError(
            "use an empty prefix or a dot-terminated metric namespace of at most 100 ASCII letters, digits, underscores, and dots, starting with a letter"
        )
    return value


def smithdb_datadog(metrics_prefix="smithdb."):
    prefix = validate_metric_prefix(metrics_prefix)
    source = load_source("smithdb", "datadog")
    if prefix == "smithdb.":
        return source
    pending = list(source["widgets"])
    while pending:
        definition = pending.pop()["definition"]
        pending.extend(definition.get("widgets", []))
        for request in definition.get("requests", []):
            for query in request.get("queries", []):
                if query.get("data_source") == "metrics":
                    query["query"] = re.sub(
                        r"^([A-Za-z0-9_]+:)smithdb\.",
                        lambda match: match[1] + prefix,
                        query["query"],
                    )
    note = source["widgets"][0]["definition"]
    default = "SmithDB metrics are queried under the `smithdb.` prefix."
    if default not in note.get("content", ""):
        raise ValueError("The SmithDB header note must state the default metric prefix")
    scope = (
        f"SmithDB metrics are queried under the `{prefix}` prefix."
        if prefix
        else "SmithDB metrics are queried without a prefix."
    )
    note["content"] = note["content"].replace(default, scope)
    return source


def merge_variables(existing, incoming):
    for variable in incoming:
        name = variable.get("name", variable.get("spec", {}).get("name"))
        previous = next(
            (
                item
                for item in existing
                if item.get("name", item.get("spec", {}).get("name")) == name
            ),
            None,
        )
        if previous is not None and previous != variable:
            raise ValueError(f"Conflicting template variable: {name}")
        if previous is None:
            existing.append(deepcopy(variable))


def assign_widget_ids(widgets, ids, depth=0):
    if depth > 4 or len(widgets) > 1000:
        raise ValueError("Unexpected widget structure")
    for widget in widgets:
        widget["id"] = next(ids)
        assign_widget_ids(widget["definition"].get("widgets", []), ids, depth + 1)


def datadog_dashboard(components):
    dashboard = {
        "title": TITLE,
        "description": DESCRIPTION,
        "layout_type": "ordered",
        "reflow_type": "fixed",
        "template_variables": [],
        "widgets": [],
        "tabs": [],
    }
    cluster_picker = None
    for index, (name, source) in enumerate(components):
        variables = deepcopy(source["template_variables"])
        widgets = deepcopy(source["widgets"])
        for variable in variables:
            if variable["name"] != "cluster":
                continue
            prefix = variable.get("prefix")
            if not isinstance(prefix, str) or not re.fullmatch(
                r"[a-zA-Z_][a-zA-Z0-9_.-]*", prefix
            ):
                raise ValueError("Cluster requires an explicit tag key")
            cluster_picker = cluster_picker or prefix
            # Keep $cluster when it already resolves to this tag key: Datadog drops
            # it at "*", while "key:$cluster.value" stays a key:* filter that
            # Metrics without Limits rejects unless the key is queryable.
            if prefix != cluster_picker:
                widgets = json.loads(
                    re.sub(
                        r"\$cluster(?![\w.])",
                        prefix + ":$cluster.value",
                        json.dumps(widgets),
                    )
                )
            variable["prefix"] = cluster_picker
        assign_widget_ids(widgets, itertools.count((index + 1) * 10000))
        merge_variables(dashboard["template_variables"], variables)
        dashboard["widgets"].extend(widgets)
        dashboard["tabs"].append(
            {
                "id": str(
                    uuid.uuid5(
                        uuid.NAMESPACE_URL,
                        "https://github.com/langchain-ai/helm/langsmith-observability/"
                        + name.lower(),
                    )
                ),
                "name": name,
                "widget_ids": [item["id"] for item in widgets],
            }
        )
    return dashboard


def data_query(query, datasource):
    return {
        "kind": "DataQuery",
        "group": datasource.get("type", "prometheus"),
        "version": "v0",
        "datasource": {"name": datasource.get("uid", "${datasource}")},
        "spec": deepcopy(query),
    }


def grafana_annotation(annotation):
    """The alert bands as a V2 annotation query: the same Prometheus query and formats as Classic's."""
    keys = ("expr", "step", "titleFormat", "textFormat", "tagKeys", "useValueForTime")
    return {
        "kind": "AnnotationQuery",
        "spec": {
            "name": annotation["name"],
            "enable": annotation["enable"],
            "hide": False,
            "iconColor": annotation["iconColor"],
            "query": {
                "kind": "DataQuery",
                "group": "prometheus",
                "version": "v0",
                "datasource": {"name": "${datasource}"},
                "spec": {**{k: annotation[k] for k in keys}, "refId": "Anno"},
            },
        },
    }


def grafana_variable(variable):
    hide = ("dontHide", "hideLabel", "hideVariable")[variable.get("hide", 0)]
    refresh = ("never", "onDashboardLoad", "onTimeRangeChanged")[
        variable.get("refresh", 0)
    ]
    spec = {
        "name": variable["name"],
        "current": deepcopy(variable.get("current") or {"text": "", "value": ""}),
        "label": variable.get("label", variable["name"]),
        "hide": hide,
        "skipUrlSync": variable.get("skipUrlSync", False),
    }
    if variable["type"] == "textbox":
        return {
            "kind": "TextVariable",
            "spec": {**spec, "query": variable.get("query", "")},
        }
    spec.update(
        {
            "refresh": refresh,
            "regex": variable.get("regex", ""),
            "options": deepcopy(variable.get("options", [])),
            "multi": variable.get("multi", False),
            "includeAll": variable.get("includeAll", False),
            "allowCustomValue": True,
        }
    )
    if "allValue" in variable:
        spec["allValue"] = variable["allValue"]
    if variable["type"] == "datasource":
        return {
            "kind": "DatasourceVariable",
            "spec": {**spec, "pluginId": variable["query"]},
        }
    if variable["type"] != "query":
        raise ValueError("Unsupported variable type: " + variable["type"])
    sorts = (
        "disabled",
        "alphabeticalAsc",
        "alphabeticalDesc",
        "numericalAsc",
        "numericalDesc",
        "alphabeticalCaseInsensitiveAsc",
        "alphabeticalCaseInsensitiveDesc",
        "naturalAsc",
        "naturalDesc",
    )
    query = variable["query"]
    if isinstance(query, str):
        query = {"query": query}
    spec.update(
        {
            "query": data_query(query, variable.get("datasource", {})),
            "definition": variable.get("definition", ""),
            "sort": sorts[variable.get("sort", 0)],
        }
    )
    return {"kind": "QueryVariable", "spec": spec}


def grafana_panel(panel, panel_id):
    allowed = {
        "type",
        "id",
        "title",
        "description",
        "datasource",
        "gridPos",
        "fieldConfig",
        "options",
        "targets",
        "transparent",
        "links",
        "pluginVersion",
        "transformations",
        "timeFrom",
        "timeShift",
        "hideTimeOverride",
        "interval",
        "maxDataPoints",
    }
    if set(panel) - allowed:
        raise ValueError(
            "Unsupported panel fields: " + str(sorted(set(panel) - allowed))
        )
    queries = []
    for target in panel.get("targets", []):
        query = {
            key: value
            for key, value in target.items()
            if key not in ("datasource", "hide", "refId")
        }
        queries.append(
            {
                "kind": "PanelQuery",
                "spec": {
                    "refId": target["refId"],
                    "hidden": target.get("hide", False),
                    "query": data_query(
                        query, target.get("datasource", panel.get("datasource", {}))
                    ),
                },
            }
        )
    transformations = [
        {"kind": item["id"], "spec": deepcopy(item)}
        for item in panel.get("transformations", [])
    ]
    options = {
        name: panel[name]
        for name in (
            "timeFrom",
            "timeShift",
            "hideTimeOverride",
            "interval",
            "maxDataPoints",
        )
        if name in panel
    }
    return {
        "kind": "Panel",
        "spec": {
            "id": panel_id,
            "title": panel.get("title", ""),
            "description": panel.get("description", ""),
            "links": deepcopy(panel.get("links", [])),
            "transparent": panel.get("transparent", False),
            "data": {
                "kind": "QueryGroup",
                "spec": {
                    "queries": queries,
                    "transformations": transformations,
                    "queryOptions": options,
                },
            },
            "vizConfig": {
                "kind": "VizConfig",
                "group": panel["type"],
                "version": panel.get("pluginVersion", ""),
                "spec": {
                    "options": deepcopy(panel.get("options", {})),
                    "fieldConfig": deepcopy(
                        panel.get("fieldConfig", {"defaults": {}, "overrides": []})
                    ),
                },
            },
        },
    }


def grafana_rows(source, name, elements, ids):
    rows = []
    current = None
    offset = 0
    for panel in source["panels"]:
        if panel["type"] == "row":
            if panel.get("panels"):
                raise ValueError("Nested Classic panels require an explicit migration")
            current = {
                "kind": "RowsLayoutRow",
                "spec": {
                    "title": panel.get("title", ""),
                    "collapse": panel.get("collapsed", False),
                    "layout": {"kind": "GridLayout", "spec": {"items": []}},
                },
            }
            if panel.get(OPTIONAL):
                current["spec"]["conditionalRendering"] = shown_when_running(panel[OPTIONAL])
            rows.append(current)
            offset = panel["gridPos"]["y"] + panel["gridPos"]["h"]
            continue
        if current is None:
            current = {
                "kind": "RowsLayoutRow",
                "spec": {
                    "hideHeader": True,
                    "layout": {"kind": "GridLayout", "spec": {"items": []}},
                },
            }
            rows.append(current)
        panel_id = next(ids)
        key = name.lower().replace(" ", "-") + "-" + str(panel_id)
        elements[key] = grafana_panel(panel, panel_id)
        pos = panel["gridPos"]
        current["spec"]["layout"]["spec"]["items"].append(
            {
                "kind": "GridLayoutItem",
                "spec": {
                    "x": pos["x"],
                    "y": max(0, pos["y"] - offset),
                    "width": pos["w"],
                    "height": pos["h"],
                    "element": {"kind": "ElementReference", "name": key},
                },
            }
        )
    return {"kind": "RowsLayout", "spec": {"rows": rows}}


def grafana_dashboard(components):
    spec = {
        "title": TITLE,
        "description": DESCRIPTION,
        "annotations": [grafana_annotation(ALERT_ANNOTATION)],
        "cursorSync": "Crosshair",
        "editable": True,
        "elements": {},
        "layout": {"kind": "TabsLayout", "spec": {"tabs": []}},
        "links": [],
        "preload": False,
        "tags": ["langsmith"],
        "timeSettings": {
            "timezone": "browser",
            "from": "now-6h",
            "to": "now",
            "autoRefresh": "1m",
            "autoRefreshIntervals": ["30s", "1m", "5m", "15m", "1h"],
            "hideTimepicker": False,
            "fiscalYearStartMonth": 0,
        },
        "variables": [],
    }
    for index, (name, source) in enumerate(components):
        if source.get("links") or any(
            a != ALERT_ANNOTATION for a in source.get("annotations", {}).get("list", [])
        ):
            raise ValueError(
                "Annotations and dashboard links require an explicit migration"
            )
        merge_variables(
            spec["variables"],
            [grafana_variable(item) for item in source["templating"]["list"]],
        )
        layout = grafana_rows(
            source, name, spec["elements"], itertools.count((index + 1) * 10000)
        )
        tab = {"kind": "TabsLayoutTab", "spec": {"title": name, "layout": layout}}
        if name in OPTIONAL_TABS:
            tab["spec"]["conditionalRendering"] = shown_when_running(name)
        spec["layout"]["spec"]["tabs"].append(tab)
    spec["variables"] += [running_variable(tab) for tab in RUNNING]
    return {
        "apiVersion": "dashboard.grafana.app/v2beta1",
        "kind": "Dashboard",
        "metadata": {"name": "langsmith-self-hosted"},
        "spec": spec,
    }


def sandbox_datadog():
    from components.sandboxes.datadog import build_dashboard

    return build_dashboard()


def build_dashboards(smithdb_metrics_prefix="smithdb."):
    from components.langsmith.grafana import build_tabs
    from components.sandboxes.grafana import build_dashboard as sandbox_grafana

    return {
        "datadog-dashboard.json": datadog_dashboard(
            [
                ("SmithDB", smithdb_datadog(smithdb_metrics_prefix)),
                ("Sandboxes", sandbox_datadog()),
            ]
        ),
        "grafana-dashboard.json": grafana_dashboard(
            build_tabs() + [("Sandboxes", sandbox_grafana())]
        ),
    }


# The chart packages its own copy: the bundle is excluded from the chart archive (.helmignore).
CHART_RULES = ROOT.parents[1] / "monitoring" / "rules.yaml"


def artifacts(smithdb_metrics_prefix="smithdb."):
    from catalog import render
    from components.langsmith.grafana import build_classic

    files = {
        local_path(name): json.dumps(value, indent=2) + "\n"
        for name, value in build_dashboards(smithdb_metrics_prefix).items()
    }
    files.update(
        {
            local_path("components/smithdb/grafana.json"): json.dumps(build_classic(), indent=2) + "\n",
            local_path("signals.json"): render.signals_json(),
            local_path("SIGNALS.md"): render.signals_md(),
            local_path("rules/prometheus-rules.yaml"): render.prometheus_rules(),
            local_path("rules/gmp-rules.yaml"): render.gmp_rules(),
            local_path("rules/azure-rules.json"): render.azure_rules(),
            CHART_RULES: render.chart_rules(),
        }
    )
    return files


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    parser.add_argument(
        "--smithdb-metrics-prefix",
        default="smithdb.",
        type=validate_metric_prefix,
        metavar="PREFIX",
        help="Datadog SmithDB metric prefix, including its trailing dot (default: smithdb.); use an empty value for no prefix",
    )
    args = parser.parse_args()
    for path, text in artifacts(args.smithdb_metrics_prefix).items():
        if args.check:
            if not path.exists() or path.read_text() != text:
                raise SystemExit(
                    "Regenerate dashboard artifacts: "
                    + str(path.relative_to(ROOT.parents[1]))
                )
        else:
            path.parent.mkdir(exist_ok=True)
            path.write_text(text)


if __name__ == "__main__":
    main()
