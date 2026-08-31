# Windows Connector Context

## Product and source

Build a Windows Service that takes an eligible submitted/approved ERPNext Sales Quotation from Managed Frappe Cloud and creates a TallyPrime 7.1 Sales Order. The Frappe app is `/home/mbase/frappe/frappe-bench/apps/erpnext_tally_integration`, app/Python namespace `erpnext_tally_integration`, version 0.1.0. This context was generated on 2026-08-29T09:12:36Z from `main`, commit `8d338c9420dd734eb1e309d79250e3a5818b56b4`; the working tree was dirty because the gateway and prior intentional app work were uncommitted.

Implemented/runtime versions: Frappe 16.31.0, ERPNext 16.32.3. Public contract version: `1.0`.

## Architecture and transport

The service polls Frappe Cloud using outbound HTTPS. It translates the claimed JSON job to Tally XML on the Windows machine, then calls Tally locally using HTTP, normally `http://127.0.0.1:9000`. The cloud connection must use HTTPS; Tally’s XML endpoint is local/private HTTP. ODBC and custom TDL are not V1 dependencies. No Tally-to-ERPNext accounting workflow is defined in V1.

## Authentication and scope

Use a dedicated enabled Frappe System User with standard token authentication and the `Tally Gateway` role:

```http
Authorization: token <api-key>:<api-secret>
Content-Type: application/json
Accept: application/json
```

The user must be assigned to one enabled `Tally Gateway` record. Every API call includes `contract_version`, `gateway_id`, and `company`, but request input is never authoritative: the server cross-checks the authenticated user, stored gateway, global settings, company, contract, direction, and transaction type. Test credentials are explicitly excluded from this package.

## Exact V1 endpoints

All use `POST https://<frappe-site>` plus the path below:

- `/api/method/erpnext_tally_integration.gateway_api.v1.validate_gateway`
- `/api/method/erpnext_tally_integration.gateway_api.v1.heartbeat`
- `/api/method/erpnext_tally_integration.gateway_api.v1.claim`
- `/api/method/erpnext_tally_integration.gateway_api.v1.renew_lease`
- `/api/method/erpnext_tally_integration.gateway_api.v1.complete`
- `/api/method/erpnext_tally_integration.gateway_api.v1.retryable_failure`
- `/api/method/erpnext_tally_integration.gateway_api.v1.permanent_failure`
- `/api/method/erpnext_tally_integration.gateway_api.v1.job_status`
- `/api/method/erpnext_tally_integration.gateway_api.v1.reconciliation_status`
- `/api/method/erpnext_tally_integration.gateway_api.v1.bootstrap`

Requests and responses are JSON and bodies are limited to 128 KiB. Frappe wraps the implemented eight-field V1 response envelope under `message`; see `gateway-contract/gateway-api-v1.md`. Canonical request/result examples and exact schemas are under `gateway-contract/`.

## Lifecycle, leases, retry, and idempotency

States: `Pending → Leased → Completed`, with `Retry Pending`, `Exception`, and `Cancelled` branches; `Processing` is reserved for compatible explicit processing. Claim is transactionally locked and increments attempts. It returns an opaque random lease token and expiry. Frappe stores only SHA-256(token). Renew/complete/fail require the same gateway, integration user, token digest, active state, and unexpired lease. Expired leases are released; late stale results are rejected.

Temporary availability/timeout failures use the retryable endpoint and configured exponential backoff. Exhausted retries create an Integration Exception. Validation and exact-name master failures become `Exception` immediately and do not retry automatically. Duplicate job creation is prevented by a database-unique deterministic business key. Duplicate success reporting with the same lease is safe and returns the stored result.

## Tally Sales Order summary

The job supplies transaction/effective dates, voucher type, optional preserved voucher number, ERPNext reference, deterministic remote ID, customer ledger/tax data, addresses/contact, currency/rates, ordered item names/descriptions/quantities/UOM/rates/net values/discounts, warehouse/godown, tax ledger allocations, payment terms, totals, terms, and exact required masters.

Map `transaction_date` to `DATE`; line delivery/validity to effective/order due dates; naming voucher type/number/reference/remote ID to `VOUCHERTYPENAME`, `VOUCHERNUMBER`, `REFERENCE`, and `REMOTEID`; customer ledger to party fields; item rows to inventory allocations; warehouse to `GODOWNNAME`; net rates/amounts to inventory/accounting allocations; taxes to ledger entries; and total to the signed party ledger entry. See `gateway-contract/tally-sales-order-mapping-v1.md` for the complete summary and conditional fields.

When preservation is enabled, the ERPNext Quotation name is required as the Tally voucher number/reference. When disabled, allow Tally voucher numbering but retain the ERPNext reference and remote/idempotency identity. Never create a second business operation for a retry.

## Exact-name master handling

Validate customer/ledger, stock item, unit, warehouse/godown, tax ledger, sales ledger, and currency names exactly. Do not fuzzy-match, case-normalize into another name, rename, merge, or delete. Report permanent mismatches with the complete `master_mismatch` object. The server creates a linked Integration Exception instructing the user to correct/create/delete manually as applicable. Automatic record deletion is prohibited.

## Required Windows configuration

- Frappe Cloud HTTPS base URL
- API key/secret stored using Windows machine-scoped secret protection, never plaintext config
- gateway identifier, ERPNext company, contract `1.0`
- local Tally URL (default `http://127.0.0.1:9000`) and timeouts
- service account, proxy, TLS certificate trust, polling/concurrency settings
- safe local log path/retention and Windows Service recovery settings

Use `bootstrap` for server guidance; it contains no credentials or direct-connect cloud host.

## Required diagnostics and security

Log connector version/startup, sanitized HTTP outcome, heartbeat/poll state, job ID/idempotency key, lease expiry (never token), local Tally reachability/version/company, sanitized Tally import counts/error code, retry decision, and timing. Never log authorization headers, API secret, lease token, site configuration, raw private settings, or unbounded Tally XML. Validate HTTPS certificates and reject downgrade. Bound local XML and diagnostic sizes. Treat customer/address/tax/order data as sensitive.

## Implementation map

- endpoints: `erpnext_tally_integration/gateway_api/v1.py`
- auth/envelopes/redaction: `erpnext_tally_integration/services/gateway/security.py`
- leases/transitions/results: `erpnext_tally_integration/services/gateway/lifecycle.py`
- allowlisted job payload: `erpnext_tally_integration/services/gateway/payload.py`
- deterministic serialization: `erpnext_tally_integration/services/gateway/serialization.py`
- scheduler/reconciliation/offline: `erpnext_tally_integration/services/gateway/maintenance.py`
- central quotation eligibility: `erpnext_tally_integration/services/eligibility.py`
- direct/gateway routing and idempotent queue: `erpnext_tally_integration/services/queue.py`
- gateway/config/queue models: `erpnext_tally_integration/tally_integration/doctype/`

## Validation against real systems

Frappe Cloud:

1. Deploy the app to a staging site, run `bench migrate` through the hosting process, and confirm Frappe/ERPNext v16 compatibility.
2. Configure Gateway Mode (Direct-connect must be off), company, contract, timing, retry, naming, and scope.
3. Create the dedicated user/role/token and matching enabled gateway; never copy credentials into this package.
4. Call validate, bootstrap, and heartbeat over HTTPS; verify wrong user/role/company/contract requests fail.
5. Submit and mark a staging Quotation Won; claim it from two concurrent clients and confirm only one lease.
6. Exercise renewal, wrong token, expiry/reclaim, success/duplicate success, retry exhaustion, permanent mismatch, status, and reconciliation.

TallyPrime 7.1:

1. Use a disposable/staging Tally company with HTTP/XML enabled and selected.
2. Validate exact required masters and company/currency before voucher import.
3. Generate native XML from the canonical Sales Order example, import it, and compare voucher number/reference/remote ID, party, items, UOM, godown, discounts, taxes, currency, dates, and totals.
4. Repeat the same idempotency operation and confirm no duplicate Sales Order.
5. Test unreachable/timeout responses, missing/mismatched masters, invalid totals, and Tally rejections.
6. Confirm no workflow deletes ERPNext or Tally records automatically.

## Tests, limitations, and open decisions

Migration passed on local `erpnext.localhost`. The Frappe app runner executed 60 tests successfully; five canonical examples validated against their schemas. No real Managed Frappe Cloud or TallyPrime 7.1 instance was available, so those acceptance tests remain required.

Known limitations: the Windows service/installer/configuration/DPAPI implementation is intentionally absent; advanced batch/serial/compound-UOM/voucher-class/cost-centre and company-specific mappings require target acceptance; V1 retention marks records but never deletes them; custom payload extensions are scalar allowlisted fields only.

Open decisions for the Windows project: Windows service framework/runtime, DPAPI secret ownership scope, local log sink/rotation, proxy policy, exact Tally XML renderer for conditionally supported fields, and production deployment/update mechanism. These decisions must not change the V1 Frappe API or accounting semantics without a new contract version.
