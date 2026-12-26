# BigQuery runbook

**Status:** BigQuery adapter and loader are implemented as a deployment path, not production-proven. The local integration suite exercises the same input contracts and model semantics using DuckDB. Cloud permissions, jobs, costs and end-to-end results are not verified against a real project.

## Setup

Use an isolated sandbox GCP project with BigQuery enabled, a billing/budget policy, and an explicitly authorized identity. The Google Cloud SDK must be installed separately. Do not put a service-account key or credential in this repository.

```bash
python -m pip install -r requirements-bigquery.txt
gcloud auth application-default login
export BQ_PROJECT=your-sandbox-project
export BQ_LOCATION=US
export BQ_DATASET=commerce_analytics
export RAW_SCHEMA=raw
```

The identity needs permission to create/query jobs and create/write the two intended datasets, not broad project administration. In production pre-provision datasets and use narrowly scoped service identities; raw and analytics access should be separate. The demo loader creates the named raw dataset if missing, and dbt creates its target dataset when authorized. Dataset locations must match.

## Run the demo

```bash
python -m src.generate
python -m src.load_bigquery --project "$BQ_PROJECT" --dataset "$RAW_SCHEMA" \
  --location "$BQ_LOCATION" --batch 1
dbt build --profiles-dir . --target bigquery

python -m src.load_bigquery --project "$BQ_PROJECT" --dataset "$RAW_SCHEMA" \
  --location "$BQ_LOCATION" --batch 2
dbt build --profiles-dir . --target bigquery
```

The loader uses an independent expiring staging table for each input, validates immutable-key consistency, then inserts both sources inside one transaction with a customer reference check. Invoke one loader at a time for a dataset. Do not run this alongside a different raw writer.

BigQuery queries and storage can incur charges. A production rollout should inspect dry-run estimates and partition scanning behavior, cap job bytes where appropriate and alert on costs and failed jobs. This repository does not deploy IAM, billing, Composer, Cloud Run, secrets or other infrastructure. Clean up only the dedicated demo datasets once the sandbox experiment is finished.
