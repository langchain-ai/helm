import json
import re
import unittest

from catalog import render
from catalog.panels import COMPONENT_PODS, INTROS, PANELS, REPEATS, SECTION_ORDER
from catalog.signals import NEEDS, SIGNALS, TABS
from components.langsmith.grafana import PASS, QUIET, build_tabs, steps
from generate_dashboards import CHART_RULES, RUNNING, local_path

BY_ID = {signal.id: signal for signal in SIGNALS}

# Datadog widgets that draw a catalog signal's levels. A test, not the builder, holds them together, so
# the Datadog dashboard stays byte-for-byte what customers imported until someone changes a level here.
DATADOG_TILES = {
    "Oldest waiting ingestion task": "backlog-age",
    "Ingestion tasks waiting for retry": "backlog-retries",
    "SmithDB write error rate": "smithdb-write-failures",
    "Query error rate, worst pool": "query-failures",
    "Pending compaction jobs": "compaction-backlog",
    "Metastore connections, % of max": "metastore-connections",
    "Redis memory, % of limit": "redis-memory",
    "Container restarts": "restarts",
}
DATADOG_LINES = {
    "Oldest waiting task by queue": "backlog-age",
    "Ingestion queue: pending vs retry": "backlog-retries",
    "SmithDB batch latency and flush failures": "slow-writes",
    "SmithDB write error rate": "smithdb-write-failures",
    "Query latency p95 by pool": "slow-queries",
    "Query error rate by pool": "query-failures",
    "Compaction jobs: pending vs running": "compaction-backlog",
    "Compaction failure rate by job kind": "compaction-failures",
    "Redis memory, % of limit": "redis-memory",
    "Metastore connections": "metastore-connections",
    "Metastore CPU": "metastore-cpu",
}


def datadog_widgets():
    def walk(items):
        for item in items:
            yield item["definition"]
            yield from walk(item["definition"].get("widgets", []))

    return list(walk(json.loads(local_path("components/smithdb/datadog.json").read_text())["widgets"]))


def metric_names(expr):
    # Prometheus names are [a-zA-Z_:][a-zA-Z0-9_:]*; ClickHouse exports mixed case.
    return set(re.findall(r"([a-zA-Z_][a-zA-Z0-9_]*)\{", expr))


class CatalogTests(unittest.TestCase):
    def test_signals_are_well_formed(self):
        self.assertEqual(len(BY_ID), len(SIGNALS))
        for s in SIGNALS:
            with self.subTest(s.id):
                self.assertRegex(s.id, r"^[a-z][a-z0-9-]*$")
                self.assertIn(s.tab, TABS)
                self.assertIn(s.severity, ("urgent", "non-urgent"))
                self.assertRegex(s.for_, r"^\d+[mh]$")
                self.assertTrue(set(s.needs) <= set(NEEDS) and s.needs)
                self.assertIn('namespace=~"{ns}"', s.expr)
                # One alert and one graph line an installation.
                self.assertRegex(s.expr, r"(by|on) \(namespace")
                if s.warn is not None and s.crit is not None:
                    self.assertTrue(s.warn > s.crit if s.below else s.warn < s.crit)
                if s.severity == "urgent":
                    self.assertTrue(s.alerting, "an urgent signal must alert")
                self.assertTrue(s.action.endswith("."))

    def test_every_queried_metric_exists_upstream(self):
        names = json.loads(local_path("catalog/metric_names.json").read_text())
        known = set(names["smithdb"]) | set(names["langsmith"]) | set(names["agent-server"])
        known |= {name for group in names["external"].values() for name in group}
        exprs = [s.expr for s in SIGNALS] + [s.guard for s in SIGNALS if s.guard]
        exprs += [expr for panel in PANELS for expr, _ in panel.queries]
        for expr in exprs:
            for name in metric_names(expr):
                base = re.sub(r"_(bucket|count|sum)$", "", name)
                self.assertTrue(name in known or base in known, f"{name} is not exported: {expr}")
            # A selector by name pattern must name only exported metrics, and each of its alternatives.
            for pattern in re.findall(r'__name__=~"([^"]+)"', expr):
                group = re.search(r"\(([^()]+)\)", pattern).group(1).split("|")
                matched = {n for n in known if re.fullmatch(pattern, n)}
                self.assertEqual(len(matched), len(group), f"{pattern} matches {sorted(matched)}")

    def test_imported_datadog_links_keep_their_anchors(self):
        text = local_path("components/smithdb/datadog.json").read_text()
        linked = set(re.findall(r"self-host-smithdb-alerts#([a-z0-9-]+)", text))
        served = {s.docs for s in SIGNALS if s.docs}
        # Alert 14 reads logs, which Prometheus cannot: no signal serves it until SmithDB counts panics.
        self.assertEqual(linked - served, {"14-smithdb-panics"})

    def test_datadog_levels_match_the_catalog(self):
        widgets = {}
        for definition in datadog_widgets():
            widgets.setdefault(definition.get("title"), []).append(definition)
        for title, signal_id in DATADOG_TILES.items():
            signal = BY_ID[signal_id]
            tile = next(w for w in widgets[title] if w["type"] == "query_value")
            formats = tile["requests"][0]["conditional_formats"]
            red = [f["value"] for f in formats if f["palette"] == "white_on_red"]
            yellow = [f["value"] for f in formats if f["palette"] == "white_on_yellow"]
            with self.subTest(title):
                self.assertEqual(red, [signal.crit])
                self.assertEqual(yellow, [] if signal.warn is None else [signal.warn])
        for title, signal_id in DATADOG_LINES.items():
            signal = BY_ID[signal_id]
            chart = next(w for w in widgets[title] if w["type"] == "timeseries")
            lines = {m["display_type"].split()[0]: float(m["value"].split("=")[1]) for m in chart["markers"]}
            with self.subTest(title):
                self.assertEqual(lines.get("error"), signal.crit)
                self.assertEqual(lines.get("warning"), signal.warn)

    def test_every_alerting_signal_has_a_tile_a_graph_and_a_rule(self):
        tabs = dict(build_tabs())
        overview = {p["title"] for p in tabs["Overview"]["panels"] if p["type"] == "stat"}
        graphs = {p["title"] for name, tab in tabs.items() if name != "Overview" for p in tab["panels"]}
        rules = {rule["labels"]["signal"] for group in render.rule_groups(".+") for rule in group["rules"]}
        for s in SIGNALS:
            with self.subTest(s.id):
                if s.warn is not None or s.crit is not None:
                    self.assertIn(s.title, overview)
                if s.tab != "Overview":
                    self.assertIn(s.title, graphs)
                self.assertEqual(s.id in rules, s.alerting)

    def test_tiles_colour_where_the_alert_fires(self):
        for s in SIGNALS:
            levels = [step["value"] for step in steps(s)[1:]]
            expected = sorted(v for v in (s.warn, s.crit) if v is not None)
            self.assertEqual(sorted(levels), expected, s.id)

    def test_an_empty_tile_is_never_coloured_as_a_failure(self):
        tiles = {p["title"]: p for p in dict(build_tabs())["Overview"]["panels"] if p["type"] == "stat"}
        for s in SIGNALS:
            if s.title in tiles:
                result = tiles[s.title]["fieldConfig"]["defaults"]["mappings"][0]["options"]["result"]
                self.assertEqual(result["color"], QUIET, s.id)

    def test_every_tab_has_an_introduction(self):
        self.assertEqual(set(INTROS), set(TABS))
        self.assertTrue(set(REPEATS) <= set(TABS))
        for tab in TABS:
            self.assertTrue(any(s.tab == tab for s in SIGNALS) or any(p.tab == tab for p in PANELS), tab)

    def test_each_component_s_pods_follow_its_step_and_show_only_where_they_run(self):
        # A section left out of SECTION_ORDER would raise inside sort; one named there but gone would sit unseen.
        for tab, order in SECTION_ORDER.items():
            named = {s.section for s in SIGNALS if s.tab == tab} | {p.section for p in PANELS if p.tab == tab}
            self.assertEqual(set(order), named, tab)
        for tab, section, _, always in COMPONENT_PODS:
            self.assertEqual(len([p for p in PANELS if (p.tab, p.section) == (tab, section)]), 4, section)
            self.assertEqual(section in RUNNING, not always, section)

    def test_azure_waits_at_least_a_minute(self):
        for rule in json.loads(local_path("rules/azure-rules.json").read_text()):
            self.assertRegex(rule["for"], r"^PT([1-9]\d*)M$")

    def test_the_chart_rules_keep_the_namespace_for_helm(self):
        self.assertEqual(CHART_RULES.read_text(), render.chart_rules())
        self.assertIn('namespace=~\\"{ns}\\"', CHART_RULES.read_text())
        self.assertNotIn("{ns}", local_path("rules/prometheus-rules.yaml").read_text())


class Links(unittest.TestCase):
    def test_every_signals_md_link_names_an_anchor_the_file_has(self):
        # A dashboard's "What to do" once landed nowhere (Dzmitry Dubarau's review, 2026-12-11). The web
        # pages themselves: python3 check_links.py --online.
        import check_links

        self.assertEqual(check_links.offline(check_links.urls()), [])
        self.assertEqual(check_links.relative(), [])  # and every link between the bundle's own files

    def test_hover_text_names_no_one(self):
        # Who found a signal is in SIGNALS.md and the README's credits, not on a dashboard.
        from components.langsmith.grafana import description

        for signal in SIGNALS:
            self.assertNotIn("Source:", description(signal))
            self.assertIn(f'<a href="{signal.runbook}" target="_blank" rel="noopener noreferrer">What to do</a>', description(signal))


class Colours(unittest.TestCase):
    def test_lines_on_one_graph_never_share_a_hue_and_links_open_beside_it(self):
        # Shades of one blue made a graph's lines indistinguishable (Reed, 2026-12-11).
        from components.langsmith.grafana import SERIES

        spec = json.loads(local_path("grafana-dashboard.json").read_text())["spec"]
        for element in spec["elements"].values():
            config = element["spec"].get("vizConfig", {}).get("spec", {})
            colour = config.get("fieldConfig", {}).get("defaults", {}).get("color", {})
            self.assertNotEqual(colour.get("mode"), "shades", element["spec"]["title"])
            pinned = [prop["value"]["fixedColor"] for o in config.get("fieldConfig", {}).get("overrides", [])
                      if o["matcher"]["id"] == "byFrameRefID" for prop in o["properties"] if prop["id"] == "color"]
            self.assertEqual(pinned, list(SERIES[:len(pinned)]), element["spec"]["title"])  # in order, never cycled
            description = element["spec"].get("description", "")
            self.assertNotRegex(description, r"\]\(https?:")  # a markdown link replaces the dashboard's tab
            for link in re.findall(r"<a [^>]*>", description):
                self.assertIn('target="_blank"', link)


if __name__ == "__main__":
    unittest.main()
