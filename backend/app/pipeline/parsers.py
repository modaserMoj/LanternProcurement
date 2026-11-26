"""Parser registry: every format becomes the same shape — a list of segments with locators.

Add a format by registering one function; nothing downstream changes.
"""
from __future__ import annotations

import email
import email.policy
import io
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable


@dataclass
class ParsedSegment:
    text: str
    locator: dict


@dataclass
class ParsedDocument:
    segments: list[ParsedSegment]
    meta: dict = field(default_factory=dict)  # e.g. {"tabular": True, "headers": [...], "rows": [...]}


PARSERS: dict[str, Callable[[bytes, str], ParsedDocument]] = {}


def register(*exts):
    def deco(fn):
        for e in exts:
            PARSERS[e] = fn
        return fn
    return deco


def supported_extensions() -> list[str]:
    return sorted(PARSERS)


def parse(data: bytes, filename: str) -> ParsedDocument:
    ext = Path(filename).suffix.lower().lstrip(".")
    fn = PARSERS.get(ext)
    if not fn:
        raise ValueError(f"Unsupported file type .{ext}. Supported: {', '.join(supported_extensions())}")
    return fn(data, filename)


def _decode(data: bytes) -> str:
    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


@register("txt", "md", "markdown", "text", "log")
def parse_text(data: bytes, filename: str) -> ParsedDocument:
    lines = _decode(data).splitlines()
    segs = [ParsedSegment(l.strip(), {"line": i + 1}) for i, l in enumerate(lines) if l.strip()]
    return ParsedDocument(segs)


def _tabular(rows: list[list[str]], sheet: str | None) -> ParsedDocument:
    rows = [[("" if c is None else str(c)).strip() for c in r] for r in rows]
    rows = [r for r in rows if any(r)]
    if not rows:
        return ParsedDocument([], {"tabular": True, "headers": [], "rows": []})
    headers = [h or f"col{i+1}" for i, h in enumerate(rows[0])]
    out_rows, segs = [], []
    for i, r in enumerate(rows[1:], start=2):
        rec = {headers[j]: (r[j] if j < len(r) else "") for j in range(len(headers))}
        out_rows.append(rec)
        text = " | ".join(f"{k}: {v}" for k, v in rec.items() if v)
        loc = {"row": i}
        if sheet:
            loc["sheet"] = sheet
        segs.append(ParsedSegment(text, loc))
    return ParsedDocument(segs, {"tabular": True, "headers": headers, "rows": out_rows, "sheet": sheet})


@register("csv", "tsv")
def parse_csv(data: bytes, filename: str) -> ParsedDocument:
    import csv
    text = _decode(data)
    delim = "\t" if filename.lower().endswith(".tsv") else ","
    rows = list(csv.reader(io.StringIO(text), delimiter=delim))
    return _tabular(rows, None)


@register("xlsx", "xlsm")
def parse_xlsx(data: bytes, filename: str) -> ParsedDocument:
    import openpyxl
    wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    # Use the largest sheet as the primary table; other sheets become plain segments.
    best, best_rows = None, []
    extra: list[ParsedSegment] = []
    for ws in wb.worksheets:
        rows = [list(r) for r in ws.iter_rows(values_only=True)]
        if len(rows) > len(best_rows):
            if best is not None:
                extra += _tabular(best_rows, best).segments
            best, best_rows = ws.title, rows
        else:
            extra += _tabular(rows, ws.title).segments
    doc = _tabular(best_rows, best)
    doc.segments += extra
    return doc


@register("pdf")
def parse_pdf(data: bytes, filename: str) -> ParsedDocument:
    import fitz  # PyMuPDF
    segs = []
    with fitz.open(stream=data, filetype="pdf") as pdf:
        for pno, page in enumerate(pdf, start=1):
            for bi, block in enumerate(page.get_text("blocks")):
                txt = " ".join(block[4].split())
                if txt:
                    segs.append(ParsedSegment(txt, {"page": pno, "block": bi + 1}))
    return ParsedDocument(segs)


@register("docx")
def parse_docx(data: bytes, filename: str) -> ParsedDocument:
    import docx
    d = docx.Document(io.BytesIO(data))
    segs, heading = [], ""
    for i, p in enumerate(d.paragraphs, start=1):
        t = p.text.strip()
        if not t:
            continue
        if p.style is not None and p.style.name.lower().startswith("heading"):
            heading = t
        segs.append(ParsedSegment(t, {"paragraph": i, "heading": heading}))
    for ti, table in enumerate(d.tables, start=1):
        for ri, row in enumerate(table.rows, start=1):
            t = " | ".join(c.text.strip() for c in row.cells if c.text.strip())
            if t:
                segs.append(ParsedSegment(t, {"table": ti, "row": ri}))
    return ParsedDocument(segs)


def _email_segments(sender: str, date: str, subject: str, body: str) -> ParsedDocument:
    segs = [ParsedSegment(f"From: {sender} | Date: {date} | Subject: {subject}", {"header": True, "sender": sender, "date": date})]
    for i, para in enumerate([p.strip() for p in body.split("\n\n") if p.strip()], start=1):
        segs.append(ParsedSegment(" ".join(para.split()), {"sender": sender, "date": date, "paragraph": i}))
    return ParsedDocument(segs, {"email": {"from": sender, "date": date, "subject": subject}})


@register("eml")
def parse_eml(data: bytes, filename: str) -> ParsedDocument:
    msg = email.message_from_bytes(data, policy=email.policy.default)
    body = msg.get_body(preferencelist=("plain", "html"))
    text = body.get_content() if body else ""
    return _email_segments(str(msg.get("from", "")), str(msg.get("date", "")), str(msg.get("subject", "")), text)


@register("msg")
def parse_msg(data: bytes, filename: str) -> ParsedDocument:
    import extract_msg
    m = extract_msg.openMsg(io.BytesIO(data))
    return _email_segments(m.sender or "", str(m.date or ""), m.subject or "", m.body or "")
