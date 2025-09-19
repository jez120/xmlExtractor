"""XLSX writer utilities using :mod:`openpyxl`."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Tuple

try:  # pragma: no cover - exercised during runtime
    from openpyxl import Workbook, load_workbook
    from openpyxl.utils import get_column_letter
    HAS_OPENPYXL = True
except Exception:  # pragma: no cover - fallback path is unit tested
    Workbook = None  # type: ignore[assignment]
    load_workbook = None  # type: ignore[assignment]
    get_column_letter = None  # type: ignore[assignment]
    HAS_OPENPYXL = False
    import xml.etree.ElementTree as ET
    from zipfile import ZIP_DEFLATED, ZipFile

from .mapping import MappingModel


@dataclass
class RowPayload:
    """Represents a row ready to be written to Excel."""

    key: str
    data: Dict[str, object]


def _ensure_columns(record: Dict[str, object], columns: Iterable[str]) -> Dict[str, object]:
    return {col: record.get(col, "") for col in columns}


def write_rows(
    output_dir: Path,
    mapping: MappingModel,
    rows: List[RowPayload],
    key_builder: Callable[[Dict[str, object]], str],
) -> Tuple[int, Path]:
    """Write *rows* into the workbook defined by *mapping*.

    Returns the number of rows written and the path to the workbook.
    """

    output_dir.mkdir(parents=True, exist_ok=True)
    workbook_path = output_dir / f"{mapping.sheetName}.xlsx"
    columns = mapping.column_names()

    if not HAS_OPENPYXL:
        return _write_without_openpyxl(workbook_path, mapping.sheetName, columns, rows, key_builder)

    if workbook_path.exists():
        workbook = load_workbook(workbook_path)
        if mapping.sheetName in workbook.sheetnames:
            worksheet = workbook[mapping.sheetName]
        else:
            worksheet = workbook.create_sheet(mapping.sheetName)
            worksheet.append(list(columns))
    else:
        workbook = Workbook()
        default_sheet = workbook.active
        workbook.remove(default_sheet)
        worksheet = workbook.create_sheet(mapping.sheetName)
        worksheet.append(list(columns))

    header = [cell.value for cell in worksheet[1]] if worksheet.max_row >= 1 else []
    if header != list(columns):
        worksheet.delete_rows(1, worksheet.max_row)
        worksheet.append(list(columns))

    ordered_keys: List[str] = []
    existing_map: Dict[str, Dict[str, object]] = {}

    for row in worksheet.iter_rows(min_row=2, values_only=True):
        record = {col: (row[idx] if idx < len(row) else "") for idx, col in enumerate(columns)}
        record = _ensure_columns(record, columns)
        key = key_builder(record)
        if key not in existing_map:
            existing_map[key] = record
            ordered_keys.append(key)

    written = 0
    for payload in rows:
        if payload.key in existing_map:
            continue
        record = _ensure_columns(payload.data, columns)
        existing_map[payload.key] = record
        ordered_keys.append(payload.key)
        written += 1

    if worksheet.max_row > 1:
        worksheet.delete_rows(2, worksheet.max_row - 1)
    for key in ordered_keys:
        record = existing_map[key]
        worksheet.append([record.get(col, "") for col in columns])

    worksheet.freeze_panes = "A2"
    for index, column_name in enumerate(columns, start=1):
        max_length = len(str(column_name))
        for key in ordered_keys:
            value = existing_map[key].get(column_name, "")
            if value is None:
                value = ""
            max_length = max(max_length, len(str(value)))
        adjusted = min(max(max_length + 2, 12), 60)
        worksheet.column_dimensions[get_column_letter(index)].width = adjusted

    workbook.save(workbook_path)

    return written, workbook_path


__all__ = ["RowPayload", "write_rows"]


def _write_without_openpyxl(
    workbook_path: Path,
    sheet_name: str,
    columns: List[str],
    rows: List[RowPayload],
    key_builder: Callable[[Dict[str, object]], str],
) -> Tuple[int, Path]:
    existing = _fallback_read(workbook_path, columns)
    ordered_keys: List[str] = []
    existing_map: Dict[str, Dict[str, object]] = {}

    for record in existing:
        key = key_builder(record)
        if key not in existing_map:
            existing_map[key] = record
            ordered_keys.append(key)

    written = 0
    for payload in rows:
        if payload.key in existing_map:
            continue
        record = _ensure_columns(payload.data, columns)
        existing_map[payload.key] = record
        ordered_keys.append(payload.key)
        written += 1

    ordered_records = [existing_map[key] for key in ordered_keys]
    _fallback_write(workbook_path, sheet_name, columns, ordered_records)
    return written, workbook_path


def _fallback_read(workbook_path: Path, columns: List[str]) -> List[Dict[str, object]]:
    if not workbook_path.exists():
        return []
    try:
        with ZipFile(workbook_path) as zf:
            with zf.open("xl/worksheets/sheet1.xml") as sheet_file:
                root = ET.fromstring(sheet_file.read())
    except Exception:
        return []

    ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    sheet_data = root.find(f"{ns}sheetData")
    if sheet_data is None:
        return []

    rows: List[Dict[str, object]] = []
    for idx, row_el in enumerate(sheet_data.findall(f"{ns}row"), start=1):
        cells = [cell for cell in row_el.findall(f"{ns}c")]
        values: List[str] = []
        for cell in cells:
            value = ""
            is_el = cell.find(f"{ns}is")
            if is_el is not None:
                t_el = is_el.find(f"{ns}t")
                if t_el is not None and t_el.text is not None:
                    value = t_el.text
            else:
                v_el = cell.find(f"{ns}v")
                if v_el is not None and v_el.text is not None:
                    value = v_el.text
            values.append(value)
        if idx == 1:
            continue  # header row
        record = {columns[i]: (values[i] if i < len(values) else "") for i in range(len(columns))}
        rows.append(record)
    return rows


def _fallback_write(
    workbook_path: Path,
    sheet_name: str,
    columns: List[str],
    records: List[Dict[str, object]],
) -> None:
    column_widths = _calculate_widths(columns, records)
    sheet_xml = _build_sheet_xml(columns, records, column_widths)
    workbook_xml = _build_workbook_xml(sheet_name)
    workbook_rels_xml = _build_workbook_rels_xml()
    styles_xml = _build_styles_xml()

    workbook_path.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(workbook_path, "w", ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", _CONTENT_TYPES)
        zf.writestr("_rels/.rels", _ROOT_RELS)
        zf.writestr("xl/workbook.xml", workbook_xml)
        zf.writestr("xl/_rels/workbook.xml.rels", workbook_rels_xml)
        zf.writestr("xl/styles.xml", styles_xml)
        zf.writestr("xl/worksheets/sheet1.xml", sheet_xml)


def _calculate_widths(columns: List[str], records: List[Dict[str, object]]) -> List[float]:
    widths: List[float] = []
    for column in columns:
        max_length = len(column)
        for record in records:
            value = record.get(column, "")
            if value is None:
                value = ""
            max_length = max(max_length, len(str(value)))
        widths.append(min(max(max_length + 2, 12), 60))
    return widths


def _column_letter_fallback(index: int) -> str:
    result = ""
    while index:
        index, remainder = divmod(index - 1, 26)
        result = chr(65 + remainder) + result
    return result or "A"


def _build_sheet_xml(
    columns: List[str],
    records: List[Dict[str, object]],
    column_widths: List[float],
) -> str:
    ns = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    root = ET.Element("worksheet", attrib={"xmlns": ns})
    sheet_views = ET.SubElement(root, "sheetViews")
    sheet_view = ET.SubElement(sheet_views, "sheetView", attrib={"workbookViewId": "0"})
    ET.SubElement(sheet_view, "pane", attrib={"ySplit": "1", "topLeftCell": "A2", "state": "frozen"})
    cols_el = ET.SubElement(root, "cols")
    for idx, width in enumerate(column_widths, start=1):
        ET.SubElement(
            cols_el,
            "col",
            attrib={
                "min": str(idx),
                "max": str(idx),
                "width": f"{width:.2f}",
                "customWidth": "1",
            },
        )

    sheet_data = ET.SubElement(root, "sheetData")

    def append_row(row_index: int, values: List[str]) -> None:
        row_el = ET.SubElement(sheet_data, "row", attrib={"r": str(row_index)})
        for col_index, value in enumerate(values, start=1):
            cell_ref = f"{_column_letter_fallback(col_index)}{row_index}"
            cell = ET.SubElement(row_el, "c", attrib={"r": cell_ref, "t": "inlineStr"})
            is_el = ET.SubElement(cell, "is")
            t_el = ET.SubElement(is_el, "t")
            t_el.text = str(value)

    append_row(1, columns)
    for offset, record in enumerate(records, start=2):
        append_row(offset, [record.get(col, "") for col in columns])

    xml_bytes = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    return xml_bytes.decode("utf-8")


def _build_workbook_xml(sheet_name: str) -> str:
    safe_name = (sheet_name or "Sheet1").replace("\"", "'")
    return (
        "<?xml version=\"1.0\" encoding=\"UTF-8\" standalone=\"yes\"?>\n"
        "<workbook xmlns=\"http://schemas.openxmlformats.org/spreadsheetml/2006/main\"\n"
        " xmlns:r=\"http://schemas.openxmlformats.org/officeDocument/2006/relationships\">\n"
        "  <sheets>\n"
        f"    <sheet name=\"{safe_name}\" sheetId=\"1\" r:id=\"rId1\"/>\n"
        "  </sheets>\n"
        "</workbook>\n"
    )


def _build_workbook_rels_xml() -> str:
    return """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>
  <Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>
</Relationships>
"""


def _build_styles_xml() -> str:
    return """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
  <fonts count="1"><font><sz val="11"/><name val="Calibri"/></font></fonts>
  <fills count="1"><fill><patternFill patternType="none"/></fill></fills>
  <borders count="1"><border/></borders>
  <cellStyleXfs count="1"><xf/></cellStyleXfs>
  <cellXfs count="1"><xf xfId="0"/></cellXfs>
</styleSheet>
"""


_CONTENT_TYPES = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>
  <Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>
  <Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>
</Types>
"""


_ROOT_RELS = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>
</Relationships>
"""
