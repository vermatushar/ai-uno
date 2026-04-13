"""Email parsing with 3-level cascade and malformed handling."""

import re
import email
from email import policy
from dataclasses import dataclass

import ftfy
import chardet

from rag.config import STUB_TOKEN_THRESHOLD


@dataclass
class ParsedEmail:
    email_id: str
    from_addr: str
    to_addr: str
    subject: str
    date: str
    body: str
    is_malformed: bool
    is_stub: bool
    parse_method: str  # "standard" | "regex" | "raw"


def _fix_encoding(text: str) -> tuple[str, bool]:
    """Fix garbled encoding using ftfy, fall back to chardet.

    Returns (fixed_text, was_garbled) where was_garbled is True if encoding
    correction was applied.
    """
    fixed = ftfy.fix_text(text)
    if fixed != text:
        return fixed, True
    try:
        raw = text.encode("latin-1")
        detected = chardet.detect(raw)
        if detected["encoding"] and detected["encoding"].lower() != "ascii":
            return raw.decode(detected["encoding"], errors="replace"), True
    except (UnicodeDecodeError, UnicodeEncodeError):
        pass
    return text, False


def _extract_first_header(text: str, header_name: str) -> str:
    """Extract first occurrence of a header via regex."""
    pattern = rf"^{header_name}:\s*(.+)$"
    match = re.search(pattern, text, re.MULTILINE | re.IGNORECASE)
    return match.group(1).strip() if match else ""


def _parse_standard(text: str) -> dict | None:
    """Parse email using Python's email.parser (RFC 2822)."""
    try:
        msg = email.message_from_string(text, policy=policy.default)
        from_addr = msg.get("From", "")
        to_addr = msg.get("To", "")
        subject = msg.get("Subject", "")
        date = msg.get("Date", "")

        if msg.is_multipart():
            body = ""
            for part in msg.walk():
                if part.get_content_type() == "text/plain":
                    body += part.get_content()
        else:
            body = msg.get_content()

        if isinstance(body, bytes):
            body = body.decode("utf-8", errors="replace")

        # Require at least from_addr for standard parse to be considered successful.
        # Some emails have non-standard header ordering (Subject first, then blank
        # line, then From/To inside body) — let regex fallback handle those.
        if from_addr and (to_addr or subject):
            return {
                "from_addr": from_addr,
                "to_addr": to_addr,
                "subject": subject,
                "date": date,
                "body": body.strip(),
                "parse_method": "standard",
            }
    except Exception:
        pass
    return None


def _parse_regex(text: str) -> dict | None:
    """Fallback: extract headers via regex."""
    from_addr = _extract_first_header(text, "From")
    to_addr = _extract_first_header(text, "To")
    subject = _extract_first_header(text, "Subject")
    date = _extract_first_header(text, "Date")

    if not (from_addr or to_addr):
        return None

    # Extract body: skip all header-like lines and blank separators at the top
    header_pattern = re.compile(r"^(From|To|Subject|Date|Cc|Bcc|Reply-To|Content-Type|MIME-Version)\s*:", re.IGNORECASE)
    lines = text.split("\n")
    body_start = 0
    for i, line in enumerate(lines):
        stripped = line.strip()
        if stripped == "" or header_pattern.match(stripped):
            body_start = i + 1
        else:
            break
    body = "\n".join(lines[body_start:]).strip()

    return {
        "from_addr": from_addr,
        "to_addr": to_addr,
        "subject": subject,
        "date": date,
        "body": body,
        "parse_method": "regex",
    }


def _parse_raw(text: str) -> dict:
    """Last resort: treat entire text as body."""
    return {
        "from_addr": "",
        "to_addr": "",
        "subject": "",
        "date": "",
        "body": text.strip(),
        "parse_method": "raw",
    }


def parse_email(text: str, email_id: str) -> ParsedEmail:
    """Parse an email string with 3-level cascade."""
    text, was_garbled = _fix_encoding(text)

    result = _parse_standard(text)
    if result is None:
        result = _parse_regex(text)
    if result is None:
        result = _parse_raw(text)

    is_malformed = (
        was_garbled
        or result["parse_method"] == "raw"
        or not result["subject"]
        or not result["from_addr"]
    )

    subject = result["subject"] if result["subject"] else "[No Subject]"

    body_tokens = result["body"].split()
    is_stub = len(body_tokens) < STUB_TOKEN_THRESHOLD

    return ParsedEmail(
        email_id=email_id,
        from_addr=result["from_addr"],
        to_addr=result["to_addr"],
        subject=subject,
        date=result["date"],
        body=result["body"],
        is_malformed=is_malformed,
        is_stub=is_stub,
        parse_method=result["parse_method"],
    )


def load_emails(emails_dir: str) -> list[ParsedEmail]:
    """Load all email files from a directory."""
    import os

    emails = []
    for filename in sorted(os.listdir(emails_dir)):
        filepath = os.path.join(emails_dir, filename)
        if os.path.isfile(filepath):
            with open(filepath, "r", errors="replace") as f:
                text = f.read()
            email_id = os.path.splitext(filename)[0]
            emails.append(parse_email(text, email_id))
    return emails
