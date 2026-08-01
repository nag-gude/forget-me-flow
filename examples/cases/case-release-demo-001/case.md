# Deletion case `case-release-demo-001`

- Subject (redacted): `CUST••42`
- Request: `delete`
- Anchor: `urn:li:dataset:(urn:li:dataPlatform:duckdb,fiction.customer,PROD)`
- Graph snapshot: `gms-c3f2ccd74258b188`

## Impact nodes

- **urn:li:dataset:(urn:li:dataPlatform:duckdb,fiction.customer,PROD)** — `delete_row` (owner=platform-data, confidence=1.0, blockers=[])
- **urn:li:dataset:(urn:li:dataPlatform:duckdb,fiction.orders,PROD)** — `delete_row` (owner=commerce-eng, confidence=1.0, blockers=[])
- **urn:li:dataset:(urn:li:dataPlatform:duckdb,fiction.ml_customer_features,PROD)** — `delete_row` (owner=ml-platform, confidence=1.0, blockers=[])
- **urn:li:dataset:(urn:li:dataPlatform:duckdb,fiction.customer_order_stats,PROD)** — `regenerate_derivative` (owner=analytics, confidence=1.0, blockers=[])
- **urn:li:dashboard:(looker,customer_ltv_overview)** — `invalidate_extract` (owner=bi-team, confidence=1.0, blockers=[])

## Notes

SQL uses DuckDB `$subject_id` parameters. Raw subject IDs are never committed.
