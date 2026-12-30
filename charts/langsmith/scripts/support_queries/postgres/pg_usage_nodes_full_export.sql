-- This query exports all non-skipped remote metrics with node or run usage,
-- plus the earliest tagged idle row per Agent Server instance per UTC day.
-- Numeric strings count as usage; malformed or non-numeric values count as neither usage nor idle.

WITH idle_ids AS (
    SELECT DISTINCT ON (
        rm.tags->>'langgraph.platform.instance_id',
        date_trunc('day', rm.from_timestamp AT TIME ZONE 'UTC')
    ) rm.id
    FROM remote_metrics rm
    WHERE rm.reported_status <> 'skipped'
      AND NULLIF(rm.tags->>'langgraph.platform.instance_id', '') IS NOT NULL
      AND jsonb_typeof(rm.measures) = 'object'
      AND rm.measures @? '$ ? ((!exists(@."langgraph.platform.nodes") || (@."langgraph.platform.nodes".type() == "number" && @."langgraph.platform.nodes" == 0)) && (!exists(@."langgraph.platform.runs") || (@."langgraph.platform.runs".type() == "number" && @."langgraph.platform.runs" == 0)))'
    ORDER BY
        rm.tags->>'langgraph.platform.instance_id',
        date_trunc('day', rm.from_timestamp AT TIME ZONE 'UTC'),
        (rm.reported_status IN ('sent', 'sent-backfilled', 'should_not_report')),
        rm.from_timestamp,
        rm.id
), export_rows AS (
    SELECT rm.*
    FROM remote_metrics rm
    WHERE rm.reported_status <> 'skipped'
      AND rm.measures @? '$ ? (@."langgraph.platform.nodes".double() > 0 || @."langgraph.platform.runs".double() > 0)'

    UNION ALL

    SELECT rm.*
    FROM idle_ids
    JOIN remote_metrics rm ON rm.id = idle_ids.id
)
SELECT
    rm.id,
    rm.from_timestamp,
    rm.to_timestamp,
    rm.received_at,
    rm.measures,
    rm.tags,
    rm.logs,
    rm.reported_status,
    rm.num_failed_metronome_send_attempts,
    rm.tenant_id,
    rm.self_hosted_customer_id,
    rm.backfill_id,
    rm.backfilled_at,
    t.organization_id
FROM export_rows rm
LEFT JOIN tenants t ON rm.tenant_id = t.id
ORDER BY rm.received_at DESC;
