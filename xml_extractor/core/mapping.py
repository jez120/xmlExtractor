"""Mapping configuration models without external dependencies."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

ColumnType = str


@dataclass
class NamespaceConfig:
    use: bool = False
    prefixes: Dict[str, str] = field(default_factory=dict)
    defaultPrefix: Optional[str] = None

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "NamespaceConfig":
        use = bool(data.get("use", False))
        prefixes = dict(data.get("prefixes", {}))
        default_prefix = data.get("defaultPrefix") or None
        return cls(use=use, prefixes=prefixes, defaultPrefix=default_prefix)

    def to_namespace_map(self) -> Dict[str, str]:
        if not self.use:
            return {}
        mapping = dict(self.prefixes)
        if self.defaultPrefix:
            if self.defaultPrefix not in mapping and "" in mapping:
                mapping[self.defaultPrefix] = mapping.pop("")
        return mapping


@dataclass
class RowMode:
    type: str = "Single"
    repeatXPath: Optional[str] = None

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "RowMode":
        mode_type = data.get("type", "Single")
        repeat = data.get("repeatXPath") or None
        if mode_type == "Repeat" and not repeat:
            raise ValueError("repeatXPath is required when rowMode.type is 'Repeat'")
        return cls(type=mode_type, repeatXPath=repeat)


@dataclass
class AttachmentConfig:
    enabled: bool = False
    attachmentXPath: List[str] = field(default_factory=list)
    filenameXPath: str = ""
    contentXPath: str = ""
    hrefXPath: str = ""
    contentTypeXPath: str = ""
    saveFolderName: str = "attachments"
    linkColumnName: str = "AttachmentPaths"
    maxPerXml: int = 100

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "AttachmentConfig":
        max_per_xml = int(data.get("maxPerXml", 100))
        if max_per_xml <= 0:
            raise ValueError("attachment.maxPerXml must be positive")
        return cls(
            enabled=bool(data.get("enabled", False)),
            attachmentXPath=list(data.get("attachmentXPath", [])),
            filenameXPath=str(data.get("filenameXPath", "")),
            contentXPath=str(data.get("contentXPath", "")),
            hrefXPath=str(data.get("hrefXPath", "")),
            contentTypeXPath=str(data.get("contentTypeXPath", "")),
            saveFolderName=str(data.get("saveFolderName", "attachments")),
            linkColumnName=str(data.get("linkColumnName", "AttachmentPaths")),
            maxPerXml=max_per_xml,
        )


@dataclass
class ColumnConfig:
    name: str
    xpath: str
    type: ColumnType = "string"
    format: Optional[str] = None
    default: Optional[Any] = None
    required: bool = False

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "ColumnConfig":
        name = str(data.get("name", "")).strip()
        if not name:
            raise ValueError("Column name cannot be empty")
        xpath = str(data.get("xpath", "")).strip()
        if not xpath:
            raise ValueError(f"Column '{name}' is missing an XPath")
        return cls(
            name=name,
            xpath=xpath,
            type=str(data.get("type", "string")),
            format=data.get("format"),
            default=data.get("default"),
            required=bool(data.get("required", False)),
        )


@dataclass
class MappingModel:
    sheetName: str
    rowMode: RowMode
    namespace: NamespaceConfig
    uniqueKey: Optional[str]
    attachment: AttachmentConfig
    columns: List[ColumnConfig]

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "MappingModel":
        sheet_name = str(data.get("sheetName", "Data"))
        row_mode = RowMode.from_dict(data.get("rowMode", {}))
        namespace = NamespaceConfig.from_dict(data.get("namespace", {}))
        attachment = AttachmentConfig.from_dict(data.get("attachment", {}))
        columns = [ColumnConfig.from_dict(item) for item in data.get("columns", [])]
        if not columns:
            raise ValueError("Mapping must define at least one column")
        names = [col.name for col in columns]
        if len(names) != len(set(names)):
            raise ValueError("Duplicate column names are not allowed")
        unique_key = data.get("uniqueKey") or None
        return cls(
            sheetName=sheet_name,
            rowMode=row_mode,
            namespace=namespace,
            uniqueKey=unique_key,
            attachment=attachment,
            columns=columns,
        )

    def namespace_map(self) -> Dict[str, str]:
        return self.namespace.to_namespace_map()

    def column_names(self) -> List[str]:
        names = [col.name for col in self.columns]
        if self.attachment.enabled:
            names.append(self.attachment.linkColumnName)
        return names


def load_mapping(path: Path) -> MappingModel:
    data = json.loads(path.read_text(encoding="utf-8"))
    return MappingModel.from_dict(data)


__all__ = [
    "AttachmentConfig",
    "ColumnConfig",
    "MappingModel",
    "NamespaceConfig",
    "RowMode",
    "load_mapping",
]
