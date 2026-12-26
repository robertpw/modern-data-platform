with fact as (
    select count(*) as orders, sum(booked_cents) as booked, sum(refund_cents) as refunds, sum(net_revenue_cents) as net
    from {{ ref('fct_orders') }}
),
mart as (
    select sum(orders) as orders, sum(booked_cents) as booked, sum(refund_cents) as refunds, sum(net_revenue_cents) as net
    from {{ ref('mart_daily_channel') }}
)
select fact.*
from fact cross join mart
where fact.orders <> coalesce(mart.orders, 0)
   or coalesce(fact.booked, 0) <> coalesce(mart.booked, 0)
   or coalesce(fact.refunds, 0) <> coalesce(mart.refunds, 0)
   or coalesce(fact.net, 0) <> coalesce(mart.net, 0)
