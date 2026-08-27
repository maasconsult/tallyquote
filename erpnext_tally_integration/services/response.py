from __future__ import annotations

from dataclasses import dataclass
from xml.etree import ElementTree as ET


class TallyResponseError(ValueError):
    pass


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
    try:
        root = ET.fromstring(raw.strip())
    except (ET.ParseError, AttributeError) as exc:
        raise TallyResponseError(f"Tally returned invalid XML: {exc}") from exc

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
    try:
        root = ET.fromstring(raw.strip())
    except (ET.ParseError, AttributeError) as exc:
        raise TallyResponseError(f"Tally returned invalid XML: {exc}") from exc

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
        name = values.get("NAME") or element.attrib.get("NAME")
        if name:
            values["NAME"] = name
            objects.append(values)
    return objects

