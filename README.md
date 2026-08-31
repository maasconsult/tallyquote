# ERPNext Tally Integration

Installable Frappe app for ERPNext v16 and TallyPrime 7.1. V1 synchronizes submitted,
approved ERPNext Quotations to TallyPrime as Sales Orders through TallyPrime's native XML
HTTP interface. It supports both the existing direct connector and a separately configured
outbound Windows gateway contract for Managed Frappe Cloud. It does not install or require TDL.

## V1 behavior

- A Quotation is queued only after it is submitted and its workflow state matches a value
  configured in **Approved Workflow States**.
- The connector creates or validates Customer/Ledger, Item/Stock Item, UOM/Unit,
  Warehouse/Godown, and tax/account ledgers before creating the Sales Order.
- Exact visible names are maintained. Stable ERPNext IDs and Tally Master IDs are stored in
  **Tally Master Mapping**; names are never treated as the permanent identity.
- A pre-existing same-name master with a conflicting tax ID or UOM blocks the order and creates
  a user-facing **Tally Integration Exception**.
- Jobs are idempotent and durable. Temporary failures use progressive retries; terminal failures
  create an exception.
- Gateway Mode exposes authenticated POST-only V1 APIs for heartbeat, locked job leases,
  renewal, success/failure reporting, status, reconciliation, and safe bootstrap guidance.
- Direct-connect Mode and Gateway Mode are mutually exclusive, preventing two processors from
  creating the same Tally business operation.
- Cancelling or deleting a synchronized Quotation never deletes a Tally voucher automatically.
  It creates an exception instructing the assigned user to delete it manually.
- An hourly pull discovers new Tally Customers, Stock Items, Units, and Godowns and creates or
  links their ERPNext equivalents.

## Installation

From the bench directory:

```bash
bench get-app /path/to/erpnext_tally_integration
bench --site your-site install-app erpnext_tally_integration
bench --site your-site migrate
bench restart
```

Assign **Tally Integration Manager** to administrators and **Tally Integration User** to staff
who will work with mappings and exceptions.

## Configuration

1. Open **Tally Integration Settings**.
2. Select the ERPNext Company and enter the exact loaded Tally company name.
3. Enter the Tally IP/host and HTTP port (normally `9000`).
4. Enter the exact Tally Sales Order voucher type.
5. Configure the approved workflow state names, one per line.
6. Confirm the default debtor group, stock group, Sales ledger, tax group, and godown.
7. Select whether a Tally Stock Item name comes from ERPNext Item Name or Item Code.
8. Set the exception owner and retry policy.
9. Save, use **Test Connection**, then enable the integration.

For Managed Frappe Cloud, disable **Enable Direct-connect Mode**, enable **Enable Gateway Mode**,
configure the V1 timing/scope/naming fields, create a dedicated enabled System User with the
**Tally Gateway** role, and bind it to an enabled **Tally Gateway** record. The API secret remains
only on the future connector machine. See [Windows Connector Context](docs/CONNECTOR_CONTEXT.md)
and [Gateway Contract](docs/gateway-contract/README.md).

TallyPrime must be running, its HTTP server must be enabled on the configured port, and the
configured company must be loaded. The ERPNext worker host must be able to reach that IP and port.

## Operational records

- **Tally Integration Settings**: endpoint and business defaults.
- **Tally Master Mapping**: durable identity registry and name-sanity state.
- **Tally Sync Queue**: idempotent, retryable work.
- **Tally Sync Log**: immutable request/response evidence.
- **Tally Integration Exception**: blocking mismatch and manual-action workflow.
- **Tally Gateway**: company-scoped machine identity, allowed contract, and heartbeat health.

Raw XML logs can contain names, addresses, and tax identifiers. Restrict the Manager role and
apply the site's normal retention and backup policy.

Gateway queue payloads are explicit allowlists and never contain credentials. Lease tokens are
returned once to the claimant and stored only as SHA-256 digests.

## Supported Quotation mapping

V1 maps the transaction date, validity/delivery date, customer, address, tax ID, currency,
quotation number/reference, item names, descriptions, quantity, UOM, rate, net amount,
warehouse/godown, sales ledger allocations, tax/charge ledger allocations, totals, shipping rule,
and terms/narration. It validates that item plus charge totals equal the selected grand total before
sending the voucher.

## Deliberate V1 limitations

- No installed TDL and no Tally-side ERPNext UUID/UDF.
- Tally-initiated changes are discovered by hourly polling rather than pushed in real time.
- Renames are not silently propagated. They create an exception for an explicit decision.
- Deletions and cancellations are manual in Tally by design.
- Mapping of unusual voucher classes, compound UOMs, advanced batch allocations, cost centres,
  and company-specific custom fields should be validated against an exported specimen Sales Order
  from the target Tally company before production rollout.
- A staging company and representative quotation set must be used for acceptance testing.

## Tests

Pure XML and response parser tests can be run outside a bench with `pytest`. Full integration tests
must run in an ERPNext v16 bench against a non-production TallyPrime company.

# ERPNext-Tally-Integration
