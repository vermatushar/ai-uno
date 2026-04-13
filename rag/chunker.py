"""5-stage chunking pipeline: structure first, semantics within structure."""

import re
from dataclasses import dataclass

from rag.parser import ParsedEmail


@dataclass
class ZoneSegments:
    greeting: str
    content: str
    closing: str


@dataclass
class Chunk:
    chunk_id: str
    email_id: str
    chunk_text: str
    parent_text: str
    metadata: dict
    chunk_type: str


GREETING_PATTERNS = re.compile(
    r"^(hi|hello|hey|dear|good\s+(morning|afternoon|evening))\b",
    re.IGNORECASE,
)

CLOSING_PATTERNS = re.compile(
    r"^(best(\s+regards)?|regards|sincerely|thanks|thank\s+you|cheers|warm\s+regards|kind\s+regards)",
    re.IGNORECASE,
)

SIGNATURE_SEPARATOR = re.compile(r"^--\s*$")

FOOTER_PATTERNS = re.compile(
    r"(confidential|disclaimer|intended\s+solely|sent\s+from\s+(my\s+)?(iphone|android|mobile)|"
    r"this\s+email\s+(and\s+any|is\s+confidential)|if\s+you\s+are\s+not\s+the\s+intended)",
    re.IGNORECASE,
)


def segment_zones(body: str) -> ZoneSegments:
    lines = body.strip().split("\n")
    if not lines:
        return ZoneSegments(greeting="", content="", closing="")

    greeting = ""
    content_start = 0
    closing = ""
    content_end = len(lines)

    for i, line in enumerate(lines[:2]):
        stripped = line.strip()
        if stripped and GREETING_PATTERNS.match(stripped):
            greeting = stripped
            content_start = i + 1
            if content_start < len(lines) and lines[content_start].strip() == "":
                content_start += 1
            break

    for i in range(len(lines) - 1, max(content_start - 1, 0), -1):
        if SIGNATURE_SEPARATOR.match(lines[i].strip()):
            content_end = i
            break

    footer_start = content_end
    for i in range(footer_start - 1, max(content_start - 1, 0), -1):
        if FOOTER_PATTERNS.search(lines[i]):
            content_end = min(content_end, i)

    scan_start = max(content_start, content_end - 5)
    for i in range(content_end - 1, scan_start - 1, -1):
        stripped = lines[i].strip()
        if stripped and CLOSING_PATTERNS.match(stripped):
            closing_lines = [l.strip() for l in lines[i:content_end] if l.strip()]
            closing = "\n".join(closing_lines)
            content_end = i
            break

    content_lines = lines[content_start:content_end]
    content = "\n".join(content_lines).strip()

    return ZoneSegments(greeting=greeting, content=content, closing=closing)
