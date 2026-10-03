import asyncio
import base64
import csv
import io
import logging
import re
import zipfile
from typing import Any

import pymupdf
import pymupdf4llm
from fastapi import HTTPException, UploadFile, status

from app.domains.chat.services.vlm_client import VLMError, describe_image
from app.domains.knowledge.services.rag import MAX_CHUNK_TOKENS, _get_tokenizer

logger = logging.getLogger(__name__)

MAX_ROWS = 1000
MAX_ROWS_PER_BATCH = 50
MAX_COLUMNS = 50
MAX_VLM_CALLS_PER_DOCUMENT = 20
MAX_WORKSHEETS = 10
MAX_SHEET_ROWS = 50_000
MAX_PDF_PAGES = 400
MAX_EXPANDED_BYTES = 512 * 1024 * 1024
MAX_EXPANDED_MEMBERS = 20_000
MAX_EXTRACTED_CHARS = 2_000_000

_IMG_DATA_URI_RE = re.compile(r"!\[[^\]]*\]\(data:image/([a-zA-Z0-9.+-]+);base64,([A-Za-z0-9+/=]+)\)")

_tabular_tokenizer = _get_tokenizer()


_UPLOAD_CHUNK_BYTES = 1024 * 1024


async def read_capped(file: UploadFile, max_bytes: int) -> bytes:
    """Read an upload, refusing it the moment it crosses max_bytes instead of
    after the whole thing is already in memory.

    This bounds memory only. Starlette parses the multipart body -- spooling it
    to a temp file -- before the handler runs, so an oversized POST has already
    cost disk and bandwidth by the time this sees its first chunk; the request
    body limit at the reverse proxy is what bounds those.
    """
    chunks: list[bytes] = []
    total = 0
    while chunk := await file.read(_UPLOAD_CHUNK_BYTES):
        total += len(chunk)
        if total > max_bytes:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail=f"File exceeds {max_bytes // (1024 * 1024)} MB limit",
            )
        chunks.append(chunk)
    return b"".join(chunks)


def _token_length(text: str) -> int:
    """Count tokens using the same tokenizer RAG ingestion uses, so tabular
    batch sizing is measured the same way as everything else that gets
    embedded (MAX_CHUNK_TOKENS) -- no chars-per-token guessing."""
    return len(_tabular_tokenizer.encode(text, disallowed_special=()))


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
        return _cap_extracted(await _parse_pdf(content))
    if ct.startswith("image/") or fn.endswith((".jpg", ".jpeg", ".png", ".webp")):
        image_mime = ct if ct.startswith("image/") else _guess_image_mime(fn)
        return await _parse_image(content, image_mime)
    if "word" in ct or fn.endswith(".docx") or fn.endswith(".doc"):
        return _cap_extracted(await asyncio.to_thread(_parse_docx, content))
    if "presentation" in ct or fn.endswith(".pptx"):
        return _cap_extracted(await asyncio.to_thread(_parse_pptx, content))
    if "csv" in ct or fn.endswith(".csv"):
        return _cap_extracted(await asyncio.to_thread(_parse_csv, content))
    if "spreadsheet" in ct or "xlsx" in ct or fn.endswith(".xlsx") or fn.endswith(".xls"):
        return _cap_extracted(await asyncio.to_thread(_parse_xlsx, content))
    if ct.startswith("text/") or fn.endswith(".txt") or fn.endswith(".md"):
        return content.decode("utf-8", errors="replace")

    if _looks_like_text(content):
        return content.decode("utf-8", errors="replace")
    raise HTTPException(
        status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
        detail=f"Unsupported file type: {filename or content_type or 'unknown'}",
    )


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


def _cap_extracted(text: str) -> str:
    """Bound extracted text so a hostile or degenerate document cannot push an
    unbounded blob into a message or an embedding batch."""
    if len(text) <= MAX_EXTRACTED_CHARS:
        return text
    logger.warning("Extracted text truncated at %d chars", MAX_EXTRACTED_CHARS)
    return text[:MAX_EXTRACTED_CHARS] + "\n\n[Content truncated: extraction limit reached]"


def _check_archive_budget(content: bytes) -> None:
    """Reject zip containers whose expanded contents exceed the expansion
    ceiling before any member is decompressed (DOCX, PPTX and XLSX are all
    zip files, so a small upload can expand arbitrarily)."""
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as zf:
            infos = zf.infolist()
            if len(infos) > MAX_EXPANDED_MEMBERS:
                raise HTTPException(
                    status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                    detail="Archive contains too many entries",
                )
            if sum(i.file_size for i in infos) > MAX_EXPANDED_BYTES:
                raise HTTPException(
                    status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                    detail="Archive contents exceed the expansion limit",
                )
    except zipfile.BadZipFile:
        pass


def _pdf_page_png(doc, index: int) -> bytes:
    """Render one PDF page to PNG; kept sync so callers can offload it."""
    return doc[index].get_pixmap().tobytes("png")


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
        pages = list(range(min(doc.page_count, MAX_PDF_PAGES)))
        if doc.page_count > MAX_PDF_PAGES:
            logger.warning(
                "PDF has %d pages, extracting the first %d", doc.page_count, MAX_PDF_PAGES
            )
        chunks = await asyncio.to_thread(
            lambda: pymupdf4llm.to_markdown(
                doc, pages=pages, page_chunks=True, embed_images=True, use_ocr=False
            )
        )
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
            png_bytes = await asyncio.to_thread(_pdf_page_png, doc, i)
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
    Extract text from a DOCX file, including tables.

    Args:
        content: DOCX file content as bytes

    Returns:
        Extracted text content

    Raises:
        Exception: If DOCX parsing fails
    """
    try:
        from docx import Document
        from docx.table import Table
        from docx.text.paragraph import Paragraph

        _check_archive_budget(content)
        doc = Document(io.BytesIO(content))
        blocks: list[str] = []
        for block in doc.iter_inner_content():
            if isinstance(block, Paragraph):
                if block.text.strip():
                    blocks.append(block.text)
            elif isinstance(block, Table):
                table_text = _render_docx_table(block)
                if table_text:
                    blocks.append(table_text)
        return "\n\n".join(blocks)
    except Exception as exc:
        logger.warning("DOCX parse failed: %s", exc)
        raise


def _render_docx_table(table) -> str:
    """Render a docx Table as a markdown table so an LLM reading the
    extracted text can still tell which cell belongs to which row/column."""
    rows = [[cell.text.strip() for cell in row.cells] for row in table.rows]
    rows = [r for r in rows if any(r)]
    if not rows:
        return ""
    lines = ["| " + " | ".join(r) + " |" for r in rows]
    lines.insert(1, "| " + " | ".join(["---"] * len(rows[0])) + " |")
    return "\n".join(lines)


def _looks_like_text(content: bytes) -> bool:
    """Heuristic to decide whether a byte string is safe to decode as text.
    Decoding binary content with errors='replace' produces garbage that
    silently pollutes the RAG index, so the catch-all in parse_upload uses
    this to reject binary files from unknown formats instead of ingesting
    them."""
    sample = content[:4096]
    if not sample:
        return True
    return b"\x00" not in sample and sample.count(b"\x00") == 0


def _parse_pptx(content: bytes) -> str:
    """Extract text from a PPTX file: slide titles, body text, table cells,
    and speaker notes. Each slide is a section so the LLM can cite which
    slide a piece of text came from."""
    try:
        from pptx import Presentation
    except ImportError:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="python-pptx is not installed, cannot parse .pptx files",
        )

    _check_archive_budget(content)
    try:
        prs = Presentation(io.BytesIO(content))
    except Exception as exc:
        logger.warning("PPTX open failed: %s", exc)
        raise

    slides_text: list[str] = []
    for idx, slide in enumerate(prs.slides, 1):
        parts: list[str] = []
        for shape in slide.shapes:
            if shape.has_text_frame:
                text = shape.text_frame.text.strip()
                if text:
                    parts.append(text)
            if shape.has_table:
                table = shape.table
                rows = [[cell.text.strip() for cell in row.cells] for row in table.rows]
                rows = [r for r in rows if any(r)]
                if rows:
                    lines = ["| " + " | ".join(r) + " |" for r in rows]
                    lines.insert(1, "| " + " | ".join(["---"] * len(rows[0])) + " |")
                    parts.append("\n".join(lines))
        if slide.has_notes_slide:
            notes = slide.notes_slide.notes_text_frame.text.strip()
            if notes:
                parts.append(f"[Notes: {notes}]")
        if parts:
            slides_text.append(f"--- Slide {idx} ---\n" + "\n\n".join(parts))

    return "\n\n".join(slides_text)


def _detect_file_type(ct: str, fn: str) -> str:
    if "pdf" in ct or fn.endswith(".pdf"):
        return "pdf"
    if ct.startswith("image/") or fn.endswith((".jpg", ".jpeg", ".png", ".webp")):
        return "image"
    if "word" in ct or fn.endswith(".docx") or fn.endswith(".doc"):
        return "docx"
    if "presentation" in ct or fn.endswith(".pptx"):
        return "pptx"
    if "csv" in ct or fn.endswith(".csv"):
        return "csv"
    if "spreadsheet" in ct or "xlsx" in ct or fn.endswith(".xlsx") or fn.endswith(".xls"):
        return "xlsx"
    if ct.startswith("text/") or fn.endswith(".txt") or fn.endswith(".md"):
        return "txt"
    return "unknown"


async def parse_upload_chunks(content: bytes, content_type: str | None, filename: str) -> list[str] | None:
    """
    Parse upload content into chunks for RAG ingestion.
    
    For CSV/XLSX uploads, returns each table's batches as separate
    self-contained chunks (each carrying its own "Headers: ..." line, and
    sheet marker for XLSX), RAG callers should pass these directly to
    ingest_document's pre_chunked_texts to guarantee every embedded chunk
    keeps its header, bypassing the generic RecursiveCharacterTextSplitter
    (which merges/splits across arbitrary boundaries and would otherwise
    drop the header from most resulting chunks, see rag.py's
    ingest_document docstring).

    Returns None for non-tabular files, callers should fall back to the
    normal parse_upload() + generic-chunking path for those.
    """
    ct = (content_type or "").lower()
    fn = (filename or "").lower()
    if "csv" in ct or fn.endswith(".csv"):
        return _parse_csv_chunks(content)
    if "spreadsheet" in ct or "xlsx" in ct or fn.endswith(".xlsx") or fn.endswith(".xls"):
        return _parse_xlsx_chunks(content)
    return None


def _parse_csv(content: bytes) -> str:
    """Parse CSV into self-describing key-value text batches with headers."""
    return "\n\n".join(_parse_csv_chunks(content))


def _parse_csv_chunks(content: bytes) -> list[str]:
    text = content.decode("utf-8-sig", errors="replace")
    reader = csv.reader(text.splitlines())
    try:
        headers = [h.strip() for h in next(reader)]
    except StopIteration:
        return []
    data_rows: list[list[str]] = []
    for row in reader:
        if len(data_rows) >= MAX_ROWS:
            break
        data_rows.append(row)
    return _format_tabular_batches(headers, data_rows)


def _capped_rows(ws) -> list[tuple]:
    """Read a worksheet lazily, stopping at the per-sheet row ceiling so a
    pathological sheet cannot keep the parser busy on rows we would never
    format anyway."""
    rows: list[tuple] = []
    for row in ws.iter_rows(values_only=True):
        if len(rows) >= MAX_SHEET_ROWS:
            logger.warning("Sheet %r truncated at %d rows", ws.title, MAX_SHEET_ROWS)
            break
        rows.append(row)
    return rows


def _split_tables(rows: list[tuple]) -> list[list[tuple]]:
    """Split a sheet's rows into separate tables at boundaries of 2+ consecutive blank rows.
    
    This handles the common case where multiple tables are stacked on a single sheet,
    which would otherwise get merged (the second table's header row would be treated
    as a data row under the first table's columns).
    """
    tables: list[list[tuple]] = []
    current: list[tuple] = []
    blank_streak = 0
    for row in rows:
        is_blank = all(c is None or str(c).strip() == "" for c in row)
        if is_blank:
            blank_streak += 1
            if blank_streak >= 2 and current:
                tables.append(current)
                current = []
            continue
        blank_streak = 0
        current.append(row)
    if current:
        tables.append(current)
    return tables


def _parse_xlsx(content: bytes) -> str:
    """Parse XLSX into self-describing key-value text batches with headers."""
    return "\n\n".join(_parse_xlsx_chunks(content))


def _parse_xlsx_chunks(content: bytes) -> list[str]:
    from openpyxl import load_workbook

    _check_archive_budget(content)
    wb = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    chunks = []
    for ws in wb.worksheets[:MAX_WORKSHEETS]:
        rows = _capped_rows(ws)
        if not rows:
            continue
        tables = _split_tables(rows)
        for t_idx, table_rows in enumerate(tables):
            headers = [str(h).strip() if h is not None else "" for h in table_rows[0]]
            data_rows = []
            for row in table_rows[1:]:
                data_rows.append([str(c) if c is not None else "" for c in row])
            sheet_label = ws.title if len(tables) == 1 else f"{ws.title} (table {t_idx + 1})"
            chunks.extend(_format_tabular_batches(headers, data_rows, sheet_name=sheet_label))
    wb.close()
    return chunks


def _format_tabular(
    headers: list[str],
    data_rows: list[list[str]],
    sheet_name: str | None = None,
) -> str:
    """Convert tabular data into a single string of header-prefixed
    batches, joined together, used for parse_upload's plain-string
    contract (e.g. flattening a chat attachment directly into message
    text). For RAG ingestion, use _format_tabular_batches directly (via
    parse_upload_chunks) so each batch survives as its own embedded chunk."""
    return "\n\n".join(_format_tabular_batches(headers, data_rows, sheet_name))


def _format_tabular_batches(
    headers: list[str],
    data_rows: list[list[str]],
    sheet_name: str | None = None,
) -> list[str]:
    """Format tabular data into self-contained chunks with headers and sheet
    name. Each chunk is a self-contained string that includes:
    - Sheet name (if provided)
    - Header row
    - Data rows as key-value pairs

    Each batch is capped by both row count (MAX_ROWS_PER_BATCH) and real
    token count (MAX_CHUNK_TOKENS, the same limit and tokenizer RAG
    ingestion uses elsewhere), measured with the actual tokenizer rather
    than a chars-per-token estimate. The cap is only ever checked between
    complete row lines, never mid-line, so a row can never be split in
    half. These batches bypass the generic RAG splitter entirely (see
    parse_upload_chunks), so this is the only place controlling their size.
    """
    ncols = min(len(headers), MAX_COLUMNS)
    headers = headers[:ncols]

    truncated = data_rows[:MAX_ROWS]
    if len(data_rows) > MAX_ROWS:
        logger.warning("Table has %d rows, truncating to %d", len(data_rows), MAX_ROWS)

    prefix = f"--- Sheet: {sheet_name} ---\n" if sheet_name else ""
    header_line = f"Headers: {', '.join(headers)}"
    header_tokens = _token_length(header_line)

    row_lines = []
    for i, row in enumerate(truncated):
        vals = row[:ncols]
        pairs = [
            f"{headers[k]}={vals[k]}"
            for k in range(min(len(vals), ncols))
            if vals[k]
        ]
        if pairs:
            row_lines.append(f"Row {i + 1}: {', '.join(pairs)}")

    batches = []
    current_lines = [header_line]
    current_tokens = header_tokens
    for line in row_lines:
        line_tokens = _token_length(line)
        over_row_cap = len(current_lines) - 1 >= MAX_ROWS_PER_BATCH
        over_token_cap = current_tokens + line_tokens > MAX_CHUNK_TOKENS
        if len(current_lines) > 1 and (over_row_cap or over_token_cap):
            batches.append(prefix + "\n".join(current_lines))
            current_lines = [header_line]
            current_tokens = header_tokens
        current_lines.append(line)
        current_tokens += line_tokens
    if len(current_lines) > 1:
        batches.append(prefix + "\n".join(current_lines))

    return batches
