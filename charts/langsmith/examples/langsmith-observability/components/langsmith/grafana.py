"""Builds the LangSmith tabs of the Grafana dashboard from the catalog.

Each tab is a Classic-format dashboard; generate_dashboards.py composes them, with the Sandboxes tab,
into the V2 dashboard (Grafana 13+) and concatenates them into one Classic dashboard (Grafana 10 to 12).
The Overview carries one tile per signal with levels; every other tab graphs its signals with their
levels as dashed lines, then the breakdowns behind them.
"""
import base64
import re
from pathlib import Path

from catalog.panels import INTROS, OPTIONAL_PODS, PANELS, REPEATS, SECTION_ORDER
from catalog.signals import LANGSMITH_NAMESPACES, NEEDS, OPTIONAL_SECTIONS, OPTIONAL_TABS, REFERENCE, SIGNALS, TABS, guides

# LangChain brand: the status colours for levels, the one accent for series (shaded when several).
PASS, WARN, FAIL, ACCENT, NEUTRAL = "#8CDB9B", "#FBB0A5", "#DB8C8C", "#7FC8FF", "#40668D"
# Lines of a graph with several queries, one hue a query in this order. Shades of one blue made several lines
# on a panel indistinguishable (Reed, 2026-12-11). The dataviz skill's categorical palette, dark steps, without
# its orange, magenta and red, which sit beside WARN and FAIL; this order passes its validator against
# Grafana's dark panel (#181b1f): worst adjacent pair normal-vision dE 21.1, colour-blind 11.1.
SERIES = ("#338ced", "#d28e05", "#00a888", "#9887ef", "#0aac23")
# As a solid tile, incident rose and warning peach read as one colour (local Grafana 13.4, 2026-12-10), so
# a tile that fires takes the incident token's deep pair; a graph's dashed level line keeps the rose.
FAIL_TILE = "#8C3D3D"
# Healthy is quiet: a tile at its normal level takes the brand's dark ground, so only peach and deep red
# carry colour and a problem is the one thing that stands out (Reed's review, 2026-12-10). Green for
# healthy beside red for failing also read alike to the red-green colourblind.
QUIET = "#161F34"
# A graph shades only above its levels; below them it draws on the panel's own ground.
CLEAR = "transparent"
DATASOURCE = {"type": "prometheus", "uid": "${datasource}"}
NAMESPACES = f"query_result({LANGSMITH_NAMESPACES})"
NAMESPACE = "${namespace:regex}"
WIDTH = 24
# The official wordmark, unmodified, inline: an air-gapped Grafana fetches nothing.
WORDMARK = base64.b64encode((Path(__file__).resolve().parents[2] / "assets/langsmith-wordmark.svg").read_bytes()).decode()

VARIABLES = [
    {"name": "datasource", "label": "Data source", "type": "datasource", "query": "prometheus",
     "current": {}, "hide": 0, "refresh": 1},
    # Only namespaces LangSmith runs in: one with platform-backend (every installation has it, scraped or
    # not), or one LangSmith's metrics come from. Any namespace with a Deployment, with All as .*, put every
    # OpenShift system namespace into each tile and count (a shared cluster, 2026-12-10); All now expands
    # to the listed namespaces only.
    {"name": "namespace", "label": "Namespace(s)", "type": "query", "datasource": DATASOURCE,
     "query": {"query": NAMESPACES, "refId": "namespace"}, "definition": NAMESPACES,
     "regex": '/namespace="([^"]+)"/',
     "includeAll": True, "multi": True, "current": {"text": "All", "value": "$__all"},
     "hide": 0, "refresh": 2, "sort": 1},
]


# Counts are whole; shares read to a tenth; durations and bytes pick their own scale.
DECIMALS = {"short": {"decimals": 0}, "percent": {"decimals": 1}, "h": {"decimals": 1}}


def concrete(expr):
    return expr.replace("{ns}", NAMESPACE)


def steps(signal, fail=FAIL, ok=PASS):
    """Grafana colours a value by the highest step at or below it."""
    if signal.below:
        levels = [(signal.crit, WARN if signal.warn is not None else ok), (signal.warn, ok)]
        return [{"color": fail, "value": None}] + [{"color": c, "value": v} for v, c in levels if v is not None]
    levels = [(signal.warn, WARN), (signal.crit, fail)]
    return [{"color": ok, "value": None}] + [{"color": c, "value": v} for v, c in levels if v is not None]


def levels_text(signal):
    word = "below" if signal.below else "at or above"
    parts = []
    if signal.warn is not None:
        parts.append(f"early level {word} {signal.warn:g}")
    if signal.crit is not None:
        parts.append(f"alert {word} {signal.crit:g} for {signal.for_} ({signal.severity})")
    return "; ".join(parts) or "shown, never alerted"


def read_more(tab, section, first=()):
    """Markdown links: the panel's own first, then the public docs for its part of the dashboard."""
    links = list(first) + [link for link in guides(tab, section) if link[1] not in {url for _, url in first}]
    return " · ".join(anchor(title, url) for title, url in links)


def anchor(title, url):
    """A link in hover text or an intro that opens beside the dashboard: markdown's own replaced it."""
    return f'<a href="{url}" target="_blank" rel="noopener noreferrer">{title}</a>'



def description(signal):
    """The hover text in labelled parts, as the Datadog dashboard's tooltips read: what to do, the levels,
    what has to be collected, and where to read more. Who found a signal is in SIGNALS.md, not on a dashboard
    (Dzmitry Dubarau's review, 2026-12-11)."""
    needs = ", ".join(NEEDS[n].split(":")[0] for n in signal.needs)
    more = read_more(signal.tab, signal.section, [("What to do", signal.runbook)])
    return (f"**What to do:** {signal.action}\n\n**Levels:** {levels_text(signal)}.\n\n"
            f"**Requires:** {needs}.\n\n{more}")


# Marks a Classic row with the optional tab it summarises; the V2 conversion shows the row only where the
# release runs that tab's workloads. Classic has no such rule, so build_classic drops the mark.
OPTIONAL = "langsmithOptional"


class Grid:
    """Flows panels left to right and down a 24-column grid."""

    def __init__(self):
        self.panels, self.x, self.y, self.row_h = [], 0, 0, 0

    def add(self, panel, w, h):
        if self.x + w > WIDTH:
            self.newline()
        panel["id"] = len(self.panels) + 1
        panel["gridPos"] = {"x": self.x, "y": self.y, "w": w, "h": h}
        self.panels.append(panel)
        self.x += w
        self.row_h = max(self.row_h, h)

    def newline(self):
        self.y += self.row_h
        self.x = self.row_h = 0

    def row(self, title, optional=None):
        self.newline()
        row = {"type": "row", "title": title, "collapsed": False, "panels": []}
        if optional:
            row[OPTIONAL] = optional
        self.add(row, WIDTH, 1)
        self.newline()

    def text(self, content, h):
        self.add({"type": "text", "title": "", "options": {"mode": "markdown", "content": content}}, WIDTH, h)
        self.newline()


def target(expr, legend, ref, instant=False):
    return {"refId": ref, "expr": concrete(expr), "legendFormat": legend, "instant": instant, "range": not instant,
            "datasource": DATASOURCE}


def tile(signal):
    return {
        "type": "stat", "title": signal.title, "description": description(signal), "datasource": DATASOURCE,
        "links": [{"title": "What to do", "url": signal.runbook, "targetBlank": True}],
        # A range query, so the tile carries its sparkline: a number without its trend says nothing of
        # whether it is getting worse (Reed's review of the Overview, 2026-12-10).
        "targets": [target(signal.expr, "{{namespace}}", "A")],
        "fieldConfig": {"defaults": {
            "unit": signal.unit, **DECIMALS.get(signal.unit, {}),
            "noValue": "0" if signal.zero_when_absent else "No data",
            "color": {"mode": "thresholds"}, "thresholds": {"mode": "absolute", "steps": steps(signal, FAIL_TILE, QUIET)},
            # An empty result is healthy where the signal says so, and otherwise not collected: neither is
            # failing, and a below-level signal would otherwise colour it red.
            "mappings": [{"type": "special", "options": {"match": "null+nan", "result": {
                # Not collected is worth knowing but not worth shouting over a real problem: in solid blue it
                # outranked the red tiles beside it (2026-12-10). The text says which it is.
                "color": QUIET, "index": 0}}}]},
            "overrides": []},
        "options": {"reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False},
                    "colorMode": "background_solid", "graphMode": "area",
                    # The namespace only when several are selected: with one it repeated on every tile.
                    "textMode": "auto",
                    "justifyMode": "center", "orientation": "auto", "wideLayout": True},
    }


def figure(panel):
    """A panel as a tile: a number with its trend and no levels, on the ground a healthy tile has."""
    more = read_more(panel.tab, panel.section)
    return {
        "type": "stat", "title": panel.title, "description": f"{panel.description}\n\n{more}" if more else panel.description,
        "datasource": DATASOURCE,
        "targets": [target(expr, legend, chr(65 + i)) for i, (expr, legend) in enumerate(panel.queries)],
        "fieldConfig": {"defaults": {
            "unit": panel.unit, **DECIMALS.get(panel.unit, {}), "noValue": "No data",
            "color": {"mode": "thresholds"}, "thresholds": {"mode": "absolute", "steps": [{"color": QUIET, "value": None}]}},
            "overrides": []},
        "options": {"reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False},
                    "colorMode": "background_solid", "graphMode": "area", "textMode": "auto",
                    "justifyMode": "center", "orientation": "auto", "wideLayout": True},
    }


def split_by_label(target):
    """A query that draws a line per label value: its legend names a label other than the namespace."""
    return any(label != "namespace" for label in re.findall(r"{{\s*(\w+)\s*}}", target["legendFormat"]))


def line_colour(targets):
    """One line keeps the accent; a query split by a label takes Grafana's categorical palette by series
    name, since Grafana has no custom palette and the values are not known in advance; several queries take
    SERIES, one hue each, set by query_colours."""
    if any(split_by_label(t) for t in targets):
        return {"mode": "palette-classic-by-name"}
    return {"mode": "fixed", "fixedColor": ACCENT}


def query_colours(targets):
    """Several queries of one line each: SERIES in order, never cycled (a test holds every panel within it)."""
    if len(targets) < 2 or any(split_by_label(t) for t in targets):
        return []
    return [{"matcher": {"id": "byFrameRefID", "options": t["refId"]},
             "properties": [{"id": "color", "value": {"mode": "fixed", "fixedColor": SERIES[i]}}]}
            for i, t in enumerate(targets)]


def graph(title, desc, targets, unit, thresholds=None, links=(), stack=False, extra=None):
    extra = dict(extra or {})
    defaults = {
        "unit": unit, "min": 0, **{k: v for k, v in extra.items() if k != "custom"},
        "color": line_colour(targets),
        "custom": {**extra.get("custom", {}), "drawStyle": "line", "lineWidth": 2, "fillOpacity": 20 if stack else 0,
                   "stacking": {"mode": "normal" if stack else "none"}, "showPoints": "never",
                   "spanNulls": False, "thresholdsStyle": {"mode": "dashed+area" if thresholds else "off"}},
        "thresholds": {"mode": "absolute", "steps": thresholds or [{"color": NEUTRAL, "value": None}]},
    }
    return {
        "type": "timeseries", "title": title, "description": desc, "datasource": DATASOURCE,
        "links": list(links), "targets": targets,
        "fieldConfig": {"defaults": defaults, "overrides": query_colours(targets)},
        "options": {"legend": {"displayMode": "table", "placement": "bottom", "calcs": ["lastNotNull", "max"]},
                    "tooltip": {"mode": "multi", "sort": "desc"}},
    }


def signal_graph(signal):
    levelled = signal.warn is not None or signal.crit is not None
    extra = {}
    if signal.zero_when_absent:
        extra["noValue"] = "0"
    if levelled and not signal.below:
        # An all-zero count otherwise gets a 0 to 100 axis; keep the levels in view instead.
        extra["custom"] = {"axisSoftMax": max(v for v in (signal.warn, signal.crit) if v is not None) * 1.2}
    if signal.below:
        # Near-zero growth sends hours-to-full toward infinity and flattens the range that matters.
        extra["max"] = signal.warn * 4
    return graph(signal.title, description(signal), [target(signal.expr, "{{namespace}}", "A")], signal.unit,
                 thresholds=steps(signal, ok=CLEAR) if levelled else None,
                 links=[{"title": "What to do", "url": signal.runbook, "targetBlank": True}], extra=extra)


def panel_graph(panel):
    targets = [target(expr, legend, chr(65 + i)) for i, (expr, legend) in enumerate(panel.queries)]
    more = read_more(panel.tab, panel.section)
    desc = f"{panel.description}\n\n{more}" if more else panel.description
    return graph(panel.title, desc, targets, panel.unit, stack=panel.stack,
                 extra={"noValue": "0"} if panel.empty_is_zero else None)


def intro(tab):
    links = read_more(tab, None) + " · " + anchor("Every signal, its levels and what it needs", REFERENCE)
    text = f"{INTROS[tab]}\n\n{links}"
    if tab == "Overview":
        text = f'<img src="data:image/svg+xml;base64,{WORDMARK}" alt="LangSmith" height="24">\n\n' + text
    return text


def sections(tab):
    order = []
    for name in [s.section for s in SIGNALS if s.tab == tab] + [p.section for p in PANELS if p.tab == tab]:
        if name not in order:
            order.append(name)
    if tab in SECTION_ORDER:
        order.sort(key=SECTION_ORDER[tab].index)
    return order


# Only this bundle's alerts, which all carry a signal label: every alert in a shared Prometheus, OpenShift's
# always-firing Watchdog among them, filled the table and painted every timeline (2026-12-10).
# Every alert of these rules that fires, as Prometheus records it (the ALERTS series): red bands on every
# timeline, so when a problem started is read off any graph. Needs the rules loaded (the chart's
# monitoring.prometheusRule or a file under rules/); without them it draws nothing.
ALERT_ANNOTATION = {
    "name": "Alerts firing", "enable": True, "iconColor": FAIL, "datasource": DATASOURCE,
    "expr": f'ALERTS{{alertstate="firing",signal!="",namespace=~"{NAMESPACE}"}}', "step": "60s",
    "titleFormat": "{{alertname}}", "textFormat": "{{namespace}}: {{signal}}", "tagKeys": "severity,namespace",
    "useValueForTime": False,
}


def firing_now():
    """Where, at the top: each firing alert, its installation, how long, and a link to what to do."""
    since = (f'time() - max by (alertname, namespace, signal, severity) (ALERTS_FOR_STATE{{signal!="",namespace=~"{NAMESPACE}"}})'
             f' and on (alertname, namespace) ALERTS{{alertstate="firing",signal!="",namespace=~"{NAMESPACE}"}}')
    return {
        "type": "table", "title": "Firing now", "datasource": DATASOURCE,
        "description": "Every LangSmith alert firing in the selected namespaces, the longest first. Empty means "
                       "nothing fires once the alert rules are installed (the chart's monitoring.prometheusRule, "
                       "or the rules files beside this dashboard); without them it is always empty.",
        "targets": [{"refId": "A", "expr": since, "instant": True, "range": False, "format": "table",
                     "datasource": DATASOURCE}],
        "transformations": [{"id": "organize", "options": {
            "excludeByName": {"Time": True},
            "indexByName": {"severity": 0, "alertname": 1, "namespace": 2, "Value": 3, "signal": 4},
            "renameByName": {"alertname": "Alert", "namespace": "Installation", "Value": "Firing for",
                             "severity": "Severity", "signal": "What to do"}}},
            {"id": "sortBy", "options": {"sort": [{"field": "Firing for", "desc": True}]}}],
        "fieldConfig": {"defaults": {"noValue": "Nothing firing", "custom": {"align": "left"}}, "overrides": [
            {"matcher": {"id": "byName", "options": "Firing for"}, "properties": [{"id": "unit", "value": "s"}]},
            {"matcher": {"id": "byName", "options": "Severity"}, "properties": [
                {"id": "custom.cellOptions", "value": {"type": "color-background", "mode": "basic"}},
                {"id": "mappings", "value": [{"type": "value", "options": {
                    "critical": {"color": FAIL_TILE, "index": 0, "text": "critical"},
                    "warning": {"color": WARN, "index": 1, "text": "warning"}}}]}]},
            {"matcher": {"id": "byName", "options": "What to do"}, "properties": [
                {"id": "links", "value": [{"title": "What to do", "targetBlank": True,
                                           "url": REFERENCE.split("#")[0] + "#${__value.raw}"}]}]}]},
        "options": {"showHeader": True, "cellHeight": "sm"},
    }


# The timelines an operator reads first, after collection: is work getting through, do users see errors,
# are reads slow, and is the buffer in front of the write path filling.
TRENDS = ("backlog-age", "api-errors", "slow-queries", "redis-memory")


def overview():
    grid = Grid()
    grid.text(intro("Overview"), 4)
    grid.add(firing_now(), WIDTH, 6)
    grid.row("Collection")
    for signal in SIGNALS:
        if signal.tab == "Overview":
            grid.add(tile(signal), 6, 4)
    for panel in PANELS:
        if panel.tab == "Overview" and panel.section == "Collection":
            grid.add(panel_graph(panel), 12, 8)
    grid.row("Workload and availability")
    for panel in PANELS:
        if panel.tab == "Overview" and panel.section == "Workload and availability":
            grid.add(figure(panel), 6, 4)
    grid.row("Trends")
    for panel in PANELS:
        if panel.tab == "Overview" and panel.section == "Trends":
            grid.add(panel_graph(panel), 8, 8)
    by_id = {s.id: s for s in SIGNALS}
    for signal_id in TRENDS:
        grid.add(signal_graph(by_id[signal_id]), 8, 8)
    for tab in TABS[1:]:
        levelled = [s for s in SIGNALS if s.tab == tab and (s.warn is not None or s.crit is not None)]
        if levelled:
            grid.row(f"Health: {tab.lower()}", optional=tab if tab in OPTIONAL_TABS else None)
            for signal in levelled:
                grid.add(tile(signal), 6, 4)
    return grid.panels


def path_tab(tab):
    grid = Grid()
    grid.text(intro(tab), 4)
    for section in sections(tab):
        grid.row(section, optional=section if section in OPTIONAL_SECTIONS or section in OPTIONAL_PODS else None)
        for signal in SIGNALS:
            if signal.tab == tab and signal.section == section:
                grid.add(signal_graph(signal), 8, 9)
        for panel in PANELS:
            if panel.tab == tab and panel.section == section:
                grid.add(panel_graph(panel), panel.width, 9)
    by_id = {s.id: s for s in SIGNALS}
    for signal_id in REPEATS.get(tab, ()):
        grid.add(signal_graph(by_id[signal_id]), 8, 9)
    return grid.panels


def tab_dashboard(tab):
    panels = overview() if tab == "Overview" else path_tab(tab)
    return {"title": tab, "panels": panels, "templating": {"list": VARIABLES},
            "annotations": {"list": [ALERT_ANNOTATION]}, "links": []}


def build_tabs():
    return [(tab, tab_dashboard(tab)) for tab in TABS]


def build_classic():
    """Every tab in one Classic dashboard: a row a section, titled with its tab."""
    panels, y = [], 0
    for tab, source in build_tabs():
        panels.append({"type": "row", "title": tab, "collapsed": False, "panels": [], "id": len(panels) + 1,
                       "gridPos": {"x": 0, "y": y, "w": WIDTH, "h": 1}})
        y += 1
        height = 0
        for panel in source["panels"]:
            panel = dict(panel, id=len(panels) + 1, gridPos=dict(panel["gridPos"], y=panel["gridPos"]["y"] + y))
            if panel["type"] == "row":
                panel["title"] = f"{tab}: {panel['title']}"
                panel.pop(OPTIONAL, None)
            panels.append(panel)
            height = max(height, panel["gridPos"]["y"] + panel["gridPos"]["h"] - y)
        y += height
    return {
        "title": "LangSmith Self-Hosted (Classic)", "uid": "smithdb-vitals", "schemaVersion": 39, "editable": True,
        "tags": ["langsmith"], "time": {"from": "now-6h", "to": "now"}, "refresh": "1m",
        "graphTooltip": 1, "templating": {"list": VARIABLES}, "annotations": {"list": [ALERT_ANNOTATION]}, "links": [],
        "panels": panels,
    }
