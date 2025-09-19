"""Core extraction workflow."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

from .attach import AttachmentOutcome, handle_attachments
from .logutil import get_logger
from .manifest import Manifest
from .mapping import ColumnConfig, MappingModel, load_mapping
from .writer import RowPayload, write_rows
from .xmlutils import ElementType, evaluate_xpath, new_element, parse_xml, sub_element

LOGGER = get_logger(__name__)


@dataclass
class ExtractionOptions:
    input_path: Path
    output_path: Path
    mapping_path: Path
    recursive: bool = False
    stop_on_error: bool = False


@dataclass
class ExtractionSummary:
    files_scanned: int = 0
    rows_total: int = 0
    rows_written: int = 0
    rows_skipped: int = 0
    attachments_saved: int = 0
    attachments_skipped: int = 0
    errors: List[str] = field(default_factory=list)
    output_workbook: Optional[Path] = None

    def as_dict(self) -> Dict[str, object]:
        return {
            "files_scanned": self.files_scanned,
            "rows_total": self.rows_total,
            "rows_written": self.rows_written,
            "rows_skipped": self.rows_skipped,
            "attachments_saved": self.attachments_saved,
            "attachments_skipped": self.attachments_skipped,
            "errors": self.errors,
            "output_workbook": str(self.output_workbook) if self.output_workbook else None,
        }


def _discover_xml_files(base: Path, recursive: bool) -> List[Path]:
    pattern = "**/*.xml" if recursive else "*.xml"
    return sorted(base.glob(pattern))


def _first_text(
    node: ElementType,
    root: ElementType,
    xpath: str,
    namespaces: dict[str, str],
) -> Optional[str]:
    try:
        result = evaluate_xpath(node, xpath, namespaces, root)
    except Exception as exc:
        raise ValueError(f"Invalid XPath '{xpath}': {exc}") from exc
    if isinstance(result, list):
        if not result:
            return None
        value = result[0]
        if hasattr(value, "text"):
            return (value.text or "").strip()
        return str(value).strip()
    return str(result).strip()


def _convert_format(pattern: str) -> str:
    replacements = {
        "yyyy": "%Y",
        "MM": "%m",
        "dd": "%d",
        "HH": "%H",
        "mm": "%M",
        "ss": "%S",
    }
    for token, repl in replacements.items():
        pattern = pattern.replace(token, repl)
    return pattern


def _coerce_value(column: ColumnConfig, value: Optional[str]) -> str:
    raw = value.strip() if value is not None else None
    if raw in (None, ""):
        if column.default is not None:
            raw = str(column.default)
        elif column.required:
            raise ValueError(f"Missing required column '{column.name}'")
        else:
            return ""

    try:
        if column.type == "string":
            return raw
        if column.type == "int":
            return str(int(float(raw)))
        if column.type == "decimal":
            dec = Decimal(raw)
            return str(dec)
        if column.type == "bool":
            lowered = raw.lower()
            if lowered in {"true", "1", "yes", "y"}:
                return "True"
            if lowered in {"false", "0", "no", "n"}:
                return "False"
            raise ValueError(f"Cannot parse bool value '{raw}' for column {column.name}")
        if column.type == "date":
            dt = _parse_date(raw)
            fmt = _convert_format(column.format) if column.format else None
            return dt.strftime(fmt) if fmt else dt.isoformat()
        if column.type == "datetime":
            dt = _parse_datetime(raw)
            fmt = _convert_format(column.format) if column.format else None
            return dt.strftime(fmt) if fmt else dt.isoformat(sep=" ")
    except (ValueError, InvalidOperation) as exc:
        raise ValueError(f"Failed to convert '{raw}' for column {column.name}: {exc}") from exc

    return raw


def _parse_date(value: str) -> date:
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%Y%m%d"):
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(value).date()
    except ValueError as exc:
        raise ValueError(f"Unsupported date format: {value}") from exc


def _parse_datetime(value: str) -> datetime:
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        pass
    for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(value, fmt)
        except ValueError:
            continue
    raise ValueError(f"Unsupported datetime format: {value}")


def _build_row_dict(
    node: ElementType,
    root: ElementType,
    mapping: MappingModel,
    namespaces: dict[str, str],
) -> Dict[str, str]:
    row: Dict[str, str] = {}
    for column in mapping.columns:
        raw_value = _first_text(node, root, column.xpath, namespaces)
        row[column.name] = _coerce_value(column, raw_value)
    return row


def _evaluate_unique_key(
    row: Dict[str, str],
    mapping: MappingModel,
    node: ElementType,
    root: ElementType,
    namespaces: dict[str, str],
) -> str:
    if not mapping.uniqueKey:
        payload = json.dumps(row, sort_keys=True)
        return hashlib.sha1(payload.encode("utf-8")).hexdigest()

    key_expr = mapping.uniqueKey
    if key_expr in row:
        return row[key_expr]

    try:
        result = evaluate_xpath(node, key_expr, namespaces, root)
        if isinstance(result, list):
            if result:
                value = result[0]
                if hasattr(value, "text"):
                    value = value.text or ""
                return str(value)
        elif result is not None:
            return str(result)
    except Exception:
        pass

    if key_expr.startswith("concat(") and key_expr.endswith(")"):
        inner = key_expr[len("concat(") : -1]
        parts: List[str] = []
        current = ""
        depth = 0
        for char in inner:
            if char == "," and depth == 0:
                parts.append(current.strip())
                current = ""
            else:
                if char in "'\"":
                    depth = 1 - depth
                current += char
        if current:
            parts.append(current.strip())
        values: List[str] = []
        for part in parts:
            part = part.strip()
            if not part:
                continue
            if (part.startswith("'") and part.endswith("'")) or (
                part.startswith('"') and part.endswith('"')
            ):
                values.append(part[1:-1])
            else:
                values.append(row.get(part, ""))
        return "".join(values)

    payload = json.dumps(row, sort_keys=True)
    return hashlib.sha1(payload.encode("utf-8")).hexdigest()


def run_extraction(options: ExtractionOptions) -> ExtractionSummary:
    mapping = load_mapping(options.mapping_path)
    if not options.input_path.exists():
        raise FileNotFoundError(f"Input path {options.input_path} does not exist")
    if not options.input_path.is_dir():
        raise NotADirectoryError(f"Input path {options.input_path} is not a directory")

    summary = ExtractionSummary()
    xml_files = _discover_xml_files(options.input_path, options.recursive)
    namespaces = mapping.namespace_map()

    manifest = Manifest(options.output_path / "manifest.json")
    seen_keys = set(manifest.seen_rows())
    payloads: List[RowPayload] = []

    for xml_path in xml_files:
        summary.files_scanned += 1
        try:
            root = parse_xml(xml_path)
        except Exception as exc:  # pragma: no cover - exercised in integration tests
            message = f"Failed to parse {xml_path}: {exc}"
            LOGGER.error(message)
            summary.errors.append(message)
            if options.stop_on_error:
                raise
            continue

        nodes: Iterable[etree._Element]
        if mapping.rowMode.type == "Repeat":
            try:
                nodes = evaluate_xpath(root, mapping.rowMode.repeatXPath, namespaces, root)
            except Exception as exc:
                message = f"Invalid repeat XPath '{mapping.rowMode.repeatXPath}': {exc}"
                LOGGER.error(message)
                summary.errors.append(message)
                if options.stop_on_error:
                    raise
                continue
        else:
            nodes = [root]

        if not isinstance(nodes, list):
            nodes = list(nodes)

        row_index = 0
        for node in nodes:
            row_index += 1
            summary.rows_total += 1
            try:
                row_dict = _build_row_dict(node, root, mapping, namespaces)
            except Exception as exc:
                message = f"{xml_path} row {row_index}: {exc}"
                LOGGER.error(message)
                summary.errors.append(message)
                summary.rows_skipped += 1
                if options.stop_on_error:
                    raise
                continue

            row_key = _evaluate_unique_key(row_dict, mapping, node, root, namespaces)
            if not row_key:
                payload = json.dumps(row_dict, sort_keys=True)
                row_key = hashlib.sha1(payload.encode("utf-8")).hexdigest()

            if row_key in seen_keys:
                summary.rows_skipped += 1
                continue

            attachments = AttachmentOutcome([], 0, 0)
            if mapping.attachment.enabled:
                folder_name = _safe_folder_name(row_key or xml_path.stem)
                attachments = handle_attachments(
                    node,
                    root,
                    mapping.attachment,
                    options.output_path,
                    namespaces,
                    folder_name,
                    xml_path,
                    manifest,
                    LOGGER,
                )
                row_dict[mapping.attachment.linkColumnName] = ";".join(attachments.saved_paths)
                summary.attachments_saved += attachments.saved_count
                summary.attachments_skipped += attachments.skipped_count
            elif mapping.attachment.linkColumnName and mapping.attachment.linkColumnName in mapping.column_names():
                row_dict.setdefault(mapping.attachment.linkColumnName, "")

            payloads.append(RowPayload(key=row_key, data=row_dict))
            seen_keys.add(row_key)
            manifest.add_row(row_key, str(xml_path), _hash_row(row_dict))

    def _key_builder(record: Dict[str, object]) -> str:
        clean = {k: ("" if v is None else str(v)) for k, v in record.items()}
        node = new_element("row")
        for key, value in clean.items():
            child = sub_element(node, key)
            child.text = value
        return _evaluate_unique_key(clean, mapping, node, node, namespaces)

    if payloads:
        written, workbook_path = write_rows(options.output_path, mapping, payloads, _key_builder)
        summary.rows_written = written
        summary.output_workbook = workbook_path
    else:
        summary.rows_written = 0
        summary.output_workbook = options.output_path / f"{mapping.sheetName}.xlsx"

    manifest.save()

    LOGGER.info(
        "Processed: %s | Rows: %s | Written: %s | Skipped: %s | Attachments: %s/%s | Errors: %s",
        summary.files_scanned,
        summary.rows_total,
        summary.rows_written,
        summary.rows_skipped,
        summary.attachments_saved,
        summary.attachments_skipped,
        len(summary.errors),
    )
    LOGGER.info("Output workbook: %s", summary.output_workbook)
    return summary


def _hash_row(row: Dict[str, str]) -> str:
    payload = json.dumps(row, sort_keys=True)
    return hashlib.sha1(payload.encode("utf-8")).hexdigest()


def _safe_folder_name(value: str) -> str:
    safe = "".join(ch if ch.isalnum() or ch in {"_", "-"} else "_" for ch in value)
    return safe[:80] or "row"


__all__ = [
    "ExtractionOptions",
    "ExtractionSummary",
    "run_extraction",
]
