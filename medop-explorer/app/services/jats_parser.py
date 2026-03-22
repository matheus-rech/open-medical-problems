"""Parse PMC JATS XML into structured sections with plain text content.

Maps JATS ``<sec sec-type="...">`` attributes to the ``section_type_enum``
values defined in the schema: abstract, introduction, methods, results,
discussion, limitations, conclusion, other.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from lxml import etree


# Map JATS sec-type values to our enum
_SEC_TYPE_MAP: dict[str, str] = {
    "intro": "introduction",
    "introduction": "introduction",
    "background": "introduction",
    "methods": "methods",
    "materials": "methods",
    "materials|methods": "methods",
    "results": "results",
    "findings": "results",
    "discussion": "discussion",
    "conclusions": "conclusion",
    "conclusion": "conclusion",
    "limitations": "limitations",
    "supplementary-material": "other",
}


@dataclass
class ParsedSection:
    section_type: str  # maps to section_type_enum
    heading: str | None
    text_content: str


class JATSParser:
    """Parse JATS/NLM XML into a list of ``ParsedSection``."""

    @staticmethod
    def parse_sections(xml_str: str) -> list[ParsedSection]:
        """Parse JATS XML and return structured sections."""
        try:
            root = etree.fromstring(xml_str.encode("utf-8") if isinstance(xml_str, str) else xml_str)
        except etree.XMLSyntaxError:
            return []

        sections: list[ParsedSection] = []

        # Extract abstract
        for abstract_el in root.findall(".//{http://jats.nlm.nih.gov}abstract") + root.findall(".//abstract"):
            text = _extract_text(abstract_el)
            if text.strip():
                sections.append(ParsedSection(
                    section_type="abstract",
                    heading="Abstract",
                    text_content=text.strip(),
                ))

        # Extract body sections
        for body in root.findall(".//{http://jats.nlm.nih.gov}body") + root.findall(".//body"):
            sections.extend(_parse_body_sections(body))

        return sections


def _parse_body_sections(body_el: Any) -> list[ParsedSection]:
    """Walk top-level <sec> elements in <body>."""
    sections: list[ParsedSection] = []

    for sec in body_el.findall("sec"):
        sections.extend(_parse_sec(sec))

    # Also handle namespaced
    ns = "{http://jats.nlm.nih.gov}"
    for sec in body_el.findall(f"{ns}sec"):
        sections.extend(_parse_sec(sec))

    # If no sections found, treat the entire body as one section
    if not sections:
        text = _extract_text(body_el)
        if text.strip():
            sections.append(ParsedSection(
                section_type="other",
                heading=None,
                text_content=text.strip(),
            ))

    return sections


def _parse_sec(sec_el: Any) -> list[ParsedSection]:
    """Parse a single <sec> element, potentially with nested sub-sections."""
    sec_type_attr = sec_el.get("sec-type", "").lower().strip()

    # Get heading
    heading = None
    title_el = sec_el.find("title")
    if title_el is None:
        ns = "{http://jats.nlm.nih.gov}"
        title_el = sec_el.find(f"{ns}title")
    if title_el is not None:
        heading = _extract_text(title_el).strip() or None

    # Determine section type from sec-type attribute or heading heuristic
    section_type = _resolve_section_type(sec_type_attr, heading)

    # Extract text from this section (excluding nested <sec> elements)
    text = _extract_text_excluding_subsections(sec_el)

    results: list[ParsedSection] = []
    if text.strip():
        results.append(ParsedSection(
            section_type=section_type,
            heading=heading,
            text_content=text.strip(),
        ))

    # Recurse into nested <sec>
    for child_sec in sec_el.findall("sec"):
        results.extend(_parse_sec(child_sec))
    ns = "{http://jats.nlm.nih.gov}"
    for child_sec in sec_el.findall(f"{ns}sec"):
        results.extend(_parse_sec(child_sec))

    return results


def _resolve_section_type(sec_type_attr: str, heading: str | None) -> str:
    """Map JATS sec-type or heading text to our section_type_enum."""
    if sec_type_attr and sec_type_attr in _SEC_TYPE_MAP:
        return _SEC_TYPE_MAP[sec_type_attr]

    if heading:
        h_lower = heading.lower()
        for keyword, stype in [
            ("introduction", "introduction"),
            ("background", "introduction"),
            ("method", "methods"),
            ("material", "methods"),
            ("result", "results"),
            ("finding", "results"),
            ("discussion", "discussion"),
            ("limitation", "limitations"),
            ("conclusion", "conclusion"),
        ]:
            if keyword in h_lower:
                return stype

    return "other"


def _extract_text(el: Any) -> str:
    """Recursively extract plain text from an element (handles inline markup)."""
    if el is None:
        return ""
    parts: list[str] = []
    if el.text:
        parts.append(el.text)
    for child in el:
        tag = etree.QName(child.tag).localname if isinstance(child.tag, str) else ""
        # Skip figures, tables, and their labels
        if tag in ("fig", "table-wrap", "graphic", "inline-graphic"):
            pass
        else:
            parts.append(_extract_text(child))
        if child.tail:
            parts.append(child.tail)
    return "".join(parts)


def _extract_text_excluding_subsections(el: Any) -> str:
    """Extract text from element but skip nested <sec> children."""
    if el is None:
        return ""
    parts: list[str] = []
    if el.text:
        parts.append(el.text)
    for child in el:
        tag = etree.QName(child.tag).localname if isinstance(child.tag, str) else ""
        if tag == "sec":
            # Skip nested sections (they'll be processed separately)
            if child.tail:
                parts.append(child.tail)
        elif tag in ("fig", "table-wrap", "graphic", "inline-graphic"):
            if child.tail:
                parts.append(child.tail)
        elif tag == "title":
            # Skip the section's own title (stored in heading)
            if child.tail:
                parts.append(child.tail)
        else:
            parts.append(_extract_text(child))
            if child.tail:
                parts.append(child.tail)
    return "".join(parts)
