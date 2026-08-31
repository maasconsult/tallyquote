# ERPNext–Tally Integration Project Instructions

## Repository safety

- This is an existing Frappe application with intentional modified and untracked work.
- Preserve the current implementation. Do not reset, clean, re-scaffold, revert, or discard user work.
- Do not commit, push, publish, deploy, or modify production data unless explicitly requested.
- Never include credentials, tokens, API secrets, private keys, environment files, site configuration, backups, or production data in source, logs, documentation, examples, or exports.

## Ownership boundary

- This repository owns the Frappe application, gateway-facing APIs, authorization, gateway configuration, synchronization queue and leases, integration exceptions, payload generation, reconciliation, tests, API contract, and connector handoff files.
- Do not add the Windows Service, MSI/WiX projects, Windows configuration UI, DPAPI storage, or other Windows-specific connector code here.

## Product and compatibility

- Target ERPNext 16, Managed Frappe Cloud, and TallyPrime 7.1.
- The V1 gateway polls Frappe Cloud over outbound HTTPS and later communicates with Tally locally over its native XML HTTP interface.
- V1 must not depend on ODBC or custom TDL.
- Preserve direct-connect functionality where practical. Gateway and direct-connect modes must never process the same business operation concurrently.
- The primary V1 transaction is an eligible submitted and approved ERPNext Sales Quotation to a Tally Sales Order.
- Do not invent unspecified Tally-to-ERPNext accounting workflows.

## Accounting and synchronization safety

- Centralize and test quotation eligibility. Draft, cancelled, rejected, lost, unapproved, or otherwise ineligible quotations must not be exported.
- Make job creation and completion idempotent and enforce deterministic business-operation keys.
- Preserve master names exactly. Never silently normalize, fuzzy-match, rename, merge, or delete masters.
- Master and validation mismatches must create Integration Exceptions with sanitized evidence and explicit manual correction guidance.
- Temporary failures may retry within configured limits. Permanent validation/master failures must not retry indefinitely.
- Never automatically delete ERPNext or Tally business records.
- Keep queue payloads and public API responses free of credentials and internal stack traces.
- Serialize money, rates, quantities, dates, and UTC timestamps deterministically.

## Gateway API security

- Prefer standard Frappe token authentication for a dedicated enabled integration user.
- Every gateway API must reject Guest, require the gateway role, bind the user to an enabled gateway, enforce configured company/contract/direction/transaction scope, validate request size and types, and return sanitized errors.
- Lease tokens are opaque capabilities. Store only a one-way digest and enforce gateway ownership, expiry, and valid state transitions.
- Treat documented V1 endpoints and schemas as a public compatibility contract.

## Validation and handoff

- Add focused tests for authorization, eligibility, idempotency, leases, retries, failures, serialization, redaction, mode separation, and canonical schemas.
- Document only implemented behavior. Clearly distinguish checks requiring real Frappe Cloud or TallyPrime 7.1.
- Keep the canonical contract under `docs/gateway-contract/` and sanitized connector handoff files under `docs/`.
- The final copied Windows handoff must contain only the approved contract package, a manifest, and verified SHA-256 hashes.
