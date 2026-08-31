# Connector Test Evidence

Generated 2026-08-29T09:12:36Z. No credentials or production payloads were used.

## Executed successfully

- `bench --site erpnext.localhost migrate` completed after DocType/configuration changes.
- Raw singleton verification confirmed `direct_connect_enabled=1`, `gateway_mode_enabled=0`, and contract `1.0`, preserving the existing direct connector after upgrade.
- `bench --site erpnext.localhost run-tests --app erpnext_tally_integration`: 60 tests, all passed in 0.099 seconds on the final run.
- Canonical JSON validation: five examples passed their corresponding V1 schemas.
- Python compilation and all DocType/contract JSON parsing completed successfully.
- Endpoint inventory verification confirmed all ten functions are Frappe-whitelisted, POST-only, and not guest methods.

Coverage includes authentication failure, missing role, disabled gateway, company/contract/direction/transaction scope, heartbeat, offline calculation, empty queue, locked claim, batch limit, lease digest/renewal/token/expiry/recovery, stale response rejection, success/duplicate success, temporary retry/backoff, exhausted retries, permanent mismatch exception, invalid transition/result/request/content type/size, secret redaction, deterministic idempotency, eligible/draft/unapproved/lost/cancelled quotations, name preservation, direct/gateway separation, payload allowlisting, decimal/quantity/currency/date/UTC serialization, existing XML generation/response parsing, and canonical schema examples.

## Not executable in this environment

- Managed Frappe Cloud deployment, TLS/proxy/rate-limit behavior, real API token lifecycle, and concurrent requests across multiple web workers.
- TallyPrime 7.1 reachability, exact XML import/export behavior, voucher idempotency lookup, master enumeration, foreign currency, tax configuration, advanced discount/UOM/batch/voucher-class behavior, and real reconciliation.
- Windows Service, DPAPI, installer, service recovery, local firewall/proxy, and Windows diagnostics tests; those artifacts are intentionally out of scope.

These must be completed against disposable staging systems before production use.
