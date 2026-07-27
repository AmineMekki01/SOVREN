"""Tests for parsers service."""

import pytest

from app.domains.chat.services.vlm_client import VLMError
from app.domains.chat.services.parsers import (
    MAX_VLM_CALLS_PER_DOCUMENT,
    _detect_file_type,
    _format_tabular,
    _parse_image,
    _parse_pdf,
    parse_upload,
    parse_upload_with_metadata,
)

pytestmark = pytest.mark.asyncio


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



# --- _parse_pdf: pymupdf4llm local pass + VLM description for images ---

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
        page_text = f"Text one. {_FAKE_IMG_TAG_1} Text two with enough length in it here."
        mock_to_md.return_value = _fake_chunks([page_text])
        mock_vlm.side_effect = VLMError("boom")

        result = await _parse_pdf(b"fake-pdf-bytes")

        assert "could not be described" in result
        assert "Text one." in result
        assert "Text two with enough length in it here." in result


# --- parse_upload dispatcher + image support ---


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
