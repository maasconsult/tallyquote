# ERPNext–Tally Gateway Contract V1

This directory is the authoritative public contract implemented by `erpnext_tally_integration` contract version `1.0`. It supports a Windows gateway that authenticates to Managed Frappe Cloud over HTTPS, leases approved Sales Quotation jobs, converts the allowlisted payload to native Tally XML locally, and reports the result.

V1 supports only `ERPNext to Tally` / `Sales Order`. It has no Tally-to-ERPNext accounting workflow, ODBC dependency, or custom TDL dependency.

Contract files:

- `gateway-api-v1.md`: endpoints and wire behavior
- `authentication-v1.md`: standard Frappe token authentication and scope
- `job-lifecycle-v1.md`: states, leases, retries, and idempotency
- `job-payload-v1.schema.json`: claimed Sales Order payload
- `result-payload-v1.schema.json`: success and failure reports
- `heartbeat-v1.schema.json`: heartbeat request
- `error-codes-v1.md`: stable server error codes
- `tally-sales-order-mapping-v1.md`: implemented ERPNext-to-Tally mapping contract
- `master-mismatch-v1.md`: exact-name mismatch reporting
- `compatibility-v1.md`: version, direct-mode, and limitation policy
- `examples/`: synthetic, non-production canonical examples

All examples are synthetic and contain no credentials. The canonical examples are validated by `erpnext_tally_integration.tests.test_contract_examples`.
