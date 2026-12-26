from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import duckdb
import pytest

from src.contracts import EVENT_COLUMNS, deduplicate, read_records
from src.generate import generate
from src.load import load
from src.load_bigquery import render_merge, validate_identifiers

ROOT = Path(__file__).resolve().parents[2]


def build(database: Path, *, full_refresh: bool = False) -> None:
    args = [str(Path(sys.executable).with_name("dbt")), "build", "--profiles-dir", str(ROOT),
            "--project-dir", str(ROOT), "--target", "local",
            "--target-path", str(database.parent / "target"),
            "--log-path", str(database.parent / "logs")]
    if full_refresh:
        args.append("--full-refresh")
    subprocess.run(args, cwd=ROOT, check=True, env={
        **os.environ, "WAREHOUSE_PATH": str(database), "RAW_SCHEMA": "raw",
        "DBT_SEND_ANONYMOUS_USAGE_STATS": "false",
    })


def fetch(db, query):
    with duckdb.connect(str(db), read_only=True) as conn:
        return conn.execute(query).fetchall()


@pytest.fixture
def project(tmp_path):
    data = tmp_path / "data"
    generate(data)
    return tmp_path / "warehouse.duckdb", data


def test_retry_and_conflicting_event_rollback(project):
    db, data = project
    first = load(db, data, 1)
    assert first["customers_inserted"] == 40
    assert first["events_inserted"] > 150
    assert load(db, data, 1) == {"customers_inserted": 0, "events_inserted": 0}
    prior = fetch(db, "select count(*) from raw.order_events")
    events = read_records(data / "orders_002.jsonl", EVENT_COLUMNS)
    duplicate = next(r for r in events if r["event_id"] == "E0001-03")
    duplicate["gross_cents"] += 100
    (data / "orders_002.jsonl").write_text("".join(json.dumps(r) + "\n" for r in events))
    with pytest.raises(ValueError, match="conflicting payloads"):
        load(db, data, 2)
    assert fetch(db, "select count(*) from raw.order_events") == prior


def test_invalid_contract_rejected_before_write(project):
    db, data = project
    records = read_records(data / "orders_001.jsonl", EVENT_COLUMNS)
    records[0]["refund_cents"] = records[0]["gross_cents"] + 1
    (data / "orders_001.jsonl").write_text("".join(json.dumps(r) + "\n" for r in records))
    with pytest.raises(ValueError, match="refund exceeds"):
        load(db, data, 1)
    assert not db.exists()


def test_orphan_rolls_back_both_tables(project):
    db, data = project
    rows = read_records(data / "orders_001.jsonl", EVENT_COLUMNS)
    rows[0]["customer_id"] = "MISSING"
    (data / "orders_001.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    with pytest.raises(ValueError, match="nonexistent customers"):
        load(db, data, 1)
    assert fetch(db, "select count(*) from information_schema.tables where table_schema = 'raw'") == [(0,)]


def test_incoming_duplicate_conflict(project):
    _, data = project
    row = read_records(data / "orders_001.jsonl", EVENT_COLUMNS)[0]
    assert len(deduplicate([row, {**row, "ingest_batch": 2}], EVENT_COLUMNS, "event_id")) == 1
    with pytest.raises(ValueError, match="conflicting payload"):
        deduplicate([row, {**row, "gross_cents": row["gross_cents"] + 1}], EVENT_COLUMNS, "event_id")


def test_bigquery_statement_shape():
    validate_identifiers("demo-project", "raw")
    with pytest.raises(ValueError):
        validate_identifiers("demo-project", "raw; DROP TABLE x")
    sql = render_merge("demo-project", "raw", "order_events", "_stage", EVENT_COLUMNS, "event_id")
    assert "ASSERT NOT EXISTS" in sql
    assert "MERGE `demo-project.raw.order_events`" in sql
    assert "WHEN NOT MATCHED THEN INSERT" in sql
    assert "t.ingest_batch IS DISTINCT" not in sql


def test_incremental_and_full_refresh_equivalence(project):
    db, data = project
    load(db, data, 1)
    build(db)
    query = "select order_id,status,net_revenue_cents,latest_event_id,source_event_count from analytics.fct_orders"
    assert fetch(db, query + " where order_id = 'O0002'") == [("O0002", "paid", 8000, "E0002-01", 1)]
    result = load(db, data, 2)
    assert result == {"customers_inserted": 0, "events_inserted": 3}
    build(db)
    assert fetch(db, query + " where order_id = 'O0001'") == [("O0001", "paid", 10000, "E0001-03", 3)]
    assert fetch(db, query + " where order_id = 'O0002'") == [("O0002", "refunded", 5500, "E0002-02", 2)]
    assert fetch(db, query + " where order_id = 'O0151'") == [("O0151", "paid", 12345, "E0151-01", 1)]
    assert fetch(db, "select count(*) from analytics.fct_orders") == [(151,)]
    tables = ["fct_orders", "dim_customers", "mart_daily_channel", "mart_customer_cohorts"]
    snapshot = {t: sorted(fetch(db, f"select * from analytics.{t}"), key=repr) for t in tables}
    assert load(db, data, 2)["events_inserted"] == 0
    build(db)
    assert snapshot == {t: sorted(fetch(db, f"select * from analytics.{t}"), key=repr) for t in tables}
    build(db, full_refresh=True)
    assert snapshot == {t: sorted(fetch(db, f"select * from analytics.{t}"), key=repr) for t in tables}
