-- Reconcile incremental rebuild coverage against source latest version.
with expected as (
    select
        order_id, event_id, ingest_batch,
        row_number() over(partition by order_id order by effective_at desc, event_id desc) as rank
    from {{ ref('stg_order_events') }}
), latest as (
    select order_id, event_id from expected where rank = 1
)
select coalesce(l.order_id, f.order_id) as order_id
from latest l
full outer join {{ ref('fct_orders') }} f on l.order_id = f.order_id
where l.event_id is distinct from f.latest_event_id
