# Master Mismatch V1

The connector must compare exact visible master names. It must not trim into a different business name, case-fold, fuzzy-match, rename, merge, delete, or silently substitute a master.

For a permanent exact-name failure, call `permanent_failure` with `error_category: "Master Data"` and `master_mismatch` containing:

- `master_type`
- `erpnext_field`
- `erpnext_value`
- `expected_tally_name` (nullable only when unknown)
- `tally_name` (nullable when no candidate exists)
- `tally_result`
- `source_document`
- `source_row` (nullable for header masters)
- `machine_error_code`
- `required_user_action`

Frappe marks the job `Exception`, clears the lease, prevents automatic retry, and creates or updates a linked `Tally Integration Exception`. The recommended action must tell the user to create/correct the exact master and manually retry. If deletion or correction of a Tally record is needed, instruct the user to review and perform it manually; neither side deletes records automatically.

The job’s `required_masters` list covers customer ledger, stock items, units, warehouses/godowns, and tax ledgers. Currency is explicit on the job and must also be validated against the selected Tally company.
