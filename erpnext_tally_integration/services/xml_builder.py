from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Iterable, Mapping
from xml.etree import ElementTree as ET


def _add(parent: ET.Element, tag: str, value: Any = None, **attributes: str) -> ET.Element:
    element = ET.SubElement(parent, tag, attributes)
    if value is not None:
        if isinstance(value, bool):
            value = "Yes" if value else "No"
        element.text = str(value)
    return element


def _xml(root: ET.Element) -> str:
    return ET.tostring(root, encoding="unicode", short_empty_elements=False)


def _date(value: str | date | datetime | None) -> str:
    if not value:
        return ""
    if isinstance(value, (date, datetime)):
        return value.strftime("%Y%m%d")
    raw = str(value).replace("-", "")
    return raw[:8]


def _number(value: Any) -> str:
    decimal_value = Decimal(str(value or 0)).quantize(Decimal("0.01"))
    return format(decimal_value, "f")


def _quantity(value: Any, uom: str) -> str:
    decimal_value = Decimal(str(value or 0)).normalize()
    return f"{decimal_value:f} {uom}".strip()


def _base_envelope(request: str, request_type: str, request_id: str) -> tuple[ET.Element, ET.Element]:
    envelope = ET.Element("ENVELOPE")
    header = _add(envelope, "HEADER")
    _add(header, "VERSION", "1")
    _add(header, "TALLYREQUEST", request)
    _add(header, "TYPE", request_type)
    _add(header, "ID", request_id)
    body = _add(envelope, "BODY")
    return envelope, body


def connection_test_xml(company: str) -> str:
    return export_object_xml(company, "Company", company, ("Name",))


def export_collection_xml(company: str, collection: str, fields: Iterable[str]) -> str:
    envelope, body = _base_envelope("Export", "Collection", collection)
    desc = _add(body, "DESC")
    variables = _add(desc, "STATICVARIABLES")
    _add(variables, "SVEXPORTFORMAT", "$$SysName:XML")
    _add(variables, "SVCURRENTCOMPANY", company)
    fetch = _add(desc, "FETCHLIST")
    for field in fields:
        _add(fetch, "FETCH", field)
    return _xml(envelope)


def export_object_xml(company: str, subtype: str, name: str, fields: Iterable[str]) -> str:
    envelope = ET.Element("ENVELOPE")
    header = _add(envelope, "HEADER")
    _add(header, "VERSION", "1")
    _add(header, "TALLYREQUEST", "Export")
    _add(header, "TYPE", "Object")
    _add(header, "SUBTYPE", subtype)
    _add(header, "ID", name, TYPE="Name")
    body = _add(envelope, "BODY")
    desc = _add(body, "DESC")
    variables = _add(desc, "STATICVARIABLES")
    _add(variables, "SVEXPORTFORMAT", "$$SysName:XML")
    _add(variables, "SVCURRENTCOMPANY", company)
    _add(desc, "SUBTYPE", subtype)
    fetch = _add(desc, "FETCHLIST")
    for field in fields:
        _add(fetch, "FETCH", field)
    return _xml(envelope)


def import_master_xml(
    company: str,
    master_type: str,
    values: Mapping[str, Any],
    action: str = "Create",
) -> str:
    envelope, body = _base_envelope("Import", "Data", "All Masters")
    desc = _add(body, "DESC")
    variables = _add(desc, "STATICVARIABLES")
    _add(variables, "SVCURRENTCOMPANY", company)
    _add(variables, "IMPORTDUPS", "@@DUPIGNORE")
    data = _add(body, "DATA")
    message = _add(data, "TALLYMESSAGE", **{"xmlns:UDF": "TallyUDF"})

    tag = {
        "Customer": "LEDGER",
        "Account": "LEDGER",
        "Item": "STOCKITEM",
        "Stock Group": "STOCKGROUP",
        "UOM": "UNIT",
        "Warehouse": "GODOWN",
    }[master_type]
    master = _add(message, tag, NAME=str(values["name"]), ACTION=action)
    _add(master, "NAME", values["name"])

    if master_type in {"Customer", "Account"}:
        _add(master, "PARENT", values["parent"])
        _add(master, "ISBILLWISEON", bool(values.get("is_billwise", master_type == "Customer")))
        _add(master, "AFFECTSSTOCK", False)
        if values.get("country"):
            _add(master, "COUNTRYNAME", values["country"])
        if values.get("state"):
            _add(master, "LEDSTATENAME", values["state"])
        if values.get("pincode"):
            _add(master, "PINCODE", values["pincode"])
        if values.get("email"):
            _add(master, "EMAIL", values["email"])
        if values.get("phone"):
            _add(master, "LEDGERPHONE", values["phone"])
        if values.get("mobile"):
            _add(master, "LEDGERMOBILE", values["mobile"])
        if values.get("tax_id"):
            _add(master, "PARTYGSTIN", values["tax_id"])
        addresses = values.get("address_lines") or []
        if addresses:
            address_list = _add(master, "ADDRESS.LIST", TYPE="String")
            for line in addresses:
                _add(address_list, "ADDRESS", line)

    elif master_type == "Item":
        _add(master, "PARENT", values["parent"])
        _add(master, "BASEUNITS", values["uom"])
        _add(master, "ISBATCHWISEON", bool(values.get("has_batch_no")))
        _add(master, "ISPERISHABLEON", bool(values.get("has_expiry_date")))

    elif master_type == "UOM":
        _add(master, "ISSIMPLEUNIT", True)
        if values.get("original_name"):
            _add(master, "ORIGINALNAME", values["original_name"])
        _add(master, "DECIMALPLACES", int(values.get("decimal_places", 2)))

    elif master_type == "Warehouse":
        if values.get("parent"):
            _add(master, "PARENT", values["parent"])

    elif master_type == "Stock Group":
        if values.get("parent"):
            _add(master, "PARENT", values["parent"])

    return _xml(envelope)


def sales_order_xml(company: str, order: Mapping[str, Any], action: str = "Create") -> str:
    envelope, body = _base_envelope("Import", "Data", "Vouchers")
    desc = _add(body, "DESC")
    variables = _add(desc, "STATICVARIABLES")
    _add(variables, "SVCURRENTCOMPANY", company)
    _add(variables, "IMPORTDUPS", "@@DUPIGNORE")
    data = _add(body, "DATA")
    message = _add(data, "TALLYMESSAGE", **{"xmlns:UDF": "TallyUDF"})
    attributes = {
        "REMOTEID": str(order["remote_id"]),
        "VCHTYPE": str(order["voucher_type"]),
        "ACTION": action,
        "OBJVIEW": "Invoice Voucher View",
    }
    if action == "Alter":
        attributes.update(
            {
                "DATE": _date(order["date"]),
                "TAGNAME": "Voucher Number",
                "TAGVALUE": str(order["number"]),
            }
        )
    voucher = _add(message, "VOUCHER", **attributes)

    _add(voucher, "DATE", _date(order["date"]))
    _add(voucher, "EFFECTIVEDATE", _date(order.get("delivery_date") or order["date"]))
    _add(voucher, "VOUCHERTYPENAME", order["voucher_type"])
    _add(voucher, "VOUCHERNUMBER", order["number"])
    _add(voucher, "REFERENCE", order["number"])
    _add(voucher, "PARTYLEDGERNAME", order["party_name"])
    _add(voucher, "BASICBASEPARTYNAME", order["party_name"])
    _add(voucher, "BASICBUYERNAME", order.get("customer_name") or order["party_name"])
    _add(voucher, "PERSISTEDVIEW", "Invoice Voucher View")
    _add(voucher, "ISINVOICE", False)
    _add(voucher, "ISORDERVCH", True)
    _add(voucher, "NARRATION", order.get("narration") or "")
    _add(voucher, "BASICORDERREF", order.get("customer_reference") or order["number"])
    if order.get("currency"):
        _add(voucher, "CURRENCYNAME", order["currency"])
    if order.get("place_of_supply"):
        _add(voucher, "PLACEOFSUPPLY", order["place_of_supply"])
    if order.get("tax_id"):
        _add(voucher, "PARTYGSTIN", order["tax_id"])

    for tag, key in (
        ("BASICSHIPPEDBY", "shipping_rule"),
        ("BASICFINALDESTINATION", "shipping_address_name"),
        ("BASICBUYERSSALESTAXNO", "tax_id"),
    ):
        if order.get(key):
            _add(voucher, tag, order[key])

    address_lines = order.get("address_lines") or []
    if address_lines:
        address = _add(voucher, "ADDRESS.LIST", TYPE="String")
        buyer_address = _add(voucher, "BASICBUYERADDRESS.LIST", TYPE="String")
        for line in address_lines:
            _add(address, "ADDRESS", line)
            _add(buyer_address, "BASICBUYERADDRESS", line)

    party_entry = _add(voucher, "LEDGERENTRIES.LIST")
    _add(party_entry, "LEDGERNAME", order["party_name"])
    _add(party_entry, "ISDEEMEDPOSITIVE", True)
    _add(party_entry, "ISPARTYLEDGER", True)
    _add(party_entry, "ISLASTDEEMEDPOSITIVE", True)
    _add(party_entry, "AMOUNT", _number(-Decimal(str(order["grand_total"]))))

    for item in order["items"]:
        inventory = _add(voucher, "ALLINVENTORYENTRIES.LIST")
        _add(inventory, "STOCKITEMNAME", item["name"])
        _add(inventory, "ISDEEMEDPOSITIVE", False)
        _add(inventory, "RATE", f"{_number(item['rate'])}/{item['uom']}")
        _add(inventory, "AMOUNT", _number(item["amount"]))
        _add(inventory, "ACTUALQTY", _quantity(item["qty"], item["uom"]))
        _add(inventory, "BILLEDQTY", _quantity(item["qty"], item["uom"]))
        if item.get("description"):
            descriptions = _add(inventory, "BASICUSERDESCRIPTION.LIST", TYPE="String")
            _add(descriptions, "BASICUSERDESCRIPTION", item["description"])

        batch = _add(inventory, "BATCHALLOCATIONS.LIST")
        _add(batch, "GODOWNNAME", item["godown"])
        _add(batch, "BATCHNAME", item.get("batch") or "Primary Batch")
        _add(batch, "ORDERNO", order["number"])
        _add(batch, "ORDERDUEDATE", _date(item.get("delivery_date") or order.get("delivery_date")))
        _add(batch, "AMOUNT", _number(item["amount"]))
        _add(batch, "ACTUALQTY", _quantity(item["qty"], item["uom"]))
        _add(batch, "BILLEDQTY", _quantity(item["qty"], item["uom"]))

        allocation = _add(inventory, "ACCOUNTINGALLOCATIONS.LIST")
        _add(allocation, "LEDGERNAME", item["sales_ledger"])
        _add(allocation, "ISDEEMEDPOSITIVE", False)
        _add(allocation, "AMOUNT", _number(item["amount"]))
        _add_cost_center_allocation(allocation, order.get("cost_center"), item["amount"])

    for ledger in order.get("ledger_entries") or []:
        entry = _add(voucher, "LEDGERENTRIES.LIST")
        _add(entry, "LEDGERNAME", ledger["name"])
        is_positive = Decimal(str(ledger["amount"])) < 0
        _add(entry, "ISDEEMEDPOSITIVE", is_positive)
        _add(entry, "AMOUNT", _number(ledger["amount"]))
        _add_cost_center_allocation(entry, order.get("cost_center"), ledger["amount"])

    return _xml(envelope)


def _add_cost_center_allocation(parent, cost_center: str | None, amount: Any):
    if not cost_center:
        return
    category = _add(parent, "CATEGORYALLOCATIONS.LIST")
    _add(category, "CATEGORY", "Primary Cost Category")
    allocation = _add(category, "COSTCENTREALLOCATIONS.LIST")
    _add(allocation, "NAME", cost_center)
    _add(allocation, "AMOUNT", _number(amount))
