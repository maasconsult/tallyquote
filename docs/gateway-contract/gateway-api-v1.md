# Gateway API V1

Base site: `https://<frappe-site>`. All endpoints use `POST`, `Content-Type: application/json`, standard Frappe token authentication, and a maximum request body of 128 KiB. Endpoint results use Frappe’s standard RPC wrapper:

```json
{
  "message": {
    "contract_version": "1.0",
    "success": true,
    "server_time_utc": "2026-08-29T10:00:00Z",
    "data": {},
    "error_code": null,
    "message": "Request completed.",
    "retryable": false,
    "retry_after_seconds": null
  }
}
```

The inner V1 envelope always has those eight fields. Errors contain no stack trace. Invalid token authentication may be rejected by Frappe before the method runs, as described in `authentication-v1.md`.

## Endpoints

### Validate configured gateway

`/api/method/erpnext_tally_integration.gateway_api.v1.validate_gateway`

Request: `contract_version`, `gateway_id`, `company`. This validates a pre-provisioned assignment; it does not auto-register users or issue credentials. Data returns gateway ID/display name, company, status, directions, and transaction types.

### Heartbeat

`/api/method/erpnext_tally_integration.gateway_api.v1.heartbeat`

Request follows `heartbeat-v1.schema.json`. It records connector version, exact supported contract, Tally reachability/version/company, last successful poll, a bounded health summary, and a validated client IP when Frappe supplies one. Data returns match state and configured heartbeat/poll guidance.

### Claim jobs

`/api/method/erpnext_tally_integration.gateway_api.v1.claim`

Request properties: `contract_version`, `gateway_id`, `company`, optional `batch_size` (default 1), optional `direction` (only `ERPNext to Tally`), optional `transaction_type` (only `Sales Order`). Batch size cannot exceed the configured maximum.

Data contains `jobs`, `count`, and `poll_after_seconds`. Each job has `job_id`, one-time `lease_token`, `lease_expires_at_utc`, `attempt`, `maximum_attempts`, and `payload` conforming to `job-payload-v1.schema.json`. An empty queue is a successful response with `jobs: []`.

### Renew lease

`/api/method/erpnext_tally_integration.gateway_api.v1.renew_lease`

Request: `contract_version`, `gateway_id`, `company`, `job_id`, `lease_token`. Data returns job status and new lease expiry. Renewal is rejected after expiry or for another gateway/token.

### Complete successfully

`/api/method/erpnext_tally_integration.gateway_api.v1.complete`

Request: `contract_version`, `gateway_id`, `company`, `job_id`, `lease_token`, and `result`. `result` must contain `tally_voucher_id` or `tally_voucher_number`; supported optional evidence is shown in `examples/success-result.json`. The server stores only a sanitized bounded result, creates a success Sync Log, updates the Quotation, and marks reconciliation `Matched`. Repeating the same completion safely returns the stored result with `duplicate: true`.

### Report retryable failure

`/api/method/erpnext_tally_integration.gateway_api.v1.retryable_failure`

Request: `contract_version`, `gateway_id`, `company`, `job_id`, `lease_token`, `error_code`, `message`, optional `retry_after_seconds`. The server schedules `Retry Pending` with configured exponential backoff unless attempts are exhausted, in which case it creates an Integration Exception.

### Report permanent failure/master mismatch

`/api/method/erpnext_tally_integration.gateway_api.v1.permanent_failure`

Request: `contract_version`, `gateway_id`, `company`, `job_id`, `lease_token`, `error_category` (`Validation` or `Master Data`), `error_code`, `message`, and optional `master_mismatch`. A supplied mismatch must include the properties in `master-mismatch-v1.md`. The job becomes `Exception` and never auto-retries.

### Job status

`/api/method/erpnext_tally_integration.gateway_api.v1.job_status`

Request: `contract_version`, `gateway_id`, `company`, `job_id`. Data returns status, attempts, next retry/lease expiry, sanitized error code/message, Tally voucher ID, completion time, and reconciliation state. Payloads and lease digests are not returned.

### Reconciliation status

`/api/method/erpnext_tally_integration.gateway_api.v1.reconciliation_status`

Request: `contract_version`, `gateway_id`, `company`, optional `job_ids` array (maximum 100). With an empty array the latest 100 in-scope jobs are returned. Rows owned by another gateway are excluded.

### Safe bootstrap configuration

`/api/method/erpnext_tally_integration.gateway_api.v1.bootstrap`

Request: `contract_version`, `gateway_id`, `company`. Data contains the target Tally company, allowed scope, heartbeat/offline/poll/lease/batch/retry guidance, naming behavior, voucher type, and server time. It never returns API credentials, lease tokens, site configuration, or the direct-connect network address.
