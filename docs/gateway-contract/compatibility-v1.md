# Compatibility V1

Implemented against Frappe 16.31.0 and ERPNext 16.32.3 for TallyPrime 7.1. Contract version is `1.0`.

Direct-connect remains available and retains its existing native Tally XML HTTP behavior. Existing installations are defaulted to Direct-connect Mode during migration. Settings validation forbids Direct-connect Mode and Gateway Mode from being enabled together. Direct master hooks, direct queue workers, direct reconciliation, and connection testing all check the direct-mode flag.

Gateway mode performs no cloud-to-private-network Tally call. The Windows gateway will connect to Frappe Cloud with outbound HTTPS and to local Tally with XML over HTTP (normally `http://127.0.0.1:9000`). Local Tally HTTP must never be confused with the HTTPS cloud channel.

V1 has no ODBC dependency and no custom TDL dependency. It does not define inbound Tally accounting workflows. Future contract versions must use new schemas/endpoints or an explicitly compatible additive change; do not silently reinterpret V1 fields.

Retention configuration marks old final jobs and Sync Logs `Retention Eligible`; V1 does not automatically delete audit, accounting, queue, exception, or log records.
