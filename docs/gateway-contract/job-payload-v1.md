# Job Payload V1

The claim response carries an explicit allowlisted business envelope, not a serialized Frappe document and not final Tally XML. The canonical schema is `job-payload-v1.schema.json` and the canonical example is `examples/sales-order-job.json`.

The envelope identifies contract/payload versions, job/idempotency keys, operation/direction, ERPNext and target Tally companies, source document/event/modification time, creation/expiry, transaction/validity dates, currencies and exchange rates, customer/contact/addresses, item lines, discounts, warehouses, tax rows/ledgers, payment terms, totals, references, terms, naming, exact required masters, and allowlisted extensions.

Money, rates, exchange rates, percentages, and quantities are decimal strings with exactly six fractional digits. Dates are `YYYY-MM-DD`. Timestamps are UTC ISO-8601 seconds ending `Z`. Arrays preserve ERPNext row order and include row IDs/indexes.

`extensions` contains only scalar values from administrator-configured Quotation fieldnames. Fields whose names resemble password, secret, token, API key, or private key are always excluded. Child tables and arbitrary document fields are not serialized.

Payload expiry is seven days after queue creation. Lease expiry is independent and much shorter. A connector must stop using an expired lease even if the business payload expiry is later.

Master names are supplied exactly from an explicit active mapping when one exists; otherwise the configured ERPNext visible name is used. The connector must perform exact-name checks and report mismatches rather than guessing.
