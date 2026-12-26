-- Booking-date cohorts; late refunds restate historical booking-date revenue.
select
    o.order_date,
    c.acquisition_channel,
    count(*) as orders,
    sum(o.is_converted) as converted_orders,
    sum(case when o.is_converted = 1 and o.order_date = c.first_order_date then 1 else 0 end) as first_day_orders,
    sum(o.booked_cents) as booked_cents,
    sum(o.refund_cents) as refund_cents,
    sum(o.net_revenue_cents) as net_revenue_cents
from {{ ref('fct_orders') }} o
join {{ ref('dim_customers') }} c on o.customer_id = c.customer_id
group by o.order_date, c.acquisition_channel
