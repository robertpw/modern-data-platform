"""Atomic and idempotent batch ingestion into DuckDB."""
from __future__ import annotations

import argparse
import logging
from pathlib import Path

import duckdb

from src.contracts import CUSTOMER_COLUMNS, EVENT_COLUMNS, deduplicate, read_records, row_values

LOG = logging.getLogger(__name__)


def insert_records(conn, table: str, columns: dict, key: str, rows: list[dict]) -> int:
    rows = deduplicate(rows, columns, key)
    definitions = ", ".join(f"{name} {kind} NOT NULL" for name, kind in columns.items())
    conn.execute(f"CREATE TABLE IF NOT EXISTS raw.{table} ({definitions}, PRIMARY KEY ({key}))")
    conn.execute(f"CREATE TEMP TABLE incoming_{table} AS SELECT * FROM raw.{table} WHERE false")
    if rows:
        conn.executemany(
            f"INSERT INTO incoming_{table} VALUES ({','.join('?' for _ in columns)})",
            [row_values(row, columns) for row in rows],
        )
    mismatch = " OR ".join(f"t.{c} IS DISTINCT FROM s.{c}" for c in columns if c != "ingest_batch")
    conflicts = conn.execute(
        f"SELECT s.{key} FROM incoming_{table} s JOIN raw.{table} t USING ({key}) WHERE {mismatch}"
    ).fetchall()
    if conflicts:
        raise ValueError(f"immutable source keys have conflicting payloads: {conflicts[:5]}")
    inserted = conn.execute(
        f"SELECT count(*) FROM incoming_{table} s WHERE NOT EXISTS "
        f"(SELECT 1 FROM raw.{table} t WHERE t.{key}=s.{key})"
    ).fetchone()[0]
    conn.execute(
        f"INSERT INTO raw.{table} SELECT s.* FROM incoming_{table} s "
        f"WHERE NOT EXISTS (SELECT 1 FROM raw.{table} t WHERE t.{key}=s.{key})"
    )
    conn.execute(f"DROP TABLE incoming_{table}")
    return inserted


def load(database: Path, data: Path, batch: int) -> dict[str, int]:
    customers = read_records(data / "customers.jsonl", CUSTOMER_COLUMNS)
    events = read_records(data / f"orders_{batch:03d}.jsonl", EVENT_COLUMNS)
    if any(row["ingest_batch"] != batch for row in events):
        raise ValueError("file batch and row ingest_batch must match")
    database.parent.mkdir(parents=True, exist_ok=True)
    with duckdb.connect(str(database)) as conn:
        conn.execute("BEGIN")
        try:
            conn.execute("CREATE SCHEMA IF NOT EXISTS raw")
            customer_count = insert_records(conn, "customers", CUSTOMER_COLUMNS, "customer_id", customers)
            event_count = insert_records(conn, "order_events", EVENT_COLUMNS, "event_id", events)
            # Referential completeness is checked before committing either table.
            orphans = conn.execute(
                "SELECT count(*) FROM raw.order_events e LEFT JOIN raw.customers c USING (customer_id) "
                "WHERE c.customer_id IS NULL"
            ).fetchone()[0]
            if orphans:
                raise ValueError(f"{orphans} events reference nonexistent customers")
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
    result = {"customers_inserted": customer_count, "events_inserted": event_count}
    LOG.info("batch=%s %s", batch, result)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=Path("warehouse/commerce.duckdb"))
    parser.add_argument("--data", type=Path, default=Path("data"))
    parser.add_argument("--batch", type=int, required=True)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    load(args.database, args.data, args.batch)
