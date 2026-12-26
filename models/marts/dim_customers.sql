-- One row per registration, including customers who never converted.
select
    c.customer_id,
    c.registered_date,
    c.acquisition_channel,
    min(case when o.is_converted = 1 then o.order_date end) as first_order_date,
    coalesce(sum(o.is_converted), 0) as converted_orders,
    coalesce(sum(o.net_revenue_cents), 0) as lifetime_net_revenue_cents
from {{ ref('stg_customers') }} c
left join {{ ref('fct_orders') }} o on c.customer_id = o.customer_id
group by c.customer_id, c.registered_date, c.acquisition_channel
