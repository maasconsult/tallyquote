import pytest

from erpnext_tally_integration.services.response import TallyResponseError, parse_import_response


def test_success_response():
    result = parse_import_response(
        """<ENVELOPE><HEADER><STATUS>1</STATUS></HEADER><BODY><DATA><IMPORTRESULT>
        <CREATED>1</CREATED><ALTERED>0</ALTERED><IGNORED>0</IGNORED><ERRORS>0</ERRORS>
        <LASTMID>42</LASTMID><LASTVCHID>99</LASTVCHID></IMPORTRESULT></DATA></BODY></ENVELOPE>"""
    )
    assert result.success
    assert result.created == 1
    assert result.last_master_id == "42"
    assert result.last_voucher_id == "99"


def test_error_response():
    result = parse_import_response(
        """<ENVELOPE><HEADER><STATUS>0</STATUS></HEADER><BODY><DATA>
        <LINEERROR>Voucher totals do not match</LINEERROR><ERRORS>1</ERRORS>
        </DATA></BODY></ENVELOPE>"""
    )
    assert not result.success
    assert result.message == "Voucher totals do not match"


def test_invalid_xml():
    with pytest.raises(TallyResponseError):
        parse_import_response("not xml")

