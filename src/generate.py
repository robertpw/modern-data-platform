"""Deterministic, synthetic order lifecycle events. No external data or PII."""
from __future__ import annotations

import argparse
import json
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

BASE = datetime(2026, 1, 1, tzinfo=timezone.utc)


def stamp(day: int, hour: int = 0) -> str:
    return (BASE + timedelta(days=day, hours=hour)).isoformat().replace("+00:00", "Z")


def write(path: Path, records: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(row, sort_keys=True) + "\n" for row in records))


def generate(root: Path, seed: int = 42) -> None:
    rng = random.Random(seed)
    customers = [
        {"customer_id": f"C{i:03}", "registered_at": stamp(-rng.randrange(1, 60)),
         "acquisition_channel": rng.choice(["organic", "paid_search", "email", "affiliate", "direct"])}
        for i in range(1, 41)
    ]
    writes = []

    def event(i, version, customer, day, effective, status, gross, refund=0, batch=1):
        return {
            "event_id": f"E{i:04}-{version:02}", "order_id": f"O{i:04}",
            "customer_id": customer, "ordered_at": stamp(day),
            "effective_at": stamp(effective, version), "status": status,
            "gross_cents": gross, "refund_cents": refund, "ingest_batch": batch,
        }

    # Three controlled examples anchor the late-arrival and refund tests.
    writes += [
        event(1, 1, "C001", 0, 0, "pending", 10000),
        event(1, 3, "C001", 0, 1, "paid", 10000),
        event(2, 1, "C002", 1, 1, "paid", 8000),
        event(3, 1, "C003", 2, 2, "cancelled", 5000),
    ]
    for i in range(4, 151):
        customer = rng.choice(customers)["customer_id"]
        day = rng.randrange(0, 30)
        gross = rng.randrange(25, 300) * 100
        writes.append(event(i, 1, customer, day, day, "pending", gross))
        if rng.random() > .12:
            writes.append(event(i, 2, customer, day, day + 1, "paid", gross))
            if rng.random() < .10:
                writes.append(event(i, 3, customer, day, day + 3, "refunded", gross, gross // 4))
        else:
            writes.append(event(i, 2, customer, day, day + 1, "cancelled", gross))
    later = [
        # Old business state arrives after the paid snapshot: must not regress O0001.
        event(1, 2, "C001", 0, 0, "pending", 10000, batch=2),
        # Later partial refund changes O0002's net booked revenue.
        event(2, 2, "C002", 1, 35, "refunded", 8000, 2500, batch=2),
        # New order; same batch also contains an exact retry of an earlier event.
        event(151, 1, "C001", 36, 36, "paid", 12345, batch=2),
        {**writes[1], "ingest_batch": 2},
    ]
    rng.shuffle(writes)
    rng.shuffle(later)
    write(root / "customers.jsonl", customers)
    write(root / "orders_001.jsonl", writes)
    write(root / "orders_002.jsonl", later)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("data"))
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    generate(args.output, args.seed)
