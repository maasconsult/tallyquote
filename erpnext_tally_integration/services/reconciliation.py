from __future__ import annotations

import frappe
from frappe import _
from frappe.utils import now_datetime

from erpnext_tally_integration.services.client import TallyClient
from erpnext_tally_integration.services.exceptions import create_exception
from erpnext_tally_integration.services.masters import (
    _save_mapping,
    display_name,
    master_values,
)
from erpnext_tally_integration.services.response import parse_export_objects
from erpnext_tally_integration.services.settings import get_settings
from erpnext_tally_integration.services.xml_builder import export_collection_xml


COLLECTIONS = (
    ("UOM", "Unit", ("UNIT",), ("Name", "MasterID", "GUID", "AlterID", "DecimalPlaces")),
    ("Warehouse", "Godown", ("GODOWN",), ("Name", "MasterID", "GUID", "AlterID", "Parent")),
    ("Item", "StockItem", ("STOCKITEM", "STOCKITEM.LIST"), ("Name", "MasterID", "GUID", "AlterID", "Parent", "BaseUnits")),
    ("Customer", "Ledger", ("LEDGER",), ("Name", "MasterID", "GUID", "AlterID", "Parent", "PartyGSTIN")),
)


def _erp_candidates(master_type: str, tally: dict, settings) -> list[str]:
    name = tally["NAME"]
    if master_type == "Customer":
        return frappe.get_all("Customer", filters={"customer_name": name}, pluck="name")
    if master_type == "Item":
        field = "name" if settings.item_name_source == "Item Code" else "item_name"
        return frappe.get_all("Item", filters={field: name}, pluck="name")
    if master_type == "UOM":
        return [name] if frappe.db.exists("UOM", name) else []
    if master_type == "Warehouse":
        return frappe.get_all(
            "Warehouse",
            filters={"warehouse_name": name, "company": settings.erpnext_company},
            pluck="name",
        )
    return []


def _ensure_uom(name: str):
    if not frappe.db.exists("UOM", name):
        frappe.get_doc(
            {"doctype": "UOM", "uom_name": name, "must_be_whole_number": 0}
        ).insert(ignore_permissions=True)
    return frappe.get_doc("UOM", name)


def _create_erp_master(master_type: str, tally: dict, settings):
    name = tally["NAME"]
    if master_type == "UOM":
        return _ensure_uom(name)
    if master_type == "Customer":
        selling = frappe.get_single("Selling Settings")
        doc = frappe.get_doc(
            {
                "doctype": "Customer",
                "customer_name": name,
                "customer_type": "Company",
                "customer_group": getattr(selling, "customer_group", None)
                or "All Customer Groups",
                "territory": getattr(selling, "territory", None) or "All Territories",
                "tax_id": tally.get("PARTYGSTIN"),
            }
        )
    elif master_type == "Item":
        uom = tally.get("BASEUNITS") or "Nos"
        _ensure_uom(uom)
        doc = frappe.get_doc(
            {
                "doctype": "Item",
                "item_code": name,
                "item_name": name,
                "item_group": "All Item Groups",
                "stock_uom": uom,
                "is_stock_item": 1,
            }
        )
    elif master_type == "Warehouse":
        doc = frappe.get_doc(
            {
                "doctype": "Warehouse",
                "warehouse_name": name,
                "company": settings.erpnext_company,
                "is_group": 0,
            }
        )
    else:
        raise ValueError(f"Unsupported inbound master type: {master_type}")
    return doc.insert(ignore_permissions=True)


def _reconcile_object(master_type: str, tally: dict, settings):
    if master_type == "Customer" and tally.get("PARENT") != settings.debtor_group:
        return
    master_id = tally.get("MASTERID")
    mapping_name = None
    if master_id:
        mapping_name = frappe.db.get_value(
            "Tally Master Mapping",
            {
                "tally_company": settings.company,
                "master_type": master_type,
                "tally_master_id": master_id,
            },
            "name",
        )
    if not mapping_name:
        mapping_name = frappe.db.get_value(
            "Tally Master Mapping",
            {
                "tally_company": settings.company,
                "master_type": master_type,
                "tally_name": tally["NAME"],
            },
            "name",
        )
    if mapping_name:
        mapping = frappe.get_doc("Tally Master Mapping", mapping_name)
        if mapping.tally_name != tally["NAME"]:
            mapping.db_set("status", "Name Mismatch", update_modified=False)
            create_exception(
                "Name Mismatch",
                _("A linked master was renamed in TallyPrime."),
                reference_doctype=mapping.erpnext_doctype,
                reference_name=mapping.erpnext_name,
                master_type=master_type,
                erpnext_name=mapping.erpnext_name,
                tally_name=tally["NAME"],
                mapping=mapping.name,
                recommended_action="Choose which name should be applied to both systems.",
            )
        else:
            mapping.db_set(
                {
                    "status": "Active",
                    "tally_guid": tally.get("GUID"),
                    "tally_alter_id": tally.get("ALTERID"),
                    "last_verified_at": now_datetime(),
                },
                update_modified=False,
            )
        return

    candidates = _erp_candidates(master_type, tally, settings)
    if len(candidates) > 1:
        create_exception(
            "Ambiguous Match",
            _("More than one ERPNext master could match Tally master {0}.").format(tally["NAME"]),
            master_type=master_type,
            tally_name=tally["NAME"],
            differences={"erpnext_candidates": candidates},
            recommended_action="Select the correct ERPNext master and create the mapping manually.",
        )
        return

    previous_flag = getattr(frappe.flags, "in_tally_sync", False)
    frappe.flags.in_tally_sync = True
    try:
        erp_doc = (
            frappe.get_doc(master_type, candidates[0])
            if candidates
            else _create_erp_master(master_type, tally, settings)
        )
    finally:
        frappe.flags.in_tally_sync = previous_flag
    values = master_values(erp_doc, settings)
    _save_mapping(erp_doc, values, tally, settings, source="Tally")


def pull_tally_masters():
    settings = get_settings()
    if not (settings.enabled and settings.master_sync_enabled and settings.pull_from_tally):
        return
    client = TallyClient(settings)
    for master_type, collection, tags, fields in COLLECTIONS:
        request = export_collection_xml(settings.company, collection, fields)
        try:
            response, _duration = client.post(request)
            for tally in parse_export_objects(response, tags):
                _reconcile_object(master_type, tally, settings)
            frappe.db.commit()
        except Exception:
            frappe.db.rollback()
            frappe.log_error(
                title=f"Tally {master_type} pull failed",
                message=frappe.get_traceback(),
            )


def run_name_sanity_check():
    settings = get_settings()
    if not settings.enabled:
        return
    mappings = frappe.get_all(
        "Tally Master Mapping",
        filters={"tally_company": settings.company, "status": ("!=", "Disabled")},
        fields=["name", "master_type", "erpnext_doctype", "erpnext_name", "tally_name"],
    )
    for mapping in mappings:
        if not frappe.db.exists(mapping.erpnext_doctype, mapping.erpnext_name):
            frappe.db.set_value(
                "Tally Master Mapping", mapping.name, "status", "Missing in ERPNext", update_modified=False
            )
            create_exception(
                "Missing Master",
                _("The mapped ERPNext master no longer exists."),
                master_type=mapping.master_type,
                tally_name=mapping.tally_name,
                mapping=mapping.name,
            )
            continue
        doc = frappe.get_doc(mapping.erpnext_doctype, mapping.erpnext_name)
        current_name = display_name(doc, settings)
        if current_name != mapping.tally_name:
            frappe.db.set_value(
                "Tally Master Mapping", mapping.name, "status", "Name Mismatch", update_modified=False
            )
            create_exception(
                "Name Mismatch",
                _("ERPNext and Tally names differ for a linked master."),
                reference_doctype=mapping.erpnext_doctype,
                reference_name=mapping.erpnext_name,
                master_type=mapping.master_type,
                erpnext_name=current_name,
                tally_name=mapping.tally_name,
                mapping=mapping.name,
            )

