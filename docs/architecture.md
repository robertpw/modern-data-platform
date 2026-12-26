# Architecture and trade-offs

## TL;DR

The goal of this project is pretty simple: give a business numbers it can actually trust.

Imagine an online store sends the same order to the data warehouse twice, or a refund shows up weeks after the original purchase. The reporting shouldn't double-count the sale, lose the refund, or require rebuilding everything from scratch.

This platform handles those situations by keeping the original records, updating only the orders that have changed, and checking that the numbers agree across reports. It also makes it safe to retry a failed data load.

The local version runs without cloud credentials, using synthetic data. The same modeling approach is designed for BigQuery. I've kept the example small enough to understand and test, and the sections below explain what I'd change to run it at production scale.

## 1. Separate arrival order from business chronology

An API or webhook delivery is not a transaction ledger. Retries, network failures and delayed delivery cause events to arrive out of order. The immutable contract is an event ID plus a full snapshot of an order at its effective timestamp. The source does not supply an authoritative monotonically increasing version, so ordering uses effective time with event ID as a deterministic tie-breaker. A real source should provide a monotonic version for equal timestamps. Lexicographic event ID is a deterministic fallback, not proof of business precedence.

Ingestion validates every record before writing, refuses conflicting payloads for a previously accepted event ID, and retains the first observed ingest batch for duplicate deliveries. The raw source is append-only. The loader does not infer deletion from absent events; source deletions require a deliberate tombstone or rebuild policy.

## 2. Incremental facts without a fragile global watermark

A global high-water mark can skip events that arrive with older effective timestamps. Instead, `int_order_event_bounds` calculates the maximum ingestion batch and event count *per order*. On incremental runs, the fact rebuilds orders whose bounds differ from the persisted fact; it reads their complete history and deterministically selects the latest business snapshot.

An older event is still accounted for in the source event count even if it doesn't change the latest snapshot. A newly arrived event in an old or already processed ingestion batch is also detected via the count, assuming immutable append-only raw storage. Recovery is restartable: if dbt fails after ingestion, rerun the same batch; raw is preserved, and the model catches changes that have not been materialized. dbt builds are not a single cross-model atomic transaction, so consumers may see stale downstream marts if a later model fails; production release gates or versioned views would address this.

**Trade-off:** the example scans raw event bounds on every run. This is correctness-first, not the cheapest possible implementation. At large scale use an immutable arrival manifest or changed-order queue keyed by ingestion run, partition source data by arrival date, and checkpoint after all downstream models succeed. That permits processing affected orders without scanning the entire raw table. For late historical changes, avoid time-window predicates that silently exclude them. An incremental event state table or expiring partition index can bound the history lookup.

## 3. Dimensional model and semantic ownership

The fact's grain is one order, not an order line, event, session or payment. All metrics derive from that grain. The customer dimension retains non-buyers, enabling cohort conversion denominators. Acquisition attribution here is fixed to the registration channel, not multi-touch or last-click attribution. Currency amounts are integers until presentation, avoiding floating-point rounding in reconciliation.

Booked revenue is explicitly not GAAP revenue or cash settlement. Real finance reporting needs transaction-level captures, refunds, currency, disputes and reconciliation with payment processors and accounting. Subscriptions, tax, shipping, discounts and invoice timing are intentionally not modeled.

## 4. Cloud physical design

The BigQuery implementation uses staging tables with unique per-run names and short-lived expiration, then an explicit transaction comprising immutable-key checks, inserts and customer-reference validation. It assumes a single writer; BigQuery primary keys are not enforced. The loader deliberately does not create a public dataset, service account or key.

Raw events are partitioned by order timestamp and clustered by order/event IDs. The fact is partitioned by business order date and clustered by customer ID/status. That serves booking-date reports and order lookup; the changed-order scan still needs all partitions in this demo. A production workload should use actual query plans, data volume and slot/bytes metrics to decide on arrival-date partitioning, a changed-key manifest, and date-scoped refreshes. Historical refunds must trigger restatement of the original booking date.

## 5. Failure modes and production evolution

| Situation | Current behavior | Production evolution |
|---|---|---|
| Duplicate delivery | No additional event; no business state change | Track duplicate rate and alert on spikes |
| Same event ID / differing payload | Whole batch fails | Quarantine payload + source pager with incident link |
| Invalid JSON or monetary value | Rejected before either table is written | Dead-letter topic, replay workflow |
| Late older snapshot | Current order state stays intact | Track event-time latency by source |
| Late refund | Historical booking-date metric restates | Publish freshness and restatement SLAs |
| Ingest succeeds; dbt fails | Batch can be retried safely; models may be partially refreshed | Build isolated, validate, then publish serving views |
| Concurrent loaders | Local writer lock assumed; BQ single writer required | Scheduler mutex and durable batch manifest |
| Source deletion/mutation | Not modeled | Explicit versioned tombstone and consent-aware deletion workflow |
| Security and credentials | Local synthetic data; cloud ADC externally configured | Least privilege, separate service identities, audit logs, masked views |
| Cost control | Bounded synthetic fixtures; no real cloud jobs in CI | Partition review, bytes caps, reservations, budgets and alerts |

A production scheduler should record data arrival and validation counts, model runtime, failed assertion names, and the last successful published run. Recommend freshness and volume monitors, ownership tags for critical metrics, service-level objectives, and a documented backfill process. The orchestrator here is intentionally serial and transparent; no scheduler vendor is required to exercise the transformation logic.
