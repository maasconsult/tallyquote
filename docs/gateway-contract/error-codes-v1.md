# Error Codes V1

Server-defined codes:

| Code | Meaning | Retry |
|---|---|---|
| `AUTHENTICATION_REQUIRED` | No authenticated Frappe user | No |
| `USER_DISABLED` | Integration user is disabled | No |
| `GATEWAY_ROLE_REQUIRED` | User lacks `Tally Gateway` | No |
| `GATEWAY_NOT_ASSIGNED` | User is not bound to the requested gateway | No |
| `GATEWAY_DISABLED` | Gateway record is disabled | No |
| `GATEWAY_MODE_DISABLED` | Global Gateway Mode is disabled | Later, after configuration |
| `GATEWAY_COMPANY_CONFIGURATION_MISMATCH` | Stored settings and gateway scopes disagree | No |
| `COMPANY_SCOPE_MISMATCH` | Requested/source company is outside scope | No |
| `UNSUPPORTED_CONTRACT_VERSION` | Contract version is not configured | No |
| `UNSUPPORTED_DIRECTION` | Direction is outside the V1/configured scope | No |
| `UNSUPPORTED_TRANSACTION_TYPE` | Transaction type is outside scope | No |
| `METHOD_NOT_ALLOWED` | HTTP method is not POST | No |
| `UNSUPPORTED_CONTENT_TYPE` | Body is not JSON | No |
| `REQUEST_TOO_LARGE` | Body exceeds 128 KiB | No |
| `INVALID_REQUEST` / `INVALID_RESULT` / `INVALID_FAILURE` | Shape or type validation failed | No |
| `INVALID_BATCH_SIZE` | Batch is outside 1..configured maximum | No |
| `JOB_NOT_FOUND` | Job does not exist in company scope | No |
| `JOB_OWNERSHIP_MISMATCH` | Another gateway owns the job | No |
| `LEASE_NOT_ACTIVE` | Job is not in a lease state | Reconcile first |
| `INVALID_LEASE_TOKEN` | Token does not match its digest | No |
| `LEASE_EXPIRED` | Lease expired | Claim again after recovery |
| `INVALID_JOB_TRANSITION` | Requested state change is illegal | No |
| `SOURCE_DOCUMENT_MISSING` | Quotation was deleted | Manual review |
| `MAXIMUM_ATTEMPTS_EXCEEDED` | Retry budget exhausted | Manual correction/retry |
| `INTERNAL_ERROR` | Sanitized unexpected server failure | Yes, normally after 30 seconds |

Connector-originated machine codes such as `TALLY_CONNECTION_TIMEOUT`, `TALLY_HTTP_UNAVAILABLE`, `CUSTOMER_LEDGER_NOT_FOUND`, or `STOCK_ITEM_NOT_FOUND` are stored verbatim only after length validation. Messages are redacted and truncated. Never include credentials or full raw diagnostic dumps.
