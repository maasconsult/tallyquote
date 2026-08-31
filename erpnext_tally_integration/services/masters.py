from __future__ import annotations

import hashlib
import json
import uuid
from typing import Any

import frappe
from frappe import _
from frappe.utils import now_datetime

from erpnext_tally_integration.services.client import TallyClient, TallyImportError
from erpnext_tally_integration.services.exceptions import block_with_exception
from erpnext_tally_integration.services.logging import create_sync_log
from erpnext_tally_integration.services.response import parse_export_objects
from erpnext_tally_integration.services.settings import IntegrationSettings, get_settings
from erpnext_tally_integration.services.xml_builder import (
    export_collection_xml,
    import_master_xml,
)


MASTER_META = {
    "Customer": {"collection": "Ledger", "tags": ("LEDGER",)},
    "Item": {"collection": "StockItem", "tags": ("STOCKITEM", "STOCKITEM.LIST")},
    "UOM": {"collection": "Unit", "tags": ("UNIT",)},
    "Warehouse": {"collection": "Godown", "tags": ("GODOWN",)},
    "Account": {"collection": "Ledger", "tags": ("LEDGER",)},
}


def canonical_hash(values: dict[str, Any]) -> str:
    normalized = json.dumps(values, sort_keys=True, default=str, ensure_ascii=False)
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def display_name(doc, settings: IntegrationSettings) -> str:
    if doc.doctype == "Customer":
        return (doc.customer_name or doc.name).strip()
    if doc.doctype == "Item":
        if settings.item_name_source == "Item Code":
            return doc.name.strip()
        return (doc.item_name or doc.name).strip()
    if doc.doctype == "UOM":
        return (getattr(doc, "uom_name", None) or doc.name).strip()
    if doc.doctype == "Warehouse":
        return (getattr(doc, "warehouse_name", None) or doc.name).strip()
    if doc.doctype == "Account":
        return (getattr(doc, "account_name", None) or doc.name).strip()
    return doc.name.strip()


def _tally_uom_values(name: str) -> tuple[str, str]:
    """Return a Tally-safe unit symbol and formal name."""
    formal_name = " ".join(
        part for part in "".join(character if character.isalnum() else " " for character in name).split()
        if part
    )
    symbol = "".join(character for character in name if character.isalnum())
    if not symbol or not formal_name:
        frappe.throw(_("UOM {0} has no letters or numbers that Tally can use.").format(name))
    return symbol, formal_name


def mapping_for(doc, settings: IntegrationSettings | None = None):
    settings = settings or get_settings()
    mapping_name = frappe.db.get_value(
        "Tally Master Mapping",
        {
            "tally_company": settings.company,
            "master_type": doc.doctype,
            "erpnext_doctype": doc.doctype,
            "erpnext_name": doc.name,
            "status": ("!=", "Disabled"),
        },
        "name",
    )
    return frappe.get_doc("Tally Master Mapping", mapping_name) if mapping_name else None


def _customer_address(customer: str) -> dict[str, Any]:
    address_name = frappe.db.get_value(
        "Dynamic Link",
        {"link_doctype": "Customer", "link_name": customer, "parenttype": "Address"},
        "parent",
    )
    company = get_settings().erpnext_company
    company_country = frappe.db.get_value("Company", company, "country") if company else None
    if not address_name:
        return {"country": company_country} if company_country else {}
    address = frappe.get_doc("Address", address_name)
    return {
        "address_lines": [
            line
            for line in (address.address_line1, address.address_line2, address.city)
            if line
        ],
        "state": address.state,
        "country": address.country or company_country,
        "pincode": address.pincode,
        "email": address.email_id,
        "phone": address.phone,
    }


def master_values(doc, settings: IntegrationSettings) -> dict[str, Any]:
    name = display_name(doc, settings)
    if doc.doctype == "Customer":
        address = _customer_address(doc.name)
        return {
            "name": name,
            "parent": settings.debtor_group,
            "is_billwise": True,
            "tax_id": getattr(doc, "tax_id", None) or getattr(doc, "gstin", None),
            "mobile": getattr(doc, "mobile_no", None),
            "email": getattr(doc, "email_id", None),
            **address,
        }
    if doc.doctype == "Item":
        tally_name = name.lstrip("_").strip()
        if not tally_name:
            frappe.throw(_("Item {0} has no name that Tally can use.").format(name))
        return {
            "name": tally_name,
            "parent": settings.stock_group,
            "uom": doc.stock_uom,
            "has_batch_no": bool(doc.has_batch_no),
            "has_expiry_date": bool(doc.has_expiry_date),
        }
    if doc.doctype == "UOM":
        symbol, formal_name = _tally_uom_values(name)
        return {
            "name": symbol,
            "original_name": formal_name,
            "decimal_places": 0 if getattr(doc, "must_be_whole_number", 0) else 2,
        }
    if doc.doctype == "Warehouse":
        parent = None
        if doc.parent_warehouse:
            parent_doc = frappe.get_doc("Warehouse", doc.parent_warehouse)
            # ERPNext's top-level "All Warehouses" record is a synthetic tree
            # root, not a business Godown. Attach its direct children to the
            # configured Tally root Godown instead of trying to mirror it.
            parent = (
                display_name(parent_doc, settings)
                if parent_doc.parent_warehouse
                else settings.godown
            )
        return {"name": name, "parent": parent}
    if doc.doctype == "Account":
        parent = settings.tax_group
        if doc.root_type == "Income":
            parent = "Sales Accounts"
        elif doc.name == frappe.db.get_value(
            "Company", settings.erpnext_company, "round_off_account"
        ):
            parent = "Indirect Expenses"
        return {"name": name, "parent": parent, "is_billwise": False}
    frappe.throw(_("Unsupported master type: {0}").format(doc.doctype))


def _lookup_tally(client: TallyClient, doc, tally_name: str, settings: IntegrationSettings):
    meta = MASTER_META[doc.doctype]
    # Collection export is scoped reliably by SVCURRENTCOMPANY. Tally object
    # export can return a same-named master from another loaded company.
    request = export_collection_xml(
        settings.company,
        meta["collection"],
        (
            "Name", "MasterID", "GUID", "AlterID", "Parent", "PartyGSTIN", "BaseUnits",
            "Address", "CountryName", "LedStateName", "PinCode", "Email",
            "LedgerPhone", "LedgerMobile",
        ),
    )
    response, _duration = client.post(request)
    objects = parse_export_objects(response, meta["tags"])
    exact = [value for value in objects if value.get("NAME") == tally_name]
    return (exact[0] if exact else None), request, response


def _check_existing_signature(doc, values: dict[str, Any], tally: dict[str, str], queue_entry=None):
    differences = {}
    if doc.doctype == "Customer" and values.get("tax_id") and tally.get("PARTYGSTIN"):
        if values["tax_id"].strip() != tally["PARTYGSTIN"].strip():
            differences["tax_id"] = {
                "erpnext": values["tax_id"],
                "tally": tally["PARTYGSTIN"],
            }
    if doc.doctype == "Item" and tally.get("BASEUNITS"):
        if values["uom"] != tally["BASEUNITS"]:
            differences["uom"] = {"erpnext": values["uom"], "tally": tally["BASEUNITS"]}
    if differences:
        block_with_exception(
            "Data Mismatch",
            _("A Tally master named {0} exists but identifying fields differ.").format(values["name"]),
            reference_doctype=doc.doctype,
            reference_name=doc.name,
            queue_entry=queue_entry,
            master_type=doc.doctype,
            erpnext_name=values["name"],
            tally_name=tally.get("NAME"),
            differences=differences,
            recommended_action="Review the differing fields and explicitly link or correct the master.",
        )


def _save_mapping(doc, values, tally, settings, source="ERPNext"):
    mapping = frappe.get_doc(
        {
            "doctype": "Tally Master Mapping",
            "master_type": doc.doctype,
            "tally_company": settings.company,
            "status": "Active",
            "source_system": source,
            "integration_uuid": str(uuid.uuid4()),
            "erpnext_doctype": doc.doctype,
            "erpnext_name": doc.name,
            "tally_name": values["name"],
            "tally_master_id": tally.get("MASTERID"),
            "tally_guid": tally.get("GUID"),
            "tally_alter_id": tally.get("ALTERID"),
            "sync_hash": canonical_hash(values),
            "last_synced_at": now_datetime(),
            "last_verified_at": now_datetime(),
        }
    ).insert(ignore_permissions=True)
    return mapping


def ensure_master(doc, *, queue_entry: str | None = None):
    settings = get_settings()
    existing_mapping = mapping_for(doc, settings)
    values = master_values(doc, settings)
    current_name = values["name"]
    client = TallyClient(settings)
    tally = None
    if existing_mapping:
        if existing_mapping.tally_name != current_name:
            existing_mapping.db_set("status", "Name Mismatch", update_modified=False)
            block_with_exception(
                "Name Mismatch",
                _("The linked ERPNext and Tally master names no longer match."),
                reference_doctype=doc.doctype,
                reference_name=doc.name,
                queue_entry=queue_entry,
                master_type=doc.doctype,
                erpnext_name=current_name,
                tally_name=existing_mapping.tally_name,
                mapping=existing_mapping.name,
                recommended_action="Choose which system's name should be applied to both records.",
            )

        # A mapping is only a local reference; the Tally company may have been
        # restored, replaced, or had the master deleted since it was recorded.
        # Verify it before using the name in a voucher and recreate it below if
        # automatic master creation is enabled.
        if existing_mapping.status != "Missing in Tally":
            tally, _lookup_request, _lookup_response = _lookup_tally(
                client, doc, existing_mapping.tally_name, settings
            )
        if tally:
            _check_existing_signature(doc, values, tally, queue_entry)
            current_hash = canonical_hash(values)
            if doc.doctype == "Customer" and existing_mapping.sync_hash != current_hash:
                request = import_master_xml(
                    settings.company, doc.doctype, values, action="Alter"
                )
                result, duration = client.import_xml(request)
                create_sync_log(
                    operation="Update Customer",
                    direction="ERPNext to Tally",
                    status="Success",
                    reference_doctype=doc.doctype,
                    reference_name=doc.name,
                    queue_entry=queue_entry,
                    request_xml=request,
                    result=result,
                    duration_ms=duration,
                )
                existing_mapping.db_set(
                    {
                        "status": "Active",
                        "sync_hash": current_hash,
                        "last_synced_at": now_datetime(),
                        "last_verified_at": now_datetime(),
                    },
                    update_modified=False,
                )
                return existing_mapping
            existing_mapping.db_set(
                {
                    "status": "Active",
                    "tally_master_id": tally.get("MASTERID"),
                    "tally_guid": tally.get("GUID"),
                    "tally_alter_id": tally.get("ALTERID"),
                    "last_verified_at": now_datetime(),
                },
                update_modified=False,
            )
            return existing_mapping
        existing_mapping.db_set("status", "Missing in Tally", update_modified=False)

    if doc.doctype == "Item" and doc.stock_uom:
        ensure_configured_stock_group(settings.stock_group, queue_entry)
        uom_mapping = ensure_master(
            frappe.get_doc("UOM", doc.stock_uom), queue_entry=queue_entry
        )
        values["uom"] = uom_mapping.tally_name
    if doc.doctype == "Warehouse" and doc.parent_warehouse:
        parent_doc = frappe.get_doc("Warehouse", doc.parent_warehouse)
        if parent_doc.parent_warehouse:
            ensure_master(parent_doc, queue_entry=queue_entry)

    if not existing_mapping:
        tally, _lookup_request, _lookup_response = _lookup_tally(
            client, doc, values["name"], settings
        )
        if tally:
            _check_existing_signature(doc, values, tally, queue_entry)
            return _save_mapping(doc, values, tally, settings)

    if not settings.auto_create_masters:
        block_with_exception(
            "Missing Master",
            _("Master {0} does not exist in Tally and automatic creation is disabled.").format(
                values["name"]
            ),
            reference_doctype=doc.doctype,
            reference_name=doc.name,
            queue_entry=queue_entry,
            master_type=doc.doctype,
            erpnext_name=values["name"],
            recommended_action="Create the master in Tally or enable automatic master creation.",
        )

    request = import_master_xml(settings.company, doc.doctype, values)
    try:
        result, duration = client.import_xml(request)
    except TallyImportError as exc:
        create_sync_log(
            operation=f"Create {doc.doctype}",
            direction="ERPNext to Tally",
            status="Failed",
            reference_doctype=doc.doctype,
            reference_name=doc.name,
            queue_entry=queue_entry,
            request_xml=request,
            response_xml=exc.result.raw if exc.result else None,
            result=exc.result,
            error_message=str(exc),
        )
        raise

    tally, _verify_request, _verify_response = _lookup_tally(
        client, doc, values["name"], settings
    )
    if not tally:
        message = _(
            "Tally acknowledged {0} '{1}' but did not create it. Check that the required Tally feature is enabled."
        ).format(doc.doctype, values["name"])
        create_sync_log(
            operation=f"Create {doc.doctype}",
            direction="ERPNext to Tally",
            status="Failed",
            reference_doctype=doc.doctype,
            reference_name=doc.name,
            queue_entry=queue_entry,
            request_xml=request,
            response_xml=result.raw,
            result=result,
            error_message=message,
        )
        raise TallyImportError(message, result)

    create_sync_log(
        operation=f"Create {doc.doctype}",
        direction="ERPNext to Tally",
        status="Success",
        reference_doctype=doc.doctype,
        reference_name=doc.name,
        queue_entry=queue_entry,
        request_xml=request,
        result=result,
        duration_ms=duration,
    )
    if existing_mapping:
        existing_mapping.db_set(
            {
                "status": "Active",
                "tally_master_id": tally.get("MASTERID"),
                "tally_guid": tally.get("GUID"),
                "tally_alter_id": tally.get("ALTERID"),
                "sync_hash": canonical_hash(values),
                "last_synced_at": now_datetime(),
                "last_verified_at": now_datetime(),
            },
            update_modified=False,
        )
        return existing_mapping
    mapping = _save_mapping(doc, values, tally, settings)
    return mapping


def ensure_configured_stock_group(name: str, queue_entry: str | None = None):
    settings = get_settings()
    client = TallyClient(settings)
    request = export_collection_xml(settings.company, "StockGroup", ("Name", "MasterID"))
    response, _ = client.post(request)
    exact = [x for x in parse_export_objects(response, ("STOCKGROUP",)) if x.get("NAME") == name]
    if exact:
        return

    request = import_master_xml(
        settings.company,
        "Stock Group",
        {"name": name, "parent": None},
    )
    result, duration = client.import_xml(request)
    create_sync_log(
        operation="Create Configured Stock Group",
        direction="ERPNext to Tally",
        status="Success",
        queue_entry=queue_entry,
        request_xml=request,
        result=result,
        duration_ms=duration,
    )

    # Tally can return STATUS=1 with IGNORED=1 when a master was not actually
    # accepted. Verify its existence before allowing a dependent item import.
    verify_response, _ = client.post(
        export_collection_xml(settings.company, "StockGroup", ("Name", "MasterID"))
    )
    verified = [
        x for x in parse_export_objects(verify_response, ("STOCKGROUP",)) if x.get("NAME") == name
    ]
    if not verified:
        raise TallyImportError(
            _("Tally did not create Stock Group '{0}'. Enable inventory for the Tally company and retry.").format(
                name
            ),
            result,
        )


def ensure_configured_ledger(name: str, parent: str, queue_entry: str | None = None):
    settings = get_settings()
    account_name = frappe.db.get_value(
        "Account", {"account_name": name, "company": settings.erpnext_company, "is_group": 0}, "name"
    )
    if account_name:
        return ensure_master(frappe.get_doc("Account", account_name), queue_entry=queue_entry)

    client = TallyClient(settings)
    request = export_collection_xml(settings.company, "Ledger", ("Name", "MasterID"))
    response, _ = client.post(request)
    exact = [x for x in parse_export_objects(response, ("LEDGER",)) if x.get("NAME") == name]
    if exact:
        return None
    request = import_master_xml(
        settings.company,
        "Account",
        {"name": name, "parent": parent, "is_billwise": False},
    )
    result, duration = client.import_xml(request)
    create_sync_log(
        operation="Create Configured Ledger",
        direction="ERPNext to Tally",
        status="Success",
        queue_entry=queue_entry,
        request_xml=request,
        result=result,
        duration_ms=duration,
    )
