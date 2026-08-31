# Connector Handoff

The Frappe-side gateway contract `1.0` is implemented. The future Windows project owns the outbound HTTPS polling service, machine-side secret storage, local TallyPrime XML HTTP client, Windows configuration/installer/service recovery, and local diagnostics. None of that Windows-specific code belongs in this repository.

Start with `CONNECTOR_CONTEXT.md`, then `gateway-contract/gateway-api-v1.md`, schemas, lifecycle, mapping, errors, and canonical examples. Generate client models from the schemas but preserve unknown response envelope fields for forward-compatible diagnostics; never send undocumented request fields because V1 validates the public shape at the endpoint layer.

Implementation sequence:

1. Securely load site URL, API credentials, gateway/company/contract, and local Tally URL.
2. Validate gateway and bootstrap guidance.
3. Send heartbeat on the configured interval independently from polling.
4. Poll claim with bounded batch size; persist no usable lease token beyond its active job lifetime.
5. Validate source/payload versions and exact masters, create deterministic Tally XML, and post locally.
6. Renew before lease expiry for long work.
7. Route local timeouts/availability to retryable failure; route validation/master issues to permanent failure with complete mismatch evidence.
8. Report success with Tally voucher identifiers/counts, tolerate duplicate-completion acknowledgement, and reconcile uncertain outcomes before retrying.

Never retry an uncertain Tally import blindly: first query/check the deterministic reference, voucher number, and remote identity locally. Never include credentials, lease tokens, or raw unrestricted XML in Frappe evidence or Windows logs.
