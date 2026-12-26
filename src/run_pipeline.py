"""Generate, load, validate, and transform a single batch (local path).

Serial execution is deliberate. A production scheduler should enforce concurrency=1,
persist run metadata, alert on failures, and keep source batches immutable.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

from src.generate import generate
from src.load import load


def run(database: Path, data: Path, batch: int) -> None:
    if not (data / "customers.jsonl").exists():
        generate(data)
    load(database, data, batch)
    env = {**os.environ, "WAREHOUSE_PATH": str(database.resolve()), "RAW_SCHEMA": "raw",
           "DBT_SEND_ANONYMOUS_USAGE_STATS": "false"}
    dbt = Path(sys.executable).with_name("dbt")
    subprocess.run([str(dbt), "build", "--profiles-dir", ".", "--target", "local"], env=env, check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=Path("warehouse/commerce.duckdb"))
    parser.add_argument("--data", type=Path, default=Path("data"))
    parser.add_argument("--batch", type=int, required=True)
    args = parser.parse_args()
    run(args.database, args.data, args.batch)
