from __future__ import annotations

import shutil
import sys
from pathlib import Path
from typing import Dict, List

import xml.etree.ElementTree as ET
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from xml_extractor.core.extractor import ExtractionOptions, run_extraction


def test_single_row_with_attachments(tmp_path: Path) -> None:
    project_root = Path(__file__).resolve().parents[1]
    source_dir = project_root / "samples"

    input_dir = tmp_path / "input"
    shutil.copytree(source_dir, input_dir)
    assets_src = project_root / "assets"
    if assets_src.exists():
        shutil.copytree(assets_src, tmp_path / "assets")

    output_dir = tmp_path / "output"
    mapping_path = project_root / "config" / "mapping.json"

    summary = run_extraction(
        ExtractionOptions(
            input_path=input_dir,
            output_path=output_dir,
            mapping_path=mapping_path,
            recursive=False,
            stop_on_error=True,
        )
    )

    assert summary.rows_total == 2  # two XML files in samples
    assert summary.rows_written == 2
    assert summary.attachments_saved >= 2
    workbook = output_dir / "Data.xlsx"
    assert workbook.exists()

    rows = _read_sheet(workbook)
    first_row = rows[0]

    assert first_row["InvoiceNumber"] == "INV-1001"
    invoice_date = str(first_row["InvoiceDate"])
    assert invoice_date.startswith("2025-09-01")
    assert first_row["BuyerName"] == "Acme Ltd"
    assert str(first_row["NetTotal"]) in {"123.45", "123.4500"}
    assert first_row["Currency"] == "GBP"
    attachment_value = first_row.get("AttachmentPaths", "")
    parts = str(attachment_value).split(";")
    assert len(parts) == 2
    for rel in parts:
        assert (output_dir / rel).exists()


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
