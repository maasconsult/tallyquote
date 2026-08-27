from xml.etree import ElementTree as ET

from erpnext_tally_integration.services.xml_builder import import_master_xml, sales_order_xml


def test_customer_master_xml_escapes_values():
    xml = import_master_xml(
        "Demo & Co",
        "Customer",
        {
            "name": "A & B Trading",
            "parent": "Sundry Debtors",
            "tax_id": "123",
            "address_lines": ["Street <One>"],
        },
    )
    root = ET.fromstring(xml)
    assert root.findtext(".//SVCURRENTCOMPANY") == "Demo & Co"
    assert root.findtext(".//LEDGER/NAME") == "A & B Trading"
    assert root.findtext(".//ADDRESS") == "Street <One>"


def test_sales_order_contains_inventory_and_remote_id():
    xml = sales_order_xml(
        "Demo Company",
        {
            "remote_id": "unit-test-id",
            "voucher_type": "Sales Order",
            "date": "2026-08-26",
            "delivery_date": "2026-08-30",
            "number": "QTN-0001",
            "party_name": "Customer A",
            "customer_name": "Customer A",
            "currency": "SAR",
            "narration": "Test",
            "grand_total": 115,
            "items": [
                {
                    "name": "Item A",
                    "qty": 1,
                    "uom": "Nos",
                    "rate": 100,
                    "amount": 100,
                    "godown": "Main Location",
                    "sales_ledger": "Sales",
                }
            ],
            "ledger_entries": [{"name": "VAT 15%", "amount": 15}],
        },
    )
    root = ET.fromstring(xml)
    voucher = root.find(".//VOUCHER")
    assert voucher is not None
    assert voucher.attrib["REMOTEID"] == "unit-test-id"
    assert root.findtext(".//STOCKITEMNAME") == "Item A"
    assert root.findtext(".//ORDERNO") == "QTN-0001"
    assert root.findtext(".//PARTYLEDGERNAME") == "Customer A"

