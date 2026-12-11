import json

from catalog.render import condition
from catalog.signals import SIGNALS
from components.langsmith.grafana import build_tabs
from components.sandboxes.grafana import build_dashboard, prom_query


def concrete(query, namespace="unit"):
    values = {
        "sandbox_cluster": "unit",
        "namespace": namespace,
        "sandbox_job": "langsmith-sandbox-host",
        "juicefs_job": "langsmith-sandbox-juicefs",
    }
    for name, value in values.items():
        query = query.replace("${" + name + ":regex}", value)
    return query.replace("$__rate_interval", "1m").replace("$__range", "5m")


def cases():
    queries = {
        concrete(target["expr"])
        for panel in build_dashboard()["panels"]
        for target in panel.get("targets", [])
    }
    empty = {
        "name": "All generated queries parse and missing metrics remain unknown",
        "interval": "1m",
        "promql_expr_test": [
            {"expr": expr, "eval_time": "5m", "exp_samples": []}
            for expr in sorted(queries)
        ],
    }
    scope = '{cluster="unit",namespace="unit",job="langsmith-sandbox-host"'
    total, _ = prom_query(
        "sum:langsmith_sandbox_host_operations.count{$env,$cluster,$namespace}.as_count()",
        totals=True,
    )
    unstaged, _ = prom_query(
        "sum:langsmith_sandbox_host_operations.count{$env,$cluster,$namespace,outcome:error,failed_stage:}.as_count()",
        totals=True,
    )
    live, _ = prom_query(
        "sum:langsmith_sandbox_host_live_sandboxes{$env,$cluster,$namespace}.fill(last,60)",
        snapshot=True,
    )
    ready, _ = prom_query(
        "sum:langsmith_sandbox_host_pool_ready_hosts{$env,$cluster,$namespace}.fill(null)",
        snapshot=True,
    )
    ready_by_pool, _ = prom_query(
        "max:langsmith_sandbox_host_pool_ready_hosts{$env,$cluster,$namespace} by {pool}.fill(null)",
    )
    behavior = {
        "name": "Counter resets, absent stages, stale hosts and leader handoffs",
        "interval": "1m",
        "input_series": [
            {
                "series": "langsmith_sandbox_host_operations_total"
                + scope
                + ',instance="a",outcome="error",failed_stage=""}',
                "values": "0 1 2 3 4 5",
            },
            {
                "series": "langsmith_sandbox_host_operations_total"
                + scope
                + ',instance="b",outcome="error"}',
                "values": "0 1 2 0 1 2",
            },
            {
                "series": "langsmith_sandbox_host_operations_total"
                + scope
                + ',instance="c",outcome="ok",failed_stage=""}',
                "values": "0 1 2 3 4 5",
            },
            {
                "series": "langsmith_sandbox_host_live_sandboxes"
                + scope
                + ',instance="gone"}',
                "values": "9 _ _",
            },
            {
                "series": "langsmith_sandbox_host_live_sandboxes"
                + scope
                + ',instance="fresh"}',
                "values": "2 2 2",
            },
            {
                "series": "langsmith_sandbox_host_pool_ready_hosts"
                + scope
                + ',instance="old-leader"}',
                "values": "3 _ _",
            },
            {
                "series": "langsmith_sandbox_host_pool_ready_hosts"
                + scope
                + ',instance="new-leader"}',
                "values": "_ 2 2",
            },
        ],
        "promql_expr_test": [
            {
                "expr": concrete(total),
                "eval_time": "5m",
                "exp_samples": [{"labels": "{}", "value": 13.75}],
            },
            {
                "expr": concrete(unstaged),
                "eval_time": "5m",
                "exp_samples": [{"labels": "{}", "value": 8.75}],
            },
            {
                "expr": concrete(live),
                "eval_time": "2m",
                "exp_samples": [{"labels": "{}", "value": 2}],
            },
            {
                "expr": concrete(ready),
                "eval_time": "2m",
                "exp_samples": [{"labels": "{}", "value": 2}],
            },
        ],
    }
    shared = {
        "name": "Shared namespaces include both components without dropping Sandbox cluster scope",
        "interval": "1m",
        "input_series": [
            {
                "series": "langsmith_sandbox_host_live_sandboxes"
                + scope
                + ',instance="selected"}',
                "values": "8 8 8",
            },
            {
                "series": 'langsmith_sandbox_host_live_sandboxes{cluster="other",namespace="unit",job="langsmith-sandbox-host"}',
                "values": "80 80 80",
            },
            {
                "series": 'ingest_pending_segment_entry_count{namespace="unit"}',
                "values": "12 12 12",
            },
            {
                "series": 'ingest_pending_segment_entry_count{namespace="smithdb"}',
                "values": "42 42 42",
            },
            {
                "series": 'ingest_pending_segment_entry_count{namespace="unselected"}',
                "values": "999 999 999",
            },
        ],
        "promql_expr_test": [
            {
                "expr": concrete(live),
                "eval_time": "2m",
                "exp_samples": [{"labels": "{}", "value": 8}],
            },
            {
                "expr": concrete(live, "unit|smithdb"),
                "eval_time": "2m",
                "exp_samples": [{"labels": "{}", "value": 8}],
            },
            {"expr": concrete(live, "missing"), "eval_time": "2m", "exp_samples": []},
            {
                "expr": 'sum(ingest_pending_segment_entry_count{namespace=~"unit"})',
                "eval_time": "2m",
                "exp_samples": [{"labels": "{}", "value": 12}],
            },
            {
                "expr": 'sum(ingest_pending_segment_entry_count{namespace=~"unit|smithdb"})',
                "eval_time": "2m",
                "exp_samples": [{"labels": "{}", "value": 54}],
            },
        ],
    }
    pools = {
        "name": "Ready hosts add pools, and a pool's overlapping leaders count once",
        "interval": "1m",
        "input_series": [
            {
                "series": "langsmith_sandbox_host_pool_ready_hosts"
                + scope
                + ',instance="old-leader",pool="default"}',
                "values": "3 3 3",
            },
            {
                "series": "langsmith_sandbox_host_pool_ready_hosts"
                + scope
                + ',instance="new-leader",pool="default"}',
                "values": "_ _ 2 2 2",
            },
            {
                "series": "langsmith_sandbox_host_pool_ready_hosts"
                + scope
                + ',instance="leader",pool="next"}',
                "values": "4 4 4 4 4",
            },
        ],
        "promql_expr_test": [
            {
                "expr": concrete(ready),
                "eval_time": "150s",
                "exp_samples": [{"labels": "{}", "value": 7}],
            },
            {
                "expr": concrete(ready),
                "eval_time": "4m",
                "exp_samples": [{"labels": "{}", "value": 6}],
            },
            {
                "expr": concrete(ready_by_pool),
                "eval_time": "4m",
                "exp_samples": [
                    {"labels": '{pool="default"}', "value": 2},
                    {"labels": '{pool="next"}', "value": 4},
                ],
            },
        ],
    }
    return {
        "rule_files": [],
        "evaluation_interval": "1m",
        "tests": [empty, behavior, shared, pools, autoscaler_at_max()] + catalog_cases(),
    }


SIGNAL = {s.id: s for s in SIGNALS}
NS = 'namespace="unit"'


def fires(signal_id, series, at):
    """The alert expression holds for the selected namespace, once: the alert fires."""
    return {"name": f"{signal_id} fires", "interval": "1m", "input_series": series,
            "promql_expr_test": [{"expr": f"count by (namespace) ({condition(SIGNAL[signal_id], 'unit')})",
                                  "eval_time": at, "exp_samples": [{"labels": '{namespace="unit"}', "value": 1}]}]}


def quiet(signal_id, series, at):
    return {"name": f"{signal_id} stays quiet", "interval": "1m", "input_series": series,
            "promql_expr_test": [{"expr": condition(SIGNAL[signal_id], "unit"), "eval_time": at,
                                  "exp_samples": []}]}


def autoscaler_at_max():
    """The tile counts an autoscaler at its maximum only if it could grow: a pinned one is always there."""
    hpa = 'kube_horizontalpodautoscaler_%s{namespace="unit",horizontalpodautoscaler="%s"}'
    series = [{"series": hpa % (metric, name), "values": f"{value}x5"}
              for name, (now, low, high) in {"ingest-queue": (15, 3, 15), "backend": (2, 2, 2)}.items()
              for metric, value in (("status_current_replicas", now), ("spec_min_replicas", low), ("spec_max_replicas", high))]
    return {"name": "autoscaler-at-max counts only autoscalers that can grow", "interval": "1m", "input_series": series,
            "promql_expr_test": [{"expr": SIGNAL["autoscaler-at-max"].expr.replace("{ns}", "unit"), "eval_time": "4m",
                                  "exp_samples": [{"labels": '{namespace="unit"}', "value": 1}]}]}


def catalog_cases():
    queries = {
        target["expr"].replace("${namespace:regex}", "unit").replace("$__rate_interval", "1m")
        for _, tab in build_tabs()
        for panel in tab["panels"]
        for target in panel.get("targets", [])
    } | {condition(signal, "unit") for signal in SIGNALS if signal.alerting}
    parse = {
        "name": "Every catalog query and alert expression parses",
        "interval": "1m",
        "promql_expr_test": [{"expr": expr, "eval_time": "5m", "exp_samples": []} for expr in sorted(queries)],
    }
    run_failure = f'langsmith_ingest_task_failures_total{{{NS},task="persist_batched_runs",attempt="%s"}}'
    smithdb_pod = f'kube_pod_status_phase{{{NS},pod="ls-smithdb-query-7c9d8f-x1b2c",phase="Running"}}'
    deployment = 'kube_deployment_%s{namespace="unit",deployment="%s"}'
    writes = 'server_requests_duration_count{namespace="unit",type="grpc",path="/ingestion.IngestionService/Ingest",status="%s"}'
    restarts = 'kube_pod_container_status_restarts_total{namespace="unit",pod="p",container="c"}'
    reads = 'server_requests_duration_count{namespace="unit",pod="%s",path="/query.QueryService/Runs",status="%s"}'
    waiting = 'kube_pod_container_status_waiting_reason{namespace="unit",pod="p",container="c",reason="%s"}'
    wait = 'lg_api_run_queue_wait_time_1st_attempt_bucket{namespace="unit",pod="ls-standalone-polly-queue-7c9-x1",le="%s"}'
    agent_http = 'lg_api_http_requests_total{namespace="unit",pod="ls-standalone-polly-api-server-7c9-x1",status="%s"}'
    responses = 'langsmith_http_responses_total{namespace="unit",app_name="backend",path="/runs/query",status_code="%s"}'
    return [
        parse,
        # A run's last attempt is 12: earlier attempts are retried, not lost.
        fires("runs-lost", [{"series": run_failure % "12", "values": "0 0 1 1 1"}], "4m"),
        quiet("runs-lost", [{"series": run_failure % "11", "values": "0 5 10 15 20"}], "4m"),
        # Feedback mutations retry 25 times, batches 12: attempt 12 of a mutation is not a loss.
        fires("feedback-lost", [{"series": f'langsmith_ingest_task_failures_total{{{NS},task="smithdb_feedback_mutation",attempt="25"}}',
                                 "values": "0 0 2 2 2"}], "4m"),
        quiet("feedback-lost", [{"series": f'langsmith_ingest_task_failures_total{{{NS},task="smithdb_feedback_mutation",attempt="12"}}',
                                 "values": "0 0 2 2 2"}], "4m"),
        # SmithDB pods run but none of their metrics arrive: the collection was never applied.
        fires("metrics-missing", [{"series": smithdb_pod, "values": "1 1 1"}], "2m"),
        # SmithDB's metastore runs as postgres-smithdb-0 beside it and exports no SmithDB metric.
        quiet("metrics-missing", [{"series": 'kube_pod_status_phase{namespace="unit",pod="postgres-smithdb-0",phase="Running"}', "values": "1 1 1"}], "2m"),
        quiet("metrics-missing", [{"series": smithdb_pod, "values": "1 1 1"},
                                  {"series": f'sys_jemalloc_resident_bytes{{{NS},pod="ls-smithdb-query-7c9d8f-x1b2c"}}', "values": "5 5 5"}], "2m"),
        # A deployment scaled to zero on purpose is not down.
        fires("no-pods", [{"series": deployment % ("status_replicas_available", "ingest-queue"), "values": "0 0 0"},
                          {"series": deployment % ("spec_replicas", "ingest-queue"), "values": "3 3 3"}], "2m"),
        quiet("no-pods", [{"series": deployment % ("status_replicas_available", "playground"), "values": "0 0 0"},
                          {"series": deployment % ("spec_replicas", "playground"), "values": "0 0 0"}], "2m"),
        # 49 failures of 49 writes is 100%, but too few to page; 60 of 100 pages.
        quiet("smithdb-write-failures", [{"series": writes % "14", "values": "0 49x20"}], "15m"),
        fires("smithdb-write-failures", [{"series": writes % "14", "values": "0+60x20"},
                                         {"series": writes % "0", "values": "0+40x20"}], "15m"),
        fires("compaction-stopped", [{"series": 'compaction_queue_job_count{namespace="unit",job_kind="trace_runs_compaction",status="pending"}', "values": "4 4 4"}], "2m"),
        quiet("compaction-stopped", [{"series": 'compaction_queue_job_count{namespace="unit",job_kind="trace_runs_compaction",status="pending"}', "values": "4 4 4"},
                                     {"series": 'compaction_worker_running_tasks{namespace="unit",job_kind="trace_runs_compaction"}', "values": "1 1 1"}], "2m"),
        # increase() extrapolates one restart to about 1.07; rounding keeps the docs' whole counts.
        fires("restarts", [{"series": restarts, "values": "0 0 0 1 2 3 3 3"}], "7m"),
        quiet("restarts", [{"series": restarts, "values": "0 0 0 1 1 1 1 1"}], "7m"),
        fires("oom-killed", [{"series": restarts, "values": "0 0 1 1 1"},
                             {"series": 'kube_pod_container_status_last_terminated_reason{namespace="unit",pod="p",container="c",reason="OOMKilled"}',
                              "values": "1 1 1 1 1"}], "4m"),
        # Hours to full alerts below its level: 1 GiB left, growing 1 GiB an hour.
        fires("redis-hours-to-full", [{"series": 'redis_memory_max_bytes{namespace="unit"}', "values": "8589934592x120"},
                                      {"series": 'redis_memory_used_bytes{namespace="unit"}', "values": f"{7 * 2**30 - 2**30}+{2**30 // 60}x120"}], "60m"),
        quiet("redis-hours-to-full", [{"series": 'redis_memory_max_bytes{namespace="unit"}', "values": "8589934592x120"},
                                      {"series": 'redis_memory_used_bytes{namespace="unit"}', "values": "1073741824x120"}], "60m"),
        # The selected namespace only: another installation's backlog is not this one's.
        quiet("backlog-age", [{"series": 'langsmith_asynq_queue_latency_seconds{namespace="other",queue="ingestion"}', "values": "4000 4000"}], "1m"),
        fires("backlog-age", [{"series": 'langsmith_asynq_queue_latency_seconds{namespace="unit",queue="ingestion_2"}', "values": "4000 4000"}], "1m"),
        # The agent server records run waits in milliseconds: runs waiting 5 to 10 minutes fire, a second does not.
        fires("agent-run-wait", [{"series": wait % "300000", "values": "0x20"},
                                 {"series": wait % "600000", "values": "0+5x20"},
                                 {"series": wait % "+Inf", "values": "0+5x20"}], "15m"),
        quiet("agent-run-wait", [{"series": wait % "1000", "values": "0+5x20"},
                                 {"series": wait % "+Inf", "values": "0+5x20"}], "15m"),
        # As SmithDB's writes: half the requests failing pages, 49 failures in all do not.
        fires("agent-api-errors", [{"series": agent_http % "500", "values": "0+10x20"},
                                   {"series": agent_http % "200", "values": "0+10x20"}], "15m"),
        quiet("agent-api-errors", [{"series": agent_http % "500", "values": "0 49x20"}], "15m"),
        fires("api-errors", [{"series": responses % "503", "values": "0+10x20"},
                             {"series": responses % "200", "values": "0+10x20"}], "15m"),
        quiet("api-errors", [{"series": responses % "503", "values": "0 49x20"}], "15m"),
        # One pool failing half its reads fires, though the busy healthy pool beside it keeps the average under 5%.
        fires("query-failures", [{"series": reads % ("ls-smithdb-stats-query-7c9-x1", "14"), "values": "0+10x20"},
                                 {"series": reads % ("ls-smithdb-stats-query-7c9-x1", "0"), "values": "0+10x20"},
                                 {"series": reads % ("ls-smithdb-query-7c9d8f-x1b2c", "0"), "values": "0+400x20"}], "15m"),
        # The licence check: platform-backend's crash loop, not another component's.
        fires("licence-check-failing", [{"series": 'kube_pod_container_status_waiting_reason{namespace="unit",pod="ls-platform-backend-7c9-x1",container="platform-backend",reason="CrashLoopBackOff"}', "values": "1x10"}], "6m"),
        quiet("licence-check-failing", [{"series": 'kube_pod_container_status_waiting_reason{namespace="unit",pod="ls-ingest-queue-7c9-x1",container="ingest-queue",reason="CrashLoopBackOff"}', "values": "1x10"}], "6m"),
        # A crash loop is a failure; a container still being created is not.
        fires("pods-not-starting", [{"series": waiting % "CrashLoopBackOff", "values": "1x10"}], "5m"),
        quiet("pods-not-starting", [{"series": waiting % "ContainerCreating", "values": "1x10"}], "5m"),
        # The rule files for every namespace fire only where LangSmith runs: a crash loop in a shared
        # cluster's own namespace stays quiet, the same one beside platform-backend fires.
        {"name": "rules over every namespace skip namespaces LangSmith does not run in", "interval": "1m",
         "input_series": [{"series": 'kube_pod_container_status_waiting_reason{namespace="openshift-monitoring",pod="p",container="c",reason="CrashLoopBackOff"}', "values": "1x10"},
                          {"series": 'kube_pod_container_status_waiting_reason{namespace="unit",pod="p",container="c",reason="CrashLoopBackOff"}', "values": "1x10"},
                          {"series": 'kube_deployment_spec_replicas{namespace="unit",deployment="ls-platform-backend"}', "values": "1x10"}],
         "promql_expr_test": [{"expr": f"count by (namespace) ({condition(SIGNAL['pods-not-starting'], '.+', scoped=False)})",
                               "eval_time": "5m", "exp_samples": [{"labels": '{namespace="unit"}', "value": 1}]}]},
        # Expiry alerts below its level: 3 days left fires, 60 does not.
        fires("certificate-expiry", [{"series": 'certmanager_certificate_expiration_timestamp_seconds{namespace="unit",name="langsmith-tls"}',
                                      "values": f"{3 * 86400}x10"}], "5m"),
        quiet("certificate-expiry", [{"series": 'certmanager_certificate_expiration_timestamp_seconds{namespace="unit",name="langsmith-tls"}',
                                      "values": f"{60 * 86400}x10"}], "5m"),
    ]


if __name__ == "__main__":
    print(json.dumps(cases(), indent=2))
