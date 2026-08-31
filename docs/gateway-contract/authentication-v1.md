# Authentication V1

Use standard Frappe token authentication over HTTPS with a dedicated enabled System User. Do not implement a password exchange and do not store the API secret in this Frappe app, queue payload, Windows logs, or exported handoff.

Required headers:

```http
Authorization: token <api-key>:<api-secret>
Content-Type: application/json
Accept: application/json
```

Provisioning is administrative and intentionally not self-service:

1. Create a dedicated enabled Frappe System User.
2. Assign only the `Tally Gateway` role needed by this connector (plus any site-mandated baseline role).
3. Generate the user’s API key/secret using normal Frappe facilities and transfer the secret directly to the connector machine.
4. Create one enabled `Tally Gateway` record whose Integration User is that user and whose ERPNext Company is the allowed company.
5. Set the same contract version and allowed direction/transaction scope on settings and the gateway.

Every V1 method checks the authenticated user, enabled state, `Tally Gateway` role, exact user-to-gateway assignment, gateway enabled state, global Gateway Mode, company, contract version, direction, and transaction type where relevant. A request-supplied company never grants scope; it must equal the stored gateway company and global integration company.

Lease tokens are separate short-lived capabilities returned only by `claim`. Frappe stores only their SHA-256 digest. A lease token must not be placed in URLs or logs.

Frappe may reject a malformed/invalid `Authorization` header before the whitelisted method executes; that transport-level response follows the installed Frappe version. Once a gateway method executes, its response uses the V1 envelope.
