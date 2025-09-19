"""Persistence of processed rows and attachment hashes."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterable, List

from .logutil import get_logger


@dataclass
class Manifest:
    """In-memory representation of the manifest file."""

    path: Path
    rows: Dict[str, Dict[str, str]] = field(default_factory=dict)
    attachments: Dict[str, Dict[str, str]] = field(default_factory=dict)
    files: Dict[str, Dict[str, List[str]]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.path.exists():
            try:
                data = json.loads(self.path.read_text(encoding="utf-8"))
                self.rows = data.get("rows", {})
                self.attachments = data.get("attachments", {})
                self.files = data.get("files", {})
            except Exception as exc:  # pragma: no cover - corrupt manifest is rare
                get_logger(__name__).warning(
                    "Failed to load manifest %s: %s. Creating a new one.",
                    self.path,
                    exc,
                )
        else:
            self.path.parent.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------
    # Row helpers
    # ------------------------------------------------------------------
    def has_row(self, key: str) -> bool:
        return key in self.rows

    def add_row(self, key: str, xml_path: str, row_hash: str) -> None:
        self.rows[key] = {"xml_path": xml_path, "hash": row_hash}
        self.files.setdefault(xml_path, {"row_keys": [], "attachment_hashes": []})[
            "row_keys"
        ].append(key)

    def seen_rows(self) -> Iterable[str]:
        return self.rows.keys()

    # ------------------------------------------------------------------
    # Attachment helpers
    # ------------------------------------------------------------------
    def has_attachment(self, digest: str) -> bool:
        return digest in self.attachments

    def add_attachment(self, digest: str, relative_path: str, xml_path: str) -> None:
        self.attachments[digest] = {
            "path": relative_path,
            "xml_path": xml_path,
        }
        self.files.setdefault(xml_path, {"row_keys": [], "attachment_hashes": []})[
            "attachment_hashes"
        ].append(digest)

    # ------------------------------------------------------------------
    def save(self) -> None:
        data = {
            "rows": self.rows,
            "attachments": self.attachments,
            "files": self.files,
        }
        self.path.write_text(json.dumps(data, indent=2, sort_keys=True), encoding="utf-8")


__all__ = ["Manifest"]
