# Modern Data Platform

A runnable reference implementation of a cloud warehouse for a consumer commerce business. It demonstrates ingestion, dimensional modeling, incremental transformations, data quality, and operational design using Python, dbt, SQL, DuckDB and a BigQuery deployment target.

The interesting part is not loading a happy-path CSV. It is making the same order metrics correct after a retry, a late-arriving order event, or a refund recorded weeks after the sale.

All records are deterministic, synthetic fixtures. There is no client data, client code, or external service dependency in the local demo.

## Architecture

```mermaid
flowchart LR
    E["Synthetic commerce events<br/>customers · order snapshots"] --> I["Python ingest<br/>schema validation · deduplication"]
    I --> R[("Raw warehouse<br/>immutable events")]
    R --> S["dbt staging<br/>typed source views"]
    S --> W["Changed-order detection<br/>arrival watermark + event count"]
    W --> F["Incremental order fact<br/>latest effective snapshot"]
    S --> D["Customer dimension"]
    F --> D
    F --> M["Daily channel mart"]
    D --> M
    D --> C["Registration cohort mart"]
    M --> B["Analytics / BI"]
    C --> B
    Q["Data contracts + reconciliation tests"] -.-> R
    Q -.-> F
    Q -.-> M
```

| Layer | Local demo | Cloud deployment |
|---|---|---|
| Ingestion | Python + JSONL | Python + BigQuery load jobs and transactional MERGE |
| Warehouse | DuckDB | BigQuery |
| Transformations | dbt Core SQL models | Same models, BigQuery adapter, partitioned order fact |
| Orchestration | Serial Python runner / Make | External scheduler (not provisioned) |
| Integrity | Python validation, atomic ingest, dbt tests | Same contracts and reconciliation; sole-writer assumption |

## Run it locally

Requires Python 3.12. No cloud account or credentials needed.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt

python -m src.generate
python -m src.run_pipeline --batch 1
python -m src.run_pipeline --batch 2

python -m pytest -q tests/python
```

On Windows use `.venv\Scripts\activate` instead. Commands assume the repository root as the working directory.

The generated data and local database live in ignored folders (`data/` and `warehouse/`). Re-running either batch does not duplicate already accepted events. A conflicting payload for an existing event ID fails the batch instead of silently overwriting history.

### Inspect the result

```bash
python - <<'PY'
import duckdb
con = duckdb.connect("warehouse/commerce.duckdb", read_only=True)
print(con.sql("""
    select acquisition_channel,
           sum(converted_orders) as conversions,
           round(sum(net_revenue_cents) / 100.0, 2) as net_revenue_usd
    from analytics.mart_daily_channel
    group by 1
    order by 3 desc
"""))
PY
```

With the default seed, the completed pipeline contains **315 unique order events, 151 orders and 40 customers**, including 139 converted orders. Total net booked revenue is **$20,516.20**. These are synthetic expected outputs, not actual business results.

Three explicit scenarios show the distinction between event time and ingestion time:

| Order | Batch 1 state | Batch 2 state | Expected net revenue |
|---|---|---|---:|
| O0001 | Paid | An older pending snapshot arrives late | $100.00 |
| O0002 | Paid | Partial refund arrives late | $55.00 |
| O0151 | Absent | New paid order | $123.45 |

The integration test compares all four analytical tables after incremental processing, a retry, and a full rebuild.

## Data model

| Model | Grain | Purpose |
|---|---|---|
| `stg_customers` | Customer registration | Standardize registration date and acquisition channel |
| `stg_order_events` | Immutable event ID | Typed order-state snapshots |
| `int_order_event_bounds` | Order ID | Detect changed source orders without relying on business event time |
| `fct_orders` | Order ID | Latest order state, booked revenue, refunds, net bookings |
| `dim_customers` | Customer ID | First converted order date and cumulative order metrics |
| `mart_daily_channel` | Order date × acquisition channel | Conversion volume and booked revenue by historical booking date |
| `mart_customer_cohorts` | Registration month × acquisition channel | Customer conversion and cumulative net bookings |

See [metric definitions](docs/metrics.md) and [design decisions](docs/architecture.md) for semantic rules, failure handling, and production trade-offs.

## BigQuery deployment

The cloud path is provided as a separate target; it requires a GCP project and Application Default Credentials. See [the BigQuery runbook](docs/bigquery.md) for exact commands, IAM considerations and caveats. Local DuckDB execution and incremental equivalence are tested; the BigQuery target is not claimed to have been deployed or exercised against a real GCP project.

## What the tests cover

- Schema validation, valid statuses, monetary bounds and missing customer references.
- Idempotent duplicate handling; immutable event ID conflicts roll back a batch.
- Late older snapshots do not regress order state.
- A late refund changes the correct historical order.
- Incremental processing produces the same rows as a full refresh across the fact, dimension and marts.
- dbt tests enforce primary grains, referential integrity, accepted values and monetary reconciliation.

Continuous integration executes the local integration suite on pushes and pull requests. Generate dbt documentation and lineage locally using `make docs` after the demo.

## Repository layout

```text
src/                  Synthetic event generator, contracts, loaders, runner
models/staging/       Source declarations and normalized views
models/intermediate/  Changed-order detection
models/marts/         Incremental fact, customer dimension and reporting marts
tests/python/         Unit and end-to-end warehouse tests
tests/quality/        dbt business-rule and reconciliation tests
docs/                 Architecture, metric semantics and cloud runbook
.github/workflows/    CI
```

This is a deliberately small reference platform, not a production system or a recreation of any employer's infrastructure. Its goal is to make ownership of data correctness, modeling decisions and operational trade-offs concrete and reviewable.
