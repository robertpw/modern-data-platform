with customers as (
    select count(*) as customers, sum(lifetime_net_revenue_cents) as net
    from {{ ref('dim_customers') }}
),
cohort as (
    select sum(registered_customers) as customers, sum(lifetime_net_revenue_cents) as net
    from {{ ref('mart_customer_cohorts') }}
)
select customers.*
from customers cross join cohort
where customers.customers <> coalesce(cohort.customers, 0)
   or coalesce(customers.net, 0) <> coalesce(cohort.net, 0)
