"""Compatibility helpers for XML parsing with optional lxml dependency."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

try:  # pragma: no cover - executed when lxml is available
    from lxml import etree as _etree

    HAS_LXML = True
except Exception:  # pragma: no cover - executed during tests without lxml
    import xml.etree.ElementTree as _etree  # type: ignore

    HAS_LXML = False

ElementType = Any


def parse_xml(path: Path) -> ElementType:
    """Parse *path* and return the document root element."""

    if HAS_LXML:
        parser = _etree.XMLParser(remove_blank_text=True, recover=True)
        tree = _etree.parse(str(path), parser)
        return tree.getroot()
    tree = _etree.parse(str(path))
    return tree.getroot()


def new_element(tag: str) -> ElementType:
    return _etree.Element(tag)


def sub_element(parent: ElementType, tag: str) -> ElementType:
    return _etree.SubElement(parent, tag)


def evaluate_xpath(
    node: ElementType,
    expression: str,
    namespaces: Dict[str, str],
    root: Optional[ElementType] = None,
) -> List[Any]:
    if not expression:
        return []
    if HAS_LXML:
        return node.xpath(expression, namespaces=namespaces)
    if root is None:
        root = node
    results: List[Any] = []
    for part in _split_union(expression):
        results.extend(_evaluate_elementtree(node, part.strip(), namespaces, root))
    return results


def _split_union(expression: str) -> List[str]:
    parts: List[str] = []
    current = []
    depth = 0
    for char in expression:
        if char == "|" and depth == 0:
            parts.append("".join(current).strip())
            current = []
            continue
        if char in {'"', "'"}:
            depth ^= 1
        current.append(char)
    if current:
        parts.append("".join(current).strip())
    return [part for part in parts if part]


def _evaluate_elementtree(
    node: ElementType,
    expression: str,
    namespaces: Dict[str, str],
    root: ElementType,
) -> List[Any]:
    if not expression:
        return [node]
    tokens = _tokenize(expression)
    if expression.startswith("/"):
        current_nodes: List[ElementType] = [root]
        if tokens and _matches(root, tokens[0], namespaces):
            tokens = tokens[1:]
    else:
        current_nodes = [node]
    descendant = False
    for token in tokens:
        if token == ".":
            descendant = False
            continue
        if token == "//":
            descendant = True
            continue
        if token.startswith("@"):
            attr = token[1:]
            values = []
            for item in current_nodes:
                if attr in getattr(item, "attrib", {}):
                    values.append(item.attrib[attr])
            return values
        if token == "":
            continue
        path = (".//" if descendant else "./") + token
        descendant = False
        next_nodes: List[ElementType] = []
        for item in current_nodes:
            next_nodes.extend(item.findall(path, namespaces))
        current_nodes = next_nodes
    return current_nodes


def _tokenize(path: str) -> List[str]:
    tokens: List[str] = []
    i = 0
    while i < len(path):
        if path.startswith("//", i):
            tokens.append("//")
            i += 2
            continue
        if path[i] == "/":
            i += 1
            continue
        j = i
        while j < len(path) and path[j] not in {"/"}:
            if path.startswith("//", j):
                break
            j += 1
        tokens.append(path[i:j])
        i = j
    return [token for token in tokens if token]


def _matches(node: ElementType, token: str, namespaces: Dict[str, str]) -> bool:
    tag = getattr(node, "tag", "")
    if "}" in tag:
        uri, local = tag[1:].split("}", 1)
    else:
        uri, local = "", tag
    if ":" in token:
        prefix, name = token.split(":", 1)
        ns_uri = namespaces.get(prefix, "")
        return ns_uri == uri and name == local
    return local == token


__all__ = [
    "HAS_LXML",
    "ElementType",
    "evaluate_xpath",
    "new_element",
    "parse_xml",
    "sub_element",
]
