# Metric contract

All timestamps are interpreted in UTC. Amounts are integer USD cents. A **converted order** is an order whose latest full state is `paid` or `refunded`. A refunded state can represent a partial or full refund. Cancelled and pending orders are unconverted.

| Metric | Definition | Caveat |
|---|---|---|
| orders | Count of unique order IDs, all statuses | An order is not a session or an order item |
| converted_orders | Count of paid/refunded order IDs | Includes fully refunded converted orders |
| booked_cents | Full gross cents for converted orders; zero otherwise | Not recognized revenue |
| refund_cents | Cumulative refunded amount from latest snapshot | Not sum of snapshot values |
| net_revenue_cents | booked_cents - refund_cents | Net booking value, not accounting revenue |
| first_order_date | Earliest booking date with a converted order for a customer | Null for non-buyers |
| first_day_orders | Converted orders placed on a customer's first converted order date | Multiple first-day orders count separately; not unique new customers |
| registered_customers | Distinct customers per registration month and registration channel | Includes all registered non-buyers |
| converted_customers | Registered customers with at least one converted order | Lifetime-to-date, cohorts have different ages |
| lifetime_net_revenue_cents | Sum of net bookings for all current converted orders per customer | Restated when a late order snapshot arrives |

Daily metrics are grouped on the original order's booking date and the customer's registration acquisition channel. Refunds are applied back to the original order's booking date; no refund cash-flow date is asserted. If the company wants daily refund cash flow, model separate financial events.

Useful dashboard measures include order conversion ratio (`converted_orders / orders`), cohort registration-to-conversion ratio (`converted_customers / registered_customers`), and average net booking per converting order (`net_revenue_cents / converted_orders`). Ratios should be recomputed from additive numerators and denominators at the reporting grain; never average precomputed ratios across disparate cohorts.

A future metrics/semantic layer should register these definitions with owners and versions, and expose only governed aggregates to BI or AI interfaces.
