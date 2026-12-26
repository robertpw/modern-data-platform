select
    customer_id,
    cast(registered_at as date) as registered_date,
    acquisition_channel
from {{ source('raw', 'customers') }}
