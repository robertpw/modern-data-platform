select order_date, acquisition_channel
from {{ ref('mart_daily_channel') }}
group by order_date, acquisition_channel
having count(*) > 1
