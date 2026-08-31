from __future__ import annotations

import re
from dataclasses import dataclass
from xml.etree import ElementTree as ET


class TallyResponseError(ValueError):
    pass


_NUMERIC_CHARACTER_REFERENCE = re.compile(r"&#(?:(x[0-9a-fA-F]+)|([0-9]+));")
_RAW_XML_CONTROL_CHARACTER = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def _sanitize_tally_xml(raw: str) -> str:
    """Remove XML 1.0 control characters occasionally emitted by Tally.

    Tally uses values such as ``&#4; Not Applicable`` in otherwise valid XML.
    XML 1.0 parsers must reject those references, so remove only prohibited
    control code points while preserving normal numeric character references.
    """

    def replace_reference(match: re.Match[str]) -> str:
        value = int(match.group(1), 16) if match.group(1) else int(match.group(2))
        valid = value in {0x09, 0x0A, 0x0D} or 0x20 <= value <= 0xD7FF or 0xE000 <= value <= 0xFFFD
        return match.group(0) if valid else ""

    return _RAW_XML_CONTROL_CHARACTER.sub(
        "", _NUMERIC_CHARACTER_REFERENCE.sub(replace_reference, raw)
    )


def _parse_xml(raw: str) -> ET.Element:
    try:
        return ET.fromstring(_sanitize_tally_xml(raw.strip()))
    except (ET.ParseError, AttributeError) as exc:
        raise TallyResponseError(f"Tally returned invalid XML: {exc}") from exc


@dataclass(frozen=True)
class ImportResult:
    success: bool
    status: int
    created: int
    altered: int
    ignored: int
    errors: int
    exceptions: int
    last_master_id: str | None
    last_voucher_id: str | None
    message: str | None
    raw: str


def _text(root: ET.Element, *tags: str) -> str | None:
    for tag in tags:
        element = root.find(f".//{tag}")
        if element is not None and element.text:
            return element.text.strip()
    return None


def _int(root: ET.Element, tag: str) -> int:
    raw = _text(root, tag)
    try:
        return int(raw or 0)
    except ValueError:
        return 0


def parse_import_response(raw: str) -> ImportResult:
    root = _parse_xml(raw)

    status = _int(root, "STATUS")
    errors = _int(root, "ERRORS")
    exceptions = _int(root, "EXCEPTIONS")
    message = _text(root, "LINEERROR", "DESC")
    if not message and status == 0:
        data = root.find(".//DATA")
        if data is not None and data.text and data.text.strip():
            message = data.text.strip()

    return ImportResult(
        success=status == 1 and errors == 0 and exceptions == 0,
        status=status,
        created=_int(root, "CREATED"),
        altered=_int(root, "ALTERED"),
        ignored=_int(root, "IGNORED"),
        errors=errors,
        exceptions=exceptions,
        last_master_id=_text(root, "LASTMID"),
        last_voucher_id=_text(root, "LASTVCHID"),
        message=message,
        raw=raw,
    )


def parse_export_objects(raw: str, tags: tuple[str, ...]) -> list[dict[str, str]]:
    root = _parse_xml(raw)

    objects: list[dict[str, str]] = []
    wanted = {tag.upper() for tag in tags}
    for element in root.iter():
        if element.tag.upper().split("}")[-1] not in wanted:
            continue
        values: dict[str, str] = {}
        for child in element:
            key = child.tag.upper().split("}")[-1]
            if child.text and child.text.strip():
                values[key] = child.text.strip()
            for leaf in child:
                leaf_key = leaf.tag.upper().split("}")[-1]
                if leaf.text and leaf.text.strip():
                    value = leaf.text.strip()
                    values[leaf_key] = (
                        f"{values[leaf_key]}\n{value}" if leaf_key in values else value
                    )
        name = values.get("NAME") or element.attrib.get("NAME")
        if name:
            values["NAME"] = name
            objects.append(values)
    return objects
