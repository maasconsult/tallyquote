from unittest import TestCase

from erpnext_tally_integration.services.response import (
    TallyResponseError,
    parse_export_objects,
    parse_import_response,
)


class TestTallyResponses(TestCase):
 def test_success_response(self):
    result = parse_import_response(
        """<ENVELOPE><HEADER><STATUS>1</STATUS></HEADER><BODY><DATA><IMPORTRESULT>
        <CREATED>1</CREATED><ALTERED>0</ALTERED><IGNORED>0</IGNORED><ERRORS>0</ERRORS>
        <LASTMID>42</LASTMID><LASTVCHID>99</LASTVCHID></IMPORTRESULT></DATA></BODY></ENVELOPE>"""
    )
    self.assertTrue(result.success)
    self.assertEqual(result.created, 1)
    self.assertEqual(result.last_master_id, "42")
    self.assertEqual(result.last_voucher_id, "99")


 def test_error_response(self):
    result = parse_import_response(
        """<ENVELOPE><HEADER><STATUS>0</STATUS></HEADER><BODY><DATA>
        <LINEERROR>Voucher totals do not match</LINEERROR><ERRORS>1</ERRORS>
        </DATA></BODY></ENVELOPE>"""
    )
    self.assertFalse(result.success)
    self.assertEqual(result.message, "Voucher totals do not match")


 def test_invalid_xml(self):
    with self.assertRaises(TallyResponseError):
        parse_import_response("not xml")


 def test_tally_control_character_reference_is_sanitized(self):
    objects = parse_export_objects(
        """<ENVELOPE><STOCKITEM NAME="Consulting">
        <NAME>Consulting</NAME><ADDITIONALUNITS>&#4; Not Applicable</ADDITIONALUNITS>
        <MASTERID>211</MASTERID></STOCKITEM></ENVELOPE>""",
        ("STOCKITEM",),
    )
    self.assertEqual(objects, [
        {
            "NAME": "Consulting",
            "ADDITIONALUNITS": "Not Applicable",
            "MASTERID": "211",
        }
    ])


 def test_nested_tally_address_lines_are_preserved(self):
    objects = parse_export_objects(
        """<ENVELOPE><LEDGER NAME="Customer A"><NAME>Customer A</NAME>
        <ADDRESS.LIST><ADDRESS>Building 1</ADDRESS><ADDRESS>Riyadh</ADDRESS></ADDRESS.LIST>
        <COUNTRYNAME>Saudi Arabia</COUNTRYNAME></LEDGER></ENVELOPE>""",
        ("LEDGER",),
    )
    self.assertEqual(objects[0]["ADDRESS"], "Building 1\nRiyadh")
    self.assertEqual(objects[0]["COUNTRYNAME"], "Saudi Arabia")
