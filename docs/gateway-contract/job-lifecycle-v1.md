# Job Lifecycle V1

The implemented queue states are:

- `Pending`: eligible and ready to claim.
- `Leased`: claimed by one gateway with a digest-only opaque lease token and expiry.
- `Processing`: reserved for explicit server-side processing compatibility.
- `Retry Pending`: a temporary failure or expired lease is waiting for `next_retry_at`.
- `Completed`: final success; never re-enters the pending queue.
- `Exception`: permanent validation/master failure or exhausted attempts; requires correction and manual retry.
- `Cancelled`: the source operation became ineligible or was explicitly cancelled.

Older direct-connect rows may retain `In Progress` or `Retry`; the direct worker understands those compatibility states. New gateway jobs use the states above.

Claim uses a database transaction and `SELECT … FOR UPDATE SKIP LOCKED` where supported, with a safe blocking `FOR UPDATE` fallback. Claim increments `attempts`, assigns the authenticated gateway/user, and returns a random opaque lease token. Only its SHA-256 digest is stored.

Renewal and result reports require the exact gateway, user, token digest, active state, and unexpired lease. An expired lease can become `Retry Pending`; a late response cannot overwrite a new lease. The scheduler releases expired leases every minute and escalates exhausted attempts to an Integration Exception.

Retry delay is `base_delay × backoff_multiplier^(attempt-1)`, bounded to 86,400 seconds when supplied through the API. Permanent validation/master failures never auto-retry. Resolving a linked Integration Exception is the explicit manual path back to retry.

The deterministic idempotency key hashes site, ERPNext company, transaction operation, direction, source DocType/name, business event, and contract version. The database unique index prevents duplicate jobs. Upgrade compatibility also searches the legacy V1 key. A completed job is reused and forced enqueue does not reset it. Duplicate completion with the same gateway and lease token returns the stored result with `duplicate: true`.
