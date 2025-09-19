"""Attachment extraction helpers."""

from __future__ import annotations

import base64
import hashlib
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, List, Optional, Tuple
from urllib.parse import urlparse

try:  # pragma: no cover - optional dependency
    import filetype
except Exception:  # pragma: no cover - fallback when filetype is unavailable
    class _FileTypeStub:
        @staticmethod
        def guess(_: bytes) -> None:
            return None

    filetype = _FileTypeStub()  # type: ignore[assignment]

from .manifest import Manifest
from .mapping import AttachmentConfig
from .xmlutils import ElementType, evaluate_xpath


_MIME_EXTENSION_MAP = {
    "application/pdf": ".pdf",
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/gif": ".gif",
    "application/vnd.ms-outlook": ".msg",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": ".xlsx",
    "application/zip": ".zip",
    "text/plain": ".txt",
}

_MAGIC_SIGNATURES = {
    b"%PDF-": ".pdf",
    b"\xFF\xD8": ".jpg",
    b"\x89PNG\r\n\x1A\n": ".png",
    b"GIF87a": ".gif",
    b"GIF89a": ".gif",
    b"PK\x03\x04": ".zip",
    b"D0CF11E0": ".msg",
}

SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


@dataclass
class AttachmentOutcome:
    """Represents the result of handling attachments for a single XML."""

    saved_paths: List[str]
    saved_count: int
    skipped_count: int


def _sanitize_filename(name: str) -> str:
    return SAFE_FILENAME_RE.sub("_", name).strip("._") or "file"


def _first_text(
    node: ElementType,
    root: ElementType,
    expression: str,
    namespaces: dict[str, str],
) -> Optional[str]:
    if not expression:
        return None
    try:
        result = evaluate_xpath(node, expression, namespaces, root)
    except Exception:
        return None
    if isinstance(result, list):
        if not result:
            return None
        first = result[0]
        if hasattr(first, "text"):
            return first.text
        return str(first)
    return str(result)


def _decode_base64(data: str) -> Optional[bytes]:
    try:
        return base64.b64decode(data, validate=True)
    except Exception:
        return None


def _load_local_file(href: str, xml_dir: Path) -> Optional[bytes]:
    parsed = urlparse(href)
    if parsed.scheme in {"http", "https"}:
        return None
    if parsed.scheme == "file":
        target = parsed.path or parsed.netloc
        if parsed.netloc and parsed.netloc not in {"", "localhost"}:
            if parsed.path and not parsed.path.startswith(":"):
                target = f"{parsed.netloc}{parsed.path}"
            else:
                target = parsed.netloc
        if target.startswith("/") and os.name == "nt":
            target = target.lstrip("/")
        path = Path(target)
        if not path.is_absolute():
            path = (xml_dir / path).resolve()
    else:
        path = Path(href)
        if not path.is_absolute():
            path = (xml_dir / path).resolve()
    if not path.exists():
        return None
    return path.read_bytes()


def _extension_from_bytes(data: bytes) -> Optional[str]:
    if not data:
        return None
    guess = filetype.guess(data)
    if guess:
        return f".{guess.extension}"
    upper = data[:8].hex().upper()
    for magic, ext in _MAGIC_SIGNATURES.items():
        if isinstance(magic, bytes):
            if data.startswith(magic):
                return ext
        else:
            if upper.startswith(magic):
                return ext
    return None


def _extension_from_mime(mime: Optional[str]) -> Optional[str]:
    if not mime:
        return None
    mime = mime.lower()
    return _MIME_EXTENSION_MAP.get(mime)


def _ensure_extension(filename: str, mime: Optional[str], data: Optional[bytes]) -> str:
    current = Path(filename).suffix
    if current:
        return filename
    ext = _extension_from_mime(mime)
    if not ext and data:
        ext = _extension_from_bytes(data)
    if not ext:
        ext = ""
    return filename + ext


def handle_attachments(
    node: ElementType,
    root: ElementType,
    config: AttachmentConfig,
    output_dir: Path,
    namespaces: dict[str, str],
    row_folder: str,
    xml_path: Path,
    manifest: Manifest,
    logger,
) -> AttachmentOutcome:
    """Extract attachments defined in *config* for the given XML node."""

    if not config.enabled or not config.attachmentXPath:
        return AttachmentOutcome([], 0, 0)

    xml_dir = xml_path.parent
    saved: List[str] = []
    saved_count = 0
    skipped_count = 0

    root_folder = output_dir / config.saveFolderName / row_folder
    root_folder.mkdir(parents=True, exist_ok=True)

    nodes: List[ElementType] = []
    for expr in config.attachmentXPath:
        try:
            result = evaluate_xpath(node, expr, namespaces, root)
        except Exception as exc:
            logger.warning("Attachment XPath '%s' failed for %s: %s", expr, xml_path, exc)
            continue
        for item in result:
            if hasattr(item, "tag"):
                nodes.append(item)

    for index, att_node in enumerate(nodes[: config.maxPerXml]):
        filename = _first_text(att_node, root, config.filenameXPath, namespaces)
        href = _first_text(att_node, root, config.hrefXPath, namespaces)
        base64_data = _first_text(att_node, root, config.contentXPath, namespaces)
        mime = _first_text(att_node, root, config.contentTypeXPath, namespaces)

        data: Optional[bytes] = None
        if base64_data:
            data = _decode_base64(base64_data.strip())
            if data is None:
                logger.warning("Failed to decode base64 attachment in %s", xml_path)
                skipped_count += 1
                continue
        elif href:
            loaded = _load_local_file(href.strip(), xml_dir)
            if loaded is None:
                logger.warning("Attachment href '%s' could not be resolved for %s", href, xml_path)
                skipped_count += 1
                continue
            data = loaded
        else:
            logger.warning("Attachment has no content or href in %s", xml_path)
            skipped_count += 1
            continue

        safe_name = _sanitize_filename(filename or f"attachment_{index+1}")
        safe_name = _ensure_extension(safe_name, mime, data)

        digest = hashlib.sha1(data).hexdigest()
        if manifest.has_attachment(digest):
            logger.info("Skipping duplicate attachment %s from %s", safe_name, xml_path)
            skipped_count += 1
            continue

        target_path = root_folder / safe_name
        counter = 1
        while target_path.exists():
            target_path = root_folder / f"{Path(safe_name).stem}_{counter}{Path(safe_name).suffix}"
            counter += 1

        target_path.write_bytes(data)
        relative_path = str(target_path.relative_to(output_dir))
        saved.append(relative_path)
        saved_count += 1
        manifest.add_attachment(digest, relative_path, str(xml_path))
        logger.info("Saved attachment %s", target_path)

    if len(nodes) > config.maxPerXml:
        skipped_count += len(nodes) - config.maxPerXml
        logger.warning(
            "Attachment extraction truncated at %s entries for %s", config.maxPerXml, xml_path
        )

    return AttachmentOutcome(saved, saved_count, skipped_count)


__all__ = ["AttachmentOutcome", "handle_attachments"]
