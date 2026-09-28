"""Tests for parsers service."""

import pytest

import io

from app.domains.chat.services.vlm_client import VLMError
from app.domains.chat.services.parsers import (
    MAX_VLM_CALLS_PER_DOCUMENT,
    _detect_file_type,
    _format_tabular,
    _format_tabular_batches,
    _looks_like_text,
    _parse_docx,
    _parse_image,
    _parse_pdf,
    _parse_pptx,
    _parse_xlsx,
    parse_upload,
    parse_upload_chunks,
    parse_upload_with_metadata,
)


def _build_docx(build) -> bytes:
    from docx import Document

    doc = Document()
    build(doc)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


async def test_parse_txt():
    text = await parse_upload(b"Hello World", "text/plain", "test.txt")
    assert text == "Hello World"


async def test_parse_csv():
    csv_content = b"name,age\nAlice,30\nBob,25"
    text = await parse_upload(csv_content, "text/csv", "test.csv")
    assert "Headers: name, age" in text
    assert "Alice" in text
    assert "30" in text


async def test_parse_csv_empty():
    text = await parse_upload(b"", "text/csv", "empty.csv")
    assert text == ""


async def test_parse_csv_truncation():
    rows = ["col1,col2"] + [f"val{i},{i}" for i in range(2000)]
    csv_content = "\n".join(rows).encode()
    text = await parse_upload(csv_content, "text/csv", "big.csv")
    assert "Row 1500:" not in text


def test_detect_file_type_pdf():
    assert _detect_file_type("application/pdf", "doc.pdf") == "pdf"


def test_detect_file_type_csv():
    assert _detect_file_type("text/csv", "data.csv") == "csv"


def test_detect_file_type_unknown():
    assert _detect_file_type("application/octet-stream", "file.xyz") == "unknown"


async def test_parse_upload_with_metadata():
    text, meta = await parse_upload_with_metadata(b"Hello", "text/plain", "test.txt")
    assert text == "Hello"
    assert meta["file_type"] == "txt"
    assert meta["file_name"] == "test.txt"


def test_format_tabular_batches():
    headers = ["name", "value"]
    rows = [[f"item{i}", str(i)] for i in range(60)]
    result = _format_tabular(headers, rows)
    assert "Headers: name, value" in result
    assert "Row 1:" in result
    assert "Row 50:" in result


def test_format_tabular_with_sheet_name():
    headers = ["a", "b"]
    rows = [["1", "2"]]
    result = _format_tabular(headers, rows, sheet_name="Sheet1")
    assert "--- Sheet: Sheet1 ---" in result


async def test_parse_markdown():
    text = await parse_upload(b"# Hello World\n\nThis is markdown.", "text/markdown", "readme.md")
    assert "Hello World" in text


async def test_parse_unknown_falls_back_to_text():
    text = await parse_upload(b"Just plain text", "application/octet-stream", "file.xyz")
    assert "Just plain text" in text


def test_parse_docx_extracts_paragraphs():
    def build(doc):
        doc.add_paragraph("Clause 1: Scope of Services")
        doc.add_paragraph("Clause 2: Payment Terms")

    text = _parse_docx(_build_docx(build))
    assert "Clause 1: Scope of Services" in text
    assert "Clause 2: Payment Terms" in text


def test_parse_docx_extracts_table_content():
    """Regression: doc.paragraphs alone skips tables entirely, so a fee
    schedule or SLA matrix in a Word table used to vanish with no error."""
    def build(doc):
        doc.add_paragraph("Fee Schedule")
        table = doc.add_table(rows=2, cols=2)
        table.rows[0].cells[0].text = "Tier"
        table.rows[0].cells[1].text = "Monthly Fee"
        table.rows[1].cells[0].text = "Essential"
        table.rows[1].cells[1].text = "450 MAD"

    text = _parse_docx(_build_docx(build))
    assert "Tier" in text
    assert "Monthly Fee" in text
    assert "Essential" in text
    assert "450 MAD" in text


def test_parse_docx_preserves_document_order_across_tables_and_paragraphs():
    def build(doc):
        doc.add_paragraph("Before the table")
        table = doc.add_table(rows=1, cols=1)
        table.rows[0].cells[0].text = "Inside the table"
        doc.add_paragraph("After the table")

    text = _parse_docx(_build_docx(build))
    assert text.index("Before the table") < text.index("Inside the table")
    assert text.index("Inside the table") < text.index("After the table")


def test_detect_file_type_docx():
    assert _detect_file_type("application/vnd.openxmlformats-officedocument.wordprocessingml.document", "doc.docx") == "docx"


def test_detect_file_type_xlsx():
    assert _detect_file_type("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "data.xlsx") == "xlsx"


def test_detect_file_type_txt():
    assert _detect_file_type("text/plain", "readme.txt") == "txt"


def test_format_tabular_empty_rows():
    headers = ["a", "b"]
    result = _format_tabular(headers, [])
    assert result == ""


def test_format_tabular_skips_empty_values():
    headers = ["a", "b", "c"]
    rows = [["val1", "", "val3"]]
    result = _format_tabular(headers, rows)
    assert "a=val1" in result
    assert "c=val3" in result
    assert "b=" not in result


def test_format_tabular_max_columns():
    headers = [f"col{i}" for i in range(60)]
    rows = [["1"] * 60]
    result = _format_tabular(headers, rows)
    assert "col0=1" in result
    assert "col49=1" in result
    assert "col50=" not in result


def test_format_tabular_keeps_header_in_every_batch_for_wide_rows():
    headers = [f"col_{i}" for i in range(20)]
    rows = [[f"{100 + i * 3 + r}" for i in range(20)] for r in range(30)]
    result = _format_tabular(headers, rows)

    batches = result.split("\n\n")
    assert len(batches) > 1
    for batch in batches:
        assert batch.startswith("Headers:")


def test_format_tabular_narrow_table_still_respects_row_cap():
    headers = ["name", "value"]
    rows = [[f"item{i}", str(i)] for i in range(60)]
    result = _format_tabular(headers, rows)
    batches = result.split("\n\n")
    for batch in batches:
        assert batch.count("Row ") <= 50


def _xlsx_bytes(build_sheet) -> bytes:
    import openpyxl

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Sheet1"
    build_sheet(ws)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_parse_xlsx_single_table_unchanged():
    def build(ws):
        ws.append(["name", "value"])
        ws.append(["a", "1"])
        ws.append(["b", "2"])

    result = _parse_xlsx(_xlsx_bytes(build))
    assert "Headers: name, value" in result
    assert "Row 1: name=a, value=1" in result
    assert "Row 2: name=b, value=2" in result
    assert result.count("Headers:") == 1


def test_parse_xlsx_splits_stacked_tables_on_blank_gap():
    def build(ws):
        ws.title = "Report"
        ws.append(["Region", "Revenue", "Costs"])
        ws.append(["East", 1000, 400])
        ws.append(["West", 1500, 600])
        ws.append([None, None, None])
        ws.append([None, None, None])
        ws.append(["Product", "Units Sold", "Price"])
        ws.append(["Widget A", 200, 9.99])
        ws.append(["Widget B", 150, 14.99])

    result = _parse_xlsx(_xlsx_bytes(build))

    assert "Headers: Region, Revenue, Costs" in result
    assert "Headers: Product, Units Sold, Price" in result
    assert "Region=Product" not in result
    assert "Region=Widget A" not in result
    assert "Product=Widget A" in result


def test_parse_xlsx_single_blank_row_does_not_split():
    def build(ws):
        ws.append(["a", "b"])
        ws.append(["1", "2"])
        ws.append([None, None])
        ws.append(["3", "4"])

    result = _parse_xlsx(_xlsx_bytes(build))
    assert result.count("Headers:") == 1



async def test_parse_upload_chunks_returns_none_for_non_tabular():
    result = await parse_upload_chunks(b"just plain text", "text/plain", "notes.txt")
    assert result is None


async def test_parse_upload_chunks_csv_each_chunk_self_contained():
    csv_content = b"name,value\nAlice,1\nBob,2"
    chunks = await parse_upload_chunks(csv_content, "text/csv", "data.csv")
    assert chunks is not None
    assert len(chunks) >= 1
    for chunk in chunks:
        assert chunk.startswith("Headers:")


async def test_parse_upload_chunks_xlsx_splits_stacked_tables_into_separate_chunks():
    def build(ws):
        ws.title = "Report"
        ws.append(["Region", "Revenue"])
        ws.append(["East", 1000])
        ws.append([None, None])
        ws.append([None, None])
        ws.append(["Product", "Price"])
        ws.append(["Widget", 9.99])

    xlsx_content = _xlsx_bytes(build)
    chunks = await parse_upload_chunks(xlsx_content, None, "report.xlsx")
    assert chunks is not None
    assert any("Headers: Region, Revenue" in c for c in chunks)
    assert any("Headers: Product, Price" in c for c in chunks)
    assert not any("Region=Widget" in c for c in chunks)


def test_format_tabular_batches_wide_rows_each_self_contained():
    headers = [f"col_{i}" for i in range(20)]
    rows = [[f"{100 + i + r}" for i in range(20)] for r in range(30)]
    batches = _format_tabular_batches(headers, rows)
    assert len(batches) > 1
    for batch in batches:
        assert batch.startswith("Headers:")


async def test_parse_upload_with_metadata_csv():
    text, meta = await parse_upload_with_metadata(b"name,age\nAlice,30", "text/csv", "test.csv")
    assert "Alice" in text
    assert meta["file_type"] == "csv"


async def test_parse_upload_with_metadata_unknown():
    text, meta = await parse_upload_with_metadata(b"hello", "application/octet-stream", "file.xyz")
    assert meta["file_type"] == "unknown"
    assert "hello" in text


def test_detect_file_type_image():
    assert _detect_file_type("image/jpeg", "photo.jpg") == "image"
    assert _detect_file_type("image/png", "scan.png") == "image"
    assert _detect_file_type("", "scan.webp") == "image"


_FAKE_IMG_TAG_1 = "![](data:image/png;base64,QUJD)"
_FAKE_IMG_TAG_2 = "![](data:image/jpeg;base64,WFla)"


def _fake_chunks(texts):
    return [{"text": t} for t in texts]


async def test_normal_text_page_no_vlm_call():
    from unittest.mock import AsyncMock, patch

    with patch("app.domains.chat.services.parsers.pymupdf.open") as mock_open, \
         patch("app.domains.chat.services.parsers.pymupdf4llm.to_markdown") as mock_to_md, \
         patch("app.domains.chat.services.parsers.describe_image", new_callable=AsyncMock) as mock_vlm:
        mock_open.return_value.close = lambda: None
        mock_open.return_value.page_count = 1
        mock_to_md.return_value = _fake_chunks(["Normal page text with plenty of content here."])

        result = await _parse_pdf(b"fake-pdf-bytes")

        mock_vlm.assert_not_called()
        assert "Normal page text" in result


async def test_page_with_embedded_image_gets_described_in_place():
    from unittest.mock import AsyncMock, patch

    with patch("app.domains.chat.services.parsers.pymupdf.open") as mock_open, \
         patch("app.domains.chat.services.parsers.pymupdf4llm.to_markdown") as mock_to_md, \
         patch("app.domains.chat.services.parsers.describe_image", new_callable=AsyncMock) as mock_vlm:
        mock_open.return_value.close = lambda: None
        mock_open.return_value.page_count = 1
        page_text = f"Before text. {_FAKE_IMG_TAG_1} After text with enough length here."
        mock_to_md.return_value = _fake_chunks([page_text])
        mock_vlm.return_value = "A bar chart showing regional revenue."

        result = await _parse_pdf(b"fake-pdf-bytes")

        mock_vlm.assert_called_once()
        assert "Before text." in result
        assert "After text with enough length here." in result
        assert "A bar chart showing regional revenue." in result
        assert "data:image" not in result


async def test_multiple_images_on_one_page_spliced_in_order():
    from unittest.mock import AsyncMock, patch

    with patch("app.domains.chat.services.parsers.pymupdf.open") as mock_open, \
         patch("app.domains.chat.services.parsers.pymupdf4llm.to_markdown") as mock_to_md, \
         patch("app.domains.chat.services.parsers.describe_image", new_callable=AsyncMock) as mock_vlm:
        mock_open.return_value.close = lambda: None
        mock_open.return_value.page_count = 1
        page_text = f"Start. {_FAKE_IMG_TAG_1} Middle. {_FAKE_IMG_TAG_2} End with enough length."
        mock_to_md.return_value = _fake_chunks([page_text])
        mock_vlm.side_effect = ["FIRST IMAGE DESC", "SECOND IMAGE DESC"]

        result = await _parse_pdf(b"fake-pdf-bytes")

        assert mock_vlm.call_count == 2
        assert result.index("Start.") < result.index("FIRST IMAGE DESC") < result.index("Middle.") < result.index("SECOND IMAGE DESC") < result.index("End with enough length")


async def test_near_empty_text_page_gets_whole_page_described():
    from unittest.mock import AsyncMock, patch

    with patch("app.domains.chat.services.parsers.pymupdf.open") as mock_open, \
         patch("app.domains.chat.services.parsers.pymupdf4llm.to_markdown") as mock_to_md, \
         patch("app.domains.chat.services.parsers.describe_image", new_callable=AsyncMock) as mock_vlm:
        mock_doc = mock_open.return_value
        mock_doc.close = lambda: None
        mock_doc.page_count = 1
        mock_doc.__getitem__.return_value.get_pixmap.return_value.tobytes.return_value = b"png-bytes"
        mock_to_md.return_value = _fake_chunks([""])
        mock_vlm.return_value = "A scanned invoice showing an amount of 1,800.00 MAD."

        result = await _parse_pdf(b"fake-pdf-bytes")

        mock_vlm.assert_called_once()
        assert result == "A scanned invoice showing an amount of 1,800.00 MAD."


async def test_cap_limits_total_vlm_calls_and_adds_note():
    from unittest.mock import AsyncMock, patch

    n_pages = MAX_VLM_CALLS_PER_DOCUMENT + 5
    with patch("app.domains.chat.services.parsers.pymupdf.open") as mock_open, \
         patch("app.domains.chat.services.parsers.pymupdf4llm.to_markdown") as mock_to_md, \
         patch("app.domains.chat.services.parsers.describe_image", new_callable=AsyncMock) as mock_vlm:
        mock_open.return_value.close = lambda: None
        mock_open.return_value.page_count = n_pages
        mock_open.return_value.__getitem__.return_value.get_pixmap.return_value.tobytes.return_value = b"png"
        mock_to_md.return_value = _fake_chunks(["" for _ in range(n_pages)])
        mock_vlm.return_value = "description"

        result = await _parse_pdf(b"fake-pdf-bytes")

        assert mock_vlm.call_count == MAX_VLM_CALLS_PER_DOCUMENT
        assert "description limit reached" in result


async def test_per_call_failure_degrades_gracefully():
    from unittest.mock import AsyncMock, patch

    with patch("app.domains.chat.services.parsers.pymupdf.open") as mock_open, \
         patch("app.domains.chat.services.parsers.pymupdf4llm.to_markdown") as mock_to_md, \
         patch("app.domains.chat.services.parsers.describe_image", new_callable=AsyncMock) as mock_vlm:
        mock_open.return_value.close = lambda: None
        mock_open.return_value.page_count = 1
        page_text = f"Text one. {_FAKE_IMG_TAG_1} Text two with enough length in it here."
        mock_to_md.return_value = _fake_chunks([page_text])
        mock_vlm.side_effect = VLMError("boom")

        result = await _parse_pdf(b"fake-pdf-bytes")

        assert "could not be described" in result
        assert "Text one." in result
        assert "Text two with enough length in it here." in result


async def test_parse_upload_routes_pdf_through_async_parse_pdf():
    from unittest.mock import AsyncMock, patch

    with patch("app.domains.chat.services.parsers._parse_pdf", new_callable=AsyncMock) as mock_pdf:
        mock_pdf.return_value = "pdf text"
        text = await parse_upload(b"fake-pdf-bytes", "application/pdf", "doc.pdf")
        assert text == "pdf text"
        mock_pdf.assert_awaited_once_with(b"fake-pdf-bytes")


async def test_parse_upload_routes_image_to_parse_image():
    from unittest.mock import AsyncMock, patch

    with patch("app.domains.chat.services.parsers._parse_image", new_callable=AsyncMock) as mock_img:
        mock_img.return_value = "image description"
        text = await parse_upload(b"fake-jpeg-bytes", "image/jpeg", "photo.jpg")
        assert text == "image description"
        mock_img.assert_awaited_once_with(b"fake-jpeg-bytes", "image/jpeg")


async def test_parse_upload_guesses_image_mime_when_content_type_missing():
    from unittest.mock import AsyncMock, patch

    with patch("app.domains.chat.services.parsers._parse_image", new_callable=AsyncMock) as mock_img:
        mock_img.return_value = "image description"
        await parse_upload(b"fake-png-bytes", "", "scan.png")
        mock_img.assert_awaited_once_with(b"fake-png-bytes", "image/png")


async def test_parse_image_calls_vlm_with_correct_mime_type():
    from unittest.mock import AsyncMock, patch

    with patch("app.domains.chat.services.parsers.describe_image", new_callable=AsyncMock) as mock_vlm:
        mock_vlm.return_value = "a description of the photo"
        text = await _parse_image(b"fake-jpeg-bytes", "image/jpeg")
        assert text == "a description of the photo"
        mock_vlm.assert_awaited_once_with(b"fake-jpeg-bytes", mime_type="image/jpeg")


async def test_parse_image_degrades_gracefully_on_vlm_failure():
    from unittest.mock import AsyncMock, patch

    with patch("app.domains.chat.services.parsers.describe_image", new_callable=AsyncMock) as mock_vlm:
        mock_vlm.side_effect = VLMError("boom")
        text = await _parse_image(b"fake-jpeg-bytes", "image/jpeg")
        assert "could not be described" in text


async def test_read_capped_rejects_before_buffering_the_whole_upload():
    """The point of the helper is the 413 firing mid-read, so assert on how
    much was consumed, not just that it raised."""
    from fastapi import HTTPException

    from app.domains.chat.services.parsers import read_capped

    consumed = 0

    class _Endless:
        """A file that never ends -- reading it to completion would hang."""

        async def read(self, size: int = -1) -> bytes:
            nonlocal consumed
            consumed += size
            return b"x" * size

    with pytest.raises(HTTPException) as exc:
        await read_capped(_Endless(), 4 * 1024 * 1024)

    assert exc.value.status_code == 413
    assert exc.value.detail == "File exceeds 4 MB limit"
    assert consumed <= 5 * 1024 * 1024


async def test_read_capped_returns_a_file_at_the_limit():
    from app.domains.chat.services.parsers import read_capped

    payload = b"a" * (2 * 1024 * 1024 + 7)

    class _Buffered:
        def __init__(self, data: bytes) -> None:
            self._buf = io.BytesIO(data)

        async def read(self, size: int = -1) -> bytes:
            return self._buf.read(size)

    assert await read_capped(_Buffered(payload), len(payload)) == payload


def _build_pptx(build) -> bytes:
    from pptx import Presentation
    from pptx.util import Inches

    prs = Presentation()
    build(prs, Inches)
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


def test_parse_pptx_extracts_slide_text():
    def build(prs, Inches):
        slide_layout = prs.slide_layouts[1]  # Title and Content
        slide = prs.slides.add_slide(slide_layout)
        slide.shapes.title.text = "Q3 Revenue"
        slide.placeholders[1].text = "Revenue grew 15% year over year."

    text = _parse_pptx(_build_pptx(build))
    assert "Q3 Revenue" in text
    assert "Revenue grew 15% year over year." in text
    assert "--- Slide 1 ---" in text


def test_parse_pptx_extracts_tables():
    def build(prs, Inches):
        slide_layout = prs.slide_layouts[5]  # Blank
        slide = prs.slides.add_slide(slide_layout)
        table_shape = slide.shapes.add_table(2, 2, Inches(1), Inches(1), Inches(4), Inches(2))
        table = table_shape.table
        table.cell(0, 0).text = "Region"
        table.cell(0, 1).text = "Revenue"
        table.cell(1, 0).text = "EMEA"
        table.cell(1, 1).text = "$2.1M"

    text = _parse_pptx(_build_pptx(build))
    assert "Region" in text
    assert "Revenue" in text
    assert "EMEA" in text
    assert "$2.1M" in text


def test_parse_pptx_extracts_speaker_notes():
    def build(prs, Inches):
        slide_layout = prs.slide_layouts[1]
        slide = prs.slides.add_slide(slide_layout)
        slide.shapes.title.text = "Agenda"
        slide.placeholders[1].text = "Quick overview of the quarter."
        slide.notes_slide.notes_text_frame.text = "Remember to mention the new hire."

    text = _parse_pptx(_build_pptx(build))
    assert "Remember to mention the new hire." in text
    assert "[Notes:" in text


def test_parse_pptx_multiple_slides_numbered():
    def build(prs, Inches):
        for i in range(3):
            layout = prs.slide_layouts[1]
            slide = prs.slides.add_slide(layout)
            slide.shapes.title.text = f"Slide {i + 1}"
            slide.placeholders[1].text = f"Content {i + 1}"

    text = _parse_pptx(_build_pptx(build))
    assert "--- Slide 1 ---" in text
    assert "--- Slide 2 ---" in text
    assert "--- Slide 3 ---" in text
    assert text.index("Slide 1") < text.index("Slide 2") < text.index("Slide 3")


def test_parse_pptx_empty_slides_produces_empty_string():
    def build(prs, Inches):
        layout = prs.slide_layouts[6]  # Blank
        prs.slides.add_slide(layout)

    text = _parse_pptx(_build_pptx(build))
    assert text == ""


async def test_parse_upload_routes_pptx():
    from unittest.mock import patch

    with patch("app.domains.chat.services.parsers._parse_pptx") as mock_pptx:
        mock_pptx.return_value = "slide text"
        text = await parse_upload(b"fake-pptx", "application/vnd.openxmlformats-officedocument.presentationml.presentation", "deck.pptx")
    assert text == "slide text"
    mock_pptx.assert_called_once_with(b"fake-pptx")


def test_detect_file_type_pptx():
    assert _detect_file_type("application/vnd.openxmlformats-officedocument.presentationml.presentation", "deck.pptx") == "pptx"
    assert _detect_file_type("", "deck.pptx") == "pptx"


def test_looks_like_text_true_for_plain_text():
    assert _looks_like_text(b"Hello World") is True


def test_looks_like_text_true_for_empty():
    assert _looks_like_text(b"") is True


def test_looks_like_text_false_for_binary():
    assert _looks_like_text(b"\x00\x01\x02PK\x03\x04") is False


async def test_parse_upload_rejects_binary_unknown_format():
    from fastapi import HTTPException

    binary = b"\x00\x01\x02\x03\x04\x05\x06\x07\x08\x09\x0a\x0b\x0c"
    with pytest.raises(HTTPException) as exc:
        await parse_upload(binary, "application/octet-stream", "file.bin")
    assert exc.value.status_code == 415
