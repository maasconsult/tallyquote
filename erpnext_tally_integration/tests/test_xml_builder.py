from xml.etree import ElementTree as ET
from unittest import TestCase

from erpnext_tally_integration.services.xml_builder import import_master_xml, sales_order_xml


class TestXMLBuilder(TestCase):
 def test_customer_master_xml_escapes_values(self):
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
    self.assertEqual(root.findtext(".//SVCURRENTCOMPANY"), "Demo & Co")
    self.assertEqual(root.findtext(".//LEDGER/NAME"), "A & B Trading")
    self.assertEqual(root.findtext(".//ADDRESS"), "Street <One>")


 def test_customer_master_can_be_altered_with_country(self):
    root = ET.fromstring(
        import_master_xml(
            "Demo Company",
            "Customer",
            {
                "name": "Customer A",
                "parent": "Sundry Debtors",
                "country": "Saudi Arabia",
            },
            action="Alter",
        )
    )
    ledger = root.find(".//LEDGER")
    self.assertIsNotNone(ledger)
    self.assertEqual(ledger.attrib["ACTION"], "Alter")
    self.assertEqual(ledger.findtext("COUNTRYNAME"), "Saudi Arabia")


 def test_sales_order_contains_inventory_and_remote_id(self):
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
            "cost_center": "Sales Person A",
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
    self.assertIsNotNone(voucher)
    self.assertEqual(voucher.attrib["REMOTEID"], "unit-test-id")
    self.assertEqual(voucher.attrib["OBJVIEW"], "Invoice Voucher View")
    self.assertEqual(root.findtext(".//PERSISTEDVIEW"), "Invoice Voucher View")
    self.assertEqual(root.findtext(".//ISINVOICE"), "No")
    self.assertEqual(root.findtext(".//STOCKITEMNAME"), "Item A")
    self.assertEqual(root.findtext(".//ORDERNO"), "QTN-0001")
    self.assertEqual(root.findtext(".//PARTYLEDGERNAME"), "Customer A")
    self.assertEqual(root.findtext(".//COSTCENTREALLOCATIONS.LIST/NAME"), "Sales Person A")


 def test_sales_order_alter_uses_voucher_identity(self):
    order = {
        "remote_id": "unit-test-id",
        "voucher_type": "Sales Order",
        "date": "2026-08-26",
        "number": "QTN-0001",
        "party_name": "Customer A",
        "grand_total": 0,
        "items": [],
    }
    root = ET.fromstring(sales_order_xml("Demo Company", order, action="Alter"))
    voucher = root.find(".//VOUCHER")
    self.assertIsNotNone(voucher)
    self.assertEqual(voucher.attrib["ACTION"], "Alter")
    self.assertEqual(voucher.attrib["TAGNAME"], "Voucher Number")
    self.assertEqual(voucher.attrib["TAGVALUE"], "QTN-0001")


 def test_root_godown_has_no_nonexistent_primary_parent(self):
    xml = import_master_xml(
        "Demo Company",
        "Warehouse",
        {"name": "All Warehouses", "parent": None},
    )
    root = ET.fromstring(xml)
    self.assertIsNone(root.find(".//GODOWN/PARENT"))


 def test_item_uses_configured_stock_group(self):
    xml = import_master_xml(
        "Demo Company",
        "Item",
        {"name": "Item A", "parent": "Primary", "uom": "Nos"},
    )
    root = ET.fromstring(xml)
    self.assertEqual(root.findtext(".//STOCKITEM/PARENT"), "Primary")


 def test_root_stock_group_has_no_parent(self):
    xml = import_master_xml(
        "Demo Company",
        "Stock Group",
        {"name": "Primary", "parent": None},
    )
    root = ET.fromstring(xml)
    self.assertIsNone(root.find(".//STOCKGROUP/PARENT"))


 def test_uom_contains_symbol_and_formal_name(self):
    xml = import_master_xml(
        "Demo Company",
        "UOM",
        {"name": "TestUOM", "original_name": "Test UOM", "decimal_places": 2},
    )
    root = ET.fromstring(xml)
    self.assertEqual(root.findtext(".//UNIT/NAME"), "TestUOM")
    self.assertEqual(root.findtext(".//UNIT/ORIGINALNAME"), "Test UOM")
