"""Check this bundle against a live Prometheus: does each signal and panel get data from this installation?

    python3 verify_live.py --prometheus http://localhost:9090 --namespace langsmith [--bearer-token-file F]

The catalog's metric names are read from LangSmith's and SmithDB's source (catalog/metric_names.json), and
promtool proves every query parses; neither proves a running install serves them under those names, on
those ports, with those labels. This asks the install. For each signal and panel it says whether every
metric it reads has series in the namespace, and if not, which collection requirement is missing; for
each scrape target whether it is up; for each alert whether its expression evaluates. Works wherever the
Prometheus HTTP API answers: a Prometheus, OpenShift's Thanos Querier (with a bearer token), Amazon
Managed Service for Prometheus through a SigV4 proxy, Google's managed service through its frontend.

A metric that is absent is not always a fault: a component the release does not run has none, and the
dashboard hides its tab. The report says which component each missing metric belongs to, so a person
reads it; it exits 1 only when a scrape target is down or an alert fails to evaluate.
"""
import argparse
import json
import re
import sys
import urllib.parse
import urllib.request

from catalog.panels import PANELS
from catalog.render import condition
from catalog.signals import NEEDS, SIGNALS


def metrics_in(expr):
    """Metric names an expression selects, by name or by an exact __name__ pattern."""
    names = set(re.findall(r"([a-zA-Z_][a-zA-Z0-9_]*)\{", expr))
    for pattern in re.findall(r'__name__=~"([^"]+)"', expr):
        names.add("~" + pattern)
    return {re.sub(r"_(bucket|count|sum)$", "", n) if not n.startswith("~") else n for n in names}


class Prometheus:
    def __init__(self, url, token=None):
        self.url, self.token = url.rstrip("/"), token

    def query(self, promql):
        req = urllib.request.Request(f"{self.url}/api/v1/query?" + urllib.parse.urlencode({"query": promql}))
        if self.token:
            req.add_header("Authorization", f"Bearer {self.token}")
        with urllib.request.urlopen(req, timeout=30) as r:
            body = json.loads(r.read())
        if body.get("status") != "success":
            raise RuntimeError(body.get("error", "query failed"))
        return body["data"]["result"]


def present(prom, metric, ns):
    """Series of a metric (or a histogram's _count, a counter's _total) in the namespace over the last 15
    minutes: a series written once a scrape interval or less is still there, not read as missing."""
    pattern = metric[1:] if metric.startswith("~") else "|".join(re.escape(metric) + s for s in ("", "_count", "_total", "_bucket"))
    return bool(prom.query(f'count(last_over_time({{__name__=~"{pattern}",namespace=~"{ns}"}}[15m]))'))


def report(prom, ns):
    failed = False
    print(f"Scrape targets in {ns}")
    for row in prom.query(f'up{{namespace=~"{ns}"}}'):
        m, up = row["metric"], row["value"][1] == "1"
        failed |= not up
        print(f"  {'up  ' if up else 'DOWN'}  {m.get('job', '')}  {m.get('pod', m.get('instance', ''))}  {m.get('endpoint', '')}")
    print("\nSignals")
    for s in SIGNALS:
        missing = sorted(n for n in metrics_in(s.expr) if not present(prom, n, ns))
        # A counter or a labelled gauge appears on its first event: until one, a signal that reads empty as
        # healthy is empty, not missing (task failures, rejections, tool calls on an idle install).
        state = "data" if not missing else "empty" if s.zero_when_absent else "NO DATA"
        why = (f"  missing {', '.join(missing)}; needs: {'; '.join(NEEDS[n] for n in s.needs)}" if missing and state == "NO DATA"
               else f"  no series yet: {', '.join(missing)} appear on their first event" if missing else "")
        print(f"  {state:<8} {s.id}{why}")
        if s.alerting:
            try:
                prom.query(condition(s, ns))
            except Exception as e:  # noqa: BLE001 - the report names the alert and Prometheus's reason
                failed = True
                print(f"  ALERT FAILS TO EVALUATE {s.id}: {e}")
    print("\nPanels")
    for p in PANELS:
        names = set().union(*(metrics_in(q) for q, _ in p.queries))
        missing = sorted(n for n in names if not present(prom, n, ns))
        print(f"  {'data' if not missing else 'NO DATA':<8} {p.tab}: {p.title}" + (f"  missing {', '.join(missing)}" if missing else ""))
    return failed


def main():
    a = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    a.add_argument("--prometheus", required=True, help="the Prometheus HTTP API's base URL")
    a.add_argument("--namespace", required=True, help="LangSmith's namespace (a regex selects several)")
    a.add_argument("--bearer-token-file", help="a token for a Prometheus behind auth, such as OpenShift's Thanos")
    args = a.parse_args()
    token = open(args.bearer_token_file).read().strip() if args.bearer_token_file else None
    sys.exit(1 if report(Prometheus(args.prometheus, token), args.namespace) else 0)


if __name__ == "__main__":
    main()
