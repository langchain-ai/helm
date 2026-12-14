-- This query exports all pending remote metrics with node or run usage,
-- plus the earliest tagged idle row per Agent Server instance per UTC day.
-- It also sets backfill_id to a common random UUID for tracking
-- and sets backfilled_at to the current timestamp.
-- Every pending row is stamped, so the update script closes them all out, while
-- idle rows are capped at one per tagged Agent Server per UTC day across runs:
-- a day already exported by an earlier backfill (or already sent) is skipped.
-- Numeric strings count as usage; malformed or non-numeric values count as neither usage nor idle.

WITH backfill_info AS (
    SELECT
        gen_random_uuid() AS backfill_id,
        now() AS backfilled_at
),
backfill_txns AS (
  UPDATE remote_metrics rm
  SET backfill_id = backfill_info.backfill_id,
      backfilled_at = backfill_info.backfilled_at
  FROM backfill_info
  WHERE rm.reported_status = 'pending'
  RETURNING
      id,
      from_timestamp,
      to_timestamp,
      received_at,
      measures,
      tags,
      logs,
      reported_status,
      num_failed_metronome_send_attempts,
      tenant_id,
      self_hosted_customer_id,
      rm.backfill_id,
      rm.backfilled_at
),
idle_ids AS (
    SELECT DISTINCT ON (
        bt.tags->>'langgraph.platform.instance_id',
        date_trunc('day', bt.from_timestamp AT TIME ZONE 'UTC')
    )
        bt.id,
        bt.tags->>'langgraph.platform.instance_id' AS instance_id,
        date_trunc('day', bt.from_timestamp AT TIME ZONE 'UTC') AS usage_day
    FROM backfill_txns bt
    WHERE NULLIF(bt.tags->>'langgraph.platform.instance_id', '') IS NOT NULL
      AND jsonb_typeof(bt.measures) = 'object'
      AND bt.measures @? '$ ? ((!exists(@."langgraph.platform.nodes") || (@."langgraph.platform.nodes".type() == "number" && @."langgraph.platform.nodes" == 0)) && (!exists(@."langgraph.platform.runs") || (@."langgraph.platform.runs".type() == "number" && @."langgraph.platform.runs" == 0)))'
    ORDER BY
        bt.tags->>'langgraph.platform.instance_id',
        date_trunc('day', bt.from_timestamp AT TIME ZONE 'UTC'),
        bt.from_timestamp,
        bt.id
),
new_idle_ids AS (
    SELECT idle_ids.id
    FROM idle_ids
    WHERE NOT EXISTS (
        SELECT 1
        FROM remote_metrics prev
        WHERE prev.reported_status IN ('sent', 'sent-backfilled')
          AND prev.tags->>'langgraph.platform.instance_id' = idle_ids.instance_id
          AND date_trunc('day', prev.from_timestamp AT TIME ZONE 'UTC') = idle_ids.usage_day
          AND jsonb_typeof(prev.measures) = 'object'
          AND prev.measures @? '$ ? ((!exists(@."langgraph.platform.nodes") || (@."langgraph.platform.nodes".type() == "number" && @."langgraph.platform.nodes" == 0)) && (!exists(@."langgraph.platform.runs") || (@."langgraph.platform.runs".type() == "number" && @."langgraph.platform.runs" == 0)))'
    )
),
export_rows AS (
    SELECT bt.*
    FROM backfill_txns bt
    WHERE bt.measures @? '$ ? (@."langgraph.platform.nodes".double() > 0 || @."langgraph.platform.runs".double() > 0)'

    UNION ALL

    SELECT bt.*
    FROM new_idle_ids
    JOIN backfill_txns bt ON bt.id = new_idle_ids.id
)
SELECT
    bt.*,
    t.organization_id,
    :'customer_id' AS customer_id,
    :'customer_name' AS customer_name
FROM export_rows bt
LEFT JOIN tenants t ON bt.tenant_id = t.id
ORDER BY bt.received_at DESC;
