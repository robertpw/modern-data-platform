select *
from {{ ref('fct_orders') }}
where order_value_cents < 0 or refund_cents < 0 or refund_cents > order_value_cents
   or net_revenue_cents <> booked_cents - refund_cents
   or (is_converted = 0 and (booked_cents <> 0 or refund_cents <> 0 or net_revenue_cents <> 0))
   or (is_converted = 1 and booked_cents <> order_value_cents)
