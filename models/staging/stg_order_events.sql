select
    event_id,
    order_id,
    customer_id,
    cast(ordered_at as date) as order_date,
    effective_at,
    status,
    gross_cents,
    refund_cents,
    ingest_batch
from {{ source('raw', 'order_events') }}
