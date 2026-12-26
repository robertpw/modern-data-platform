{{
    config(
        materialized='incremental',
        unique_key='order_id',
        incremental_strategy='merge' if target.type == 'bigquery' else 'delete+insert',
        on_schema_change='fail'
    )
}}
{% if target.type == 'bigquery' %}
    {{ config(partition_by={'field': 'order_date', 'data_type': 'date'}, cluster_by=['customer_id', 'status']) }}
{% endif %}

with changed_orders as (
    select b.*
    from {{ ref('int_order_event_bounds') }} b
    {% if is_incremental() %}
    left join {{ this }} current_fact on b.order_id = current_fact.order_id
    where current_fact.order_id is null
       or b.latest_ingest_batch <> current_fact.latest_ingest_batch
       or b.source_event_count <> current_fact.source_event_count
    {% endif %}
),
ranked as (
    select
        e.*,
        c.latest_ingest_batch,
        c.source_event_count,
        row_number() over (
            partition by e.order_id
            order by e.effective_at desc, e.event_id desc
        ) as snapshot_rank
    from {{ ref('stg_order_events') }} e
    inner join changed_orders c on e.order_id = c.order_id
)
select
    order_id,
    customer_id,
    order_date,
    effective_at as last_effective_at,
    event_id as latest_event_id,
    status,
    gross_cents as order_value_cents,
    case when status in ('paid', 'refunded') then gross_cents else 0 end as booked_cents,
    refund_cents,
    case when status in ('paid', 'refunded') then gross_cents - refund_cents else 0 end as net_revenue_cents,
    case when status in ('paid', 'refunded') then 1 else 0 end as is_converted,
    latest_ingest_batch,
    source_event_count
from ranked
where snapshot_rank = 1
