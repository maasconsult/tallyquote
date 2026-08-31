# Tally Sales Order Mapping V1

The Windows connector must convert the job envelope to TallyPrime 7.1 native XML locally. The existing direct connector in `services/xml_builder.py` is the reference for core tags, but the gateway must consume only the public payload.

| ERPNext/payload | Tally Sales Order intent |
|---|---|
| `transaction_date` | `DATE` |
| item `delivery_date`, then `valid_until` | `EFFECTIVEDATE` and order due date |
| `naming.voucher_type` | `VOUCHERTYPENAME` / `VCHTYPE` |
| `naming.voucher_number` when preservation is enabled | `VOUCHERNUMBER` |
| `naming.reference` | `REFERENCE`, `BASICORDERREF`, allocation `ORDERNO` |
| `naming.remote_id` | `REMOTEID` for Tally import idempotency |
| customer `tally_ledger_name` | `PARTYLEDGERNAME`, base/buyer party fields |
| customer tax ID | `PARTYGSTIN` / buyer tax reference where applicable |
| billing/shipping address | `ADDRESS.LIST`, buyer address and destination fields |
| currency | `CURRENCYNAME`; validate selected-company currency support |
| item `tally_item_name` | `STOCKITEMNAME` |
| description | `BASICUSERDESCRIPTION.LIST` |
| quantity/unit | `ACTUALQTY`, `BILLEDQTY` |
| net rate and net amount | inventory `RATE` and `AMOUNT` |
| warehouse | batch/allocation `GODOWNNAME` |
| delivery date | allocation `ORDERDUEDATE` |
| configured sales ledger | inventory accounting allocation ledger |
| taxes `tally_ledger_name` and `tax_amount_after_discount` | ledger entries |
| grand/rounded total | party ledger amount, with Tally debit/credit sign convention |
| terms and reference metadata | bounded `NARRATION` as locally appropriate |

Name preservation enabled means the ERPNext Quotation name is required as voucher number/reference. Disabled means the connector must allow the target voucher type’s numbering behavior but must still send the ERPNext name as `REFERENCE` and use `remote_id`/idempotency key to prevent duplicates.

Additional discount is represented in item `rate/net_rate`, `amount/net_amount`, line discount fields, and document totals. The connector must reproduce the submitted ERPNext total; it must report a permanent validation failure if the local Tally configuration cannot represent the totals exactly.

Payment terms, contact, price-list/base currency values, shipping rule, order type, campaign/source, margin fields, and custom scalar extensions are available for target-specific mapping or diagnostic narration. They must not be silently converted into accounting entries unless documented by a later contract.

Conditionally supported/unsupported in V1: compound or alternate UOMs, serial/batch-specific allocations, packing lists, BOM/manufacturing structure, sales-partner commissions, advanced voucher classes, cost-centre rules, and company-specific custom fields require real-company validation. No custom TDL is assumed. Deletion/cancellation is never automatic.
