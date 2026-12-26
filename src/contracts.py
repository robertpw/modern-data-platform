"""Source contracts shared by both loaders. Monetary values are integer cents."""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

CUSTOMER_COLUMNS = {
    "customer_id": "VARCHAR", "registered_at": "TIMESTAMP",
    "acquisition_channel": "VARCHAR",
}
EVENT_COLUMNS = {
    "event_id": "VARCHAR", "order_id": "VARCHAR", "customer_id": "VARCHAR",
    "ordered_at": "TIMESTAMP", "effective_at": "TIMESTAMP",
    "status": "VARCHAR", "gross_cents": "BIGINT", "refund_cents": "BIGINT",
    "ingest_batch": "BIGINT",
}
CHANNELS = {"organic", "paid_search", "email", "affiliate", "direct"}
STATUSES = {"pending", "paid", "cancelled", "refunded"}


def read_records(path: Path, columns: dict[str, str]) -> list[dict]:
    records = []
    with path.open(encoding="utf-8") as stream:
        for number, line in enumerate(stream, 1):
            try:
                row = json.loads(line)
                if not isinstance(row, dict) or set(row) != set(columns):
                    raise ValueError("record does not match source columns")
                for key, kind in columns.items():
                    value = row[key]
                    if kind == "VARCHAR" and (not isinstance(value, str) or not value):
                        raise ValueError(f"{key} must be non-empty text")
                    if kind == "BIGINT" and (type(value) is not int or value < 0):
                        raise ValueError(f"{key} must be a non-negative integer")
                    if kind == "TIMESTAMP":
                        # Normalize all timestamps to UTC before storage.
                        stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
                        if stamp.tzinfo is None or stamp.utcoffset().total_seconds() != 0:
                            raise ValueError(f"{key} must use UTC")
                        row[key] = stamp.isoformat().replace("+00:00", "Z")
                if "status" in row:
                    if row["status"] not in STATUSES:
                        raise ValueError("invalid order status")
                    if row["refund_cents"] > row["gross_cents"]:
                        raise ValueError("refund exceeds order gross")
                    if row["status"] in {"pending", "cancelled", "paid"} and row["refund_cents"]:
                        raise ValueError("only refunded snapshots may include refunds")
                    if row["status"] == "refunded" and row["refund_cents"] == 0:
                        raise ValueError("refunded snapshot requires positive refund")
                    if datetime.fromisoformat(row["effective_at"]) < datetime.fromisoformat(row["ordered_at"]):
                        raise ValueError("order snapshot predates its order")
                elif row["acquisition_channel"] not in CHANNELS:
                    raise ValueError("invalid acquisition channel")
                records.append(row)
            except (ValueError, TypeError, AttributeError) as exc:
                raise ValueError(f"{path}:{number}: {exc}") from exc
    return records


def row_values(row: dict, columns: dict[str, str]) -> tuple:
    return tuple(
        datetime.fromisoformat(row[key].replace("Z", "+00:00")).replace(tzinfo=None)
        if kind == "TIMESTAMP" else row[key]
        for key, kind in columns.items()
    )


def deduplicate(records: list[dict], columns: dict[str, str], key: str) -> list[dict]:
    """Exact retries are safe; conflicting business payloads fail before a write."""
    seen = {}
    semantic = [c for c in columns if c != "ingest_batch"]
    for row in records:
        prior = seen.get(row[key])
        if prior and any(prior[c] != row[c] for c in semantic):
            raise ValueError(f"conflicting payload for {key}={row[key]}")
        if prior is None or row.get("ingest_batch", 0) < prior.get("ingest_batch", 0):
            seen[row[key]] = row
    return list(seen.values())
