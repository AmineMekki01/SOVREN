import base64
import csv
import io
import logging
import re
from typing import Any

import pymupdf
import pymupdf4llm

from app.domains.chat.services.vlm_client import VLMError, describe_image

logger = logging.getLogger(__name__)

MAX_ROWS = 1000
MAX_ROWS_PER_BATCH = 50
MAX_COLUMNS = 50
MAX_VLM_CALLS_PER_DOCUMENT = 20

_IMG_DATA_URI_RE = re.compile(r"!\[[^\]]*\]\(data:image/([a-zA-Z0-9.+-]+);base64,([A-Za-z0-9+/=]+)\)")


async def parse_upload(content: bytes, content_type: str | None, filename: str) -> str:
    """
    Extract plain text from uploaded files (PDF, DOCX, TXT, CSV, XLSX, images).

    Args:
        content: File content as bytes
        content_type: MIME type of the file
        filename: Name of the file

    Returns:
        Extracted text content
    """
    ct = (content_type or "").lower()
    fn = (filename or "").lower()

    if "pdf" in ct or fn.endswith(".pdf"):
        return await _parse_pdf(content)
    if ct.startswith("image/") or fn.endswith((".jpg", ".jpeg", ".png", ".webp")):
        image_mime = ct if ct.startswith("image/") else _guess_image_mime(fn)
        return await _parse_image(content, image_mime)
    if "word" in ct or fn.endswith(".docx") or fn.endswith(".doc"):
        return _parse_docx(content)
    if "csv" in ct or fn.endswith(".csv"):
        return _parse_csv(content)
    if "spreadsheet" in ct or "xlsx" in ct or fn.endswith(".xlsx") or fn.endswith(".xls"):
        return _parse_xlsx(content)
    if ct.startswith("text/") or fn.endswith(".txt") or fn.endswith(".md"):
        return content.decode("utf-8", errors="replace")

    try:
        return _parse_docx(content)
    except Exception:
        return content.decode("utf-8", errors="replace")


async def parse_upload_with_metadata(
    content: bytes, content_type: str | None, filename: str
) -> tuple[str, dict[str, Any]]:
    """
    Extract text and return metadata about the parsed file for RAG payload enrichment.

    Returns:
        Tuple of (text, metadata_dict) where metadata_dict may contain:
        - file_type: str (e.g. "pdf", "csv", "xlsx", "docx", "txt", "image")
        - file_name: str
        - sheet_name: str (XLSX only)
        - row_range: str (CSV/XLSX only, e.g. "1-50")
    """
    ct = (content_type or "").lower()
    fn = (filename or "").lower()
    file_type = _detect_file_type(ct, fn)
    text = await parse_upload(content, content_type, filename)
    meta: dict[str, Any] = {"file_type": file_type, "file_name": filename or ""}
    return text, meta


async def _parse_pdf(content: bytes) -> str:
    """
    Extract text from a PDF file. Uses pymupdf4llm to extract text from PDF files.
    """
    try:
        doc = pymupdf.open(stream=content, filetype="pdf")
    except Exception as exc:
        logger.warning("PDF open failed: %s", exc)
        return content.decode("utf-8", errors="replace")

    try:
        chunks = pymupdf4llm.to_markdown(doc, page_chunks=True, embed_images=True, use_ocr=False)
    except Exception as exc:
        logger.warning("PDF parse failed: %s", exc)
        doc.close()
        return content.decode("utf-8", errors="replace")

    calls_used = 0
    truncated = False
    page_texts = []

    for i, chunk in enumerate(chunks):
        text = chunk["text"]
        if len(text.strip()) < 20:
            if calls_used >= MAX_VLM_CALLS_PER_DOCUMENT:
                truncated = True
                page_texts.append(text)
                continue
            calls_used += 1
            pix = doc[i].get_pixmap()
            png_bytes = pix.tobytes("png")
            try:
                page_texts.append(await describe_image(png_bytes))
            except VLMError as exc:
                logger.warning("VLM description failed for page %d: %s", i + 1, exc)
                page_texts.append(f"[Page {i + 1} could not be described: VLM service error]")
        else:
            new_text, calls_used, page_truncated = await _describe_embedded_images(text, calls_used)
            truncated = truncated or page_truncated
            page_texts.append(new_text)

    doc.close()

    combined = "\n\n".join(page_texts)
    if truncated:
        combined += "\n\nSome images in this document could not be described (description limit reached)."
    return combined


async def _describe_embedded_images(text: str, calls_used: int) -> tuple[str, int, bool]:
    """Replaces every embedded-image data URI in text with a VLM description,
    in place. Returns (new_text, updated_calls_used, hit_limit)."""
    matches = list(_IMG_DATA_URI_RE.finditer(text))
    if not matches:
        return text, calls_used, False

    parts = []
    last_end = 0
    truncated = False
    for m in matches:
        parts.append(text[last_end:m.start()])
        if calls_used >= MAX_VLM_CALLS_PER_DOCUMENT:
            truncated = True
        else:
            calls_used += 1
            mime_type = f"image/{m.group(1)}"
            image_bytes = base64.b64decode(m.group(2))
            try:
                description = await describe_image(image_bytes, mime_type=mime_type)
                parts.append(f"[Image: {description}]")
            except VLMError as exc:
                logger.warning("VLM description failed: %s", exc)
                parts.append("[Image could not be described: VLM service error]")
        last_end = m.end()
    parts.append(text[last_end:])
    return "".join(parts), calls_used, truncated


def _guess_image_mime(fn: str) -> str:
    """Guess image MIME type from filename extension."""
    if fn.endswith(".png"):
        return "image/png"
    if fn.endswith(".webp"):
        return "image/webp"
    return "image/jpeg"


async def _parse_image(content: bytes, mime_type: str) -> str:
    """Extract a detailed description of a standalone image via the VLM --
    there's no local-extraction option for a photo, so this always calls out."""
    try:
        return await describe_image(content, mime_type=mime_type)
    except VLMError as exc:
        logger.warning("VLM description failed for image upload: %s", exc)
        return "[Image could not be described: VLM service error]"


def _parse_docx(content: bytes) -> str:
    """
    Extract text from a DOCX file.

    Args:
        content: DOCX file content as bytes

    Returns:
        Extracted text content

    Raises:
        Exception: If DOCX parsing fails
    """
    try:
        from docx import Document

        doc = Document(io.BytesIO(content))
        paragraphs = [p.text for p in doc.paragraphs if p.text.strip()]
        return "\n\n".join(paragraphs)
    except Exception as exc:
        logger.warning("DOCX parse failed: %s", exc)
        raise


def _detect_file_type(ct: str, fn: str) -> str:
    if "pdf" in ct or fn.endswith(".pdf"):
        return "pdf"
    if ct.startswith("image/") or fn.endswith((".jpg", ".jpeg", ".png", ".webp")):
        return "image"
    if "word" in ct or fn.endswith(".docx") or fn.endswith(".doc"):
        return "docx"
    if "csv" in ct or fn.endswith(".csv"):
        return "csv"
    if "spreadsheet" in ct or "xlsx" in ct or fn.endswith(".xlsx") or fn.endswith(".xls"):
        return "xlsx"
    if ct.startswith("text/") or fn.endswith(".txt") or fn.endswith(".md"):
        return "txt"
    return "unknown"


def _parse_csv(content: bytes) -> str:
    """Parse CSV into self-describing key-value text batches with headers."""
    text = content.decode("utf-8-sig", errors="replace")
    reader = csv.reader(text.splitlines())
    rows = list(reader)
    if not rows:
        return ""
    headers = [h.strip() for h in rows[0]]
    data_rows = rows[1:]
    return _format_tabular(headers, data_rows)


def _parse_xlsx(content: bytes) -> str:
    """Parse XLSX into self-describing key-value text batches with headers per sheet."""
    from openpyxl import load_workbook

    wb = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    parts = []
    for ws in wb.worksheets:
        rows = list(ws.iter_rows(values_only=True))
        if not rows:
            continue
        headers = [str(h).strip() if h is not None else "" for h in rows[0]]
        data_rows = []
        for row in rows[1:]:
            data_rows.append([str(c) if c is not None else "" for c in row])
        parts.append(_format_tabular(headers, data_rows, sheet_name=ws.title))
    wb.close()
    return "\n\n".join(parts)


def _format_tabular(
    headers: list[str],
    data_rows: list[list[str]],
    sheet_name: str | None = None,
) -> str:
    """Convert tabular data into header-prefixed batches of key-value rows."""
    ncols = min(len(headers), MAX_COLUMNS)
    headers = headers[:ncols]

    truncated = data_rows[:MAX_ROWS]
    if len(data_rows) > MAX_ROWS:
        logger.warning("Table has %d rows, truncating to %d", len(data_rows), MAX_ROWS)

    prefix = f"--- Sheet: {sheet_name} ---\n" if sheet_name else ""
    header_line = f"Headers: {', '.join(headers)}"

    batches = []
    for i in range(0, len(truncated), MAX_ROWS_PER_BATCH):
        batch = truncated[i : i + MAX_ROWS_PER_BATCH]
        lines = [header_line]
        for j, row in enumerate(batch):
            vals = row[:ncols]
            pairs = [
                f"{headers[k]}={vals[k]}"
                for k in range(min(len(vals), ncols))
                if vals[k]
            ]
            if pairs:
                lines.append(f"Row {i + j + 1}: {', '.join(pairs)}")
        batches.append("\n".join(lines))

    return prefix + "\n\n".join(batches)
