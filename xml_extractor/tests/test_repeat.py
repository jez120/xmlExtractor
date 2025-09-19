from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Dict, List

import xml.etree.ElementTree as ET
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from xml_extractor.core.extractor import ExtractionOptions, run_extraction


def test_repeat_rows_deduplicate(tmp_path: Path) -> None:
    project_root = Path(__file__).resolve().parents[1]
    samples_dir = project_root / "samples"

    input_dir = tmp_path / "input"
    input_dir.mkdir()
    (input_dir / "sample2.xml").write_text((samples_dir / "sample2.xml").read_text(), encoding="utf-8")

    mapping = {
        "sheetName": "Lines",
        "rowMode": {"type": "Repeat", "repeatXPath": "/inv:Invoice/inv:Lines/inv:Line"},
        "namespace": {
            "use": True,
            "prefixes": {"inv": "http://schemas.example.com/invoice"},
            "defaultPrefix": "inv",
        },
        "uniqueKey": "concat(InvoiceNumber,'-',Sku)",
        "attachment": {"enabled": False},
        "columns": [
            {"name": "InvoiceNumber", "xpath": "/inv:Invoice/inv:Header/inv:Number", "type": "string"},
            {"name": "Sku", "xpath": "./inv:Sku", "type": "string", "required": True},
            {"name": "Qty", "xpath": "./inv:Qty", "type": "int"},
            {"name": "Price", "xpath": "./inv:Price", "type": "decimal"},
        ],
    }

    mapping_path = tmp_path / "repeat_mapping.json"
    mapping_path.write_text(json.dumps(mapping), encoding="utf-8")

    output_dir = tmp_path / "output"

    summary = run_extraction(
        ExtractionOptions(
            input_path=input_dir,
            output_path=output_dir,
            mapping_path=mapping_path,
            recursive=False,
            stop_on_error=True,
        )
    )

    assert summary.rows_total == 2
    assert summary.rows_written == 2
    assert summary.rows_skipped == 0

    workbook = output_dir / "Lines.xlsx"
    assert workbook.exists()

    rows = _read_sheet(workbook)
    assert len(rows) == 2
    assert {row["Sku"] for row in rows} == {"SKU-1", "SKU-2"}

    second_summary = run_extraction(
        ExtractionOptions(
            input_path=input_dir,
            output_path=output_dir,
            mapping_path=mapping_path,
            recursive=False,
            stop_on_error=True,
        )
    )

    assert second_summary.rows_total == 2
    assert second_summary.rows_written == 0
    assert second_summary.rows_skipped == 2


def _read_sheet(path: Path) -> List[Dict[str, str]]:
    with ZipFile(path) as zf:
        data = zf.read("xl/worksheets/sheet1.xml")
    root = ET.fromstring(data)
    ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    sheet_data = root.find(f"{ns}sheetData")
    assert sheet_data is not None
    rows: List[Dict[str, str]] = []
    header: List[str] = []
    for idx, row_el in enumerate(sheet_data.findall(f"{ns}row"), start=1):
        values: List[str] = []
        for cell in row_el.findall(f"{ns}c"):
            text = ""
            is_el = cell.find(f"{ns}is")
            if is_el is not None:
                t_el = is_el.find(f"{ns}t")
                if t_el is not None and t_el.text is not None:
                    text = t_el.text
            else:
                v_el = cell.find(f"{ns}v")
                if v_el is not None and v_el.text is not None:
                    text = v_el.text
            values.append(text)
        if idx == 1:
            header = values
            continue
        rows.append({header[i]: (values[i] if i < len(values) else "") for i in range(len(header))})
    return rows
