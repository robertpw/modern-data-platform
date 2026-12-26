-- Registration cohort based on month, including customers without paid orders.
select
    {{ dbt.date_trunc('month', 'registered_date') }} as registration_month,
    acquisition_channel,
    count(*) as registered_customers,
    sum(case when first_order_date is not null then 1 else 0 end) as converted_customers,
    sum(converted_orders) as converted_orders,
    sum(lifetime_net_revenue_cents) as lifetime_net_revenue_cents
from {{ ref('dim_customers') }}
group by 1, 2
