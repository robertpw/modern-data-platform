-- Per-order arrival watermark; separate from the business-effective timestamp.
-- A count also detects a previously unseen event in an already processed batch.
select
    order_id,
    max(ingest_batch) as latest_ingest_batch,
    count(*) as source_event_count
from {{ ref('stg_order_events') }}
group by order_id
