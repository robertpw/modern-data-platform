"""BigQuery loader for the same contracts. Requires ADC and explicit project.

The staging tables are per-run, auto-expiring, and deleted on completion.
Run one loader at a time per raw dataset; BigQuery does not enforce uniqueness.
"""
from __future__ import annotations

import argparse
import logging
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

from src.contracts import CUSTOMER_COLUMNS, EVENT_COLUMNS, read_records, deduplicate

LOG = logging.getLogger(__name__)


def validate_identifiers(project: str, dataset: str) -> None:
    if not re.fullmatch(r"[a-z][a-z0-9-]{4,61}[a-z0-9]", project):
        raise ValueError("invalid GCP project ID")
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,1023}", dataset):
        raise ValueError("invalid BigQuery dataset ID")


def render_merge(project: str, dataset: str, name: str, stage: str, columns: dict, key: str) -> str:
    target = f"`{project}.{dataset}.{name}`"
    incoming = f"`{project}.{dataset}.{stage}`"
    changed = " OR ".join(f"t.{c} IS DISTINCT FROM s.{c}" for c in columns if c != "ingest_batch")
    names = ", ".join(columns)
    values = ", ".join(f"s.{c}" for c in columns)
    return f"""
    ASSERT NOT EXISTS (
        SELECT 1 FROM {incoming} s JOIN {target} t USING ({key}) WHERE {changed}
    ) AS 'Conflicting immutable {key}';
    MERGE {target} t USING {incoming} s ON t.{key}=s.{key}
    WHEN NOT MATCHED THEN INSERT ({names}) VALUES ({values});
    """


def load(project: str, dataset: str, location: str, source: Path, batch: int) -> None:
    from google.cloud import bigquery

    validate_identifiers(project, dataset)
    customer_rows = deduplicate(read_records(source / "customers.jsonl", CUSTOMER_COLUMNS),
                                CUSTOMER_COLUMNS, "customer_id")
    event_rows = deduplicate(read_records(source / f"orders_{batch:03d}.jsonl", EVENT_COLUMNS),
                             EVENT_COLUMNS, "event_id")
    if any(row["ingest_batch"] != batch for row in event_rows):
        raise ValueError("file batch and row ingest_batch must match")
    client = bigquery.Client(project=project, location=location)
    dest = bigquery.Dataset(f"{project}.{dataset}")
    dest.location = location
    client.create_dataset(dest, exists_ok=True)
    tables = [
        ("customers", CUSTOMER_COLUMNS, "customer_id", customer_rows),
        ("order_events", EVENT_COLUMNS, "event_id", event_rows),
    ]
    suffix = uuid4().hex
    staging = []
    statements = []
    try:
        for name, columns, key, rows in tables:
            types = {"VARCHAR": "STRING", "TIMESTAMP": "TIMESTAMP", "BIGINT": "INT64"}
            schema = [bigquery.SchemaField(c, types[t], mode="REQUIRED") for c, t in columns.items()]
            target = bigquery.Table(f"{project}.{dataset}.{name}", schema=schema)
            if name == "order_events":
                target.time_partitioning = bigquery.TimePartitioning(field="ordered_at")
                target.clustering_fields = ["order_id", "event_id"]
            else:
                target.clustering_fields = ["customer_id"]
            client.create_table(target, exists_ok=True)
            stage = f"_incoming_{name}_{suffix}"
            staged_table = bigquery.Table(f"{project}.{dataset}.{stage}", schema=schema)
            staged_table.expires = datetime.now(timezone.utc) + timedelta(hours=24)
            client.create_table(staged_table)
            staging.append(staged_table.table_id)
            if rows:
                config = bigquery.LoadJobConfig(schema=schema,
                                                 write_disposition=bigquery.WriteDisposition.WRITE_EMPTY)
                client.load_table_from_json(rows, staged_table, job_config=config).result()
            statements.append(render_merge(project, dataset, name, stage, columns, key))
        orphan_check = f"""
          ASSERT NOT EXISTS (
            SELECT 1 FROM `{project}.{dataset}.order_events` e
            LEFT JOIN `{project}.{dataset}.customers` c USING (customer_id)
            WHERE c.customer_id IS NULL
          ) AS 'Order event references unknown customer';
        """
        script = "BEGIN TRANSACTION;\n" + "\n".join(statements) + orphan_check + "\nCOMMIT TRANSACTION;"
        client.query(script, location=location).result()
        LOG.info("batch %s committed to %s.%s", batch, project, dataset)
    finally:
        for table in staging:
            try:
                client.delete_table(f"{project}.{dataset}.{table}", not_found_ok=True)
            except Exception:
                LOG.exception("stage cleanup failed; auto-expiration remains active: %s", table)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--project", required=True)
    p.add_argument("--dataset", default="raw")
    p.add_argument("--location", default="US")
    p.add_argument("--data", type=Path, default=Path("data"))
    p.add_argument("--batch", type=int, required=True)
    args = p.parse_args()
    logging.basicConfig(level=logging.INFO)
    load(args.project, args.dataset, args.location, args.data, args.batch)
