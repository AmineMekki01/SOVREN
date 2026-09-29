"""Tests for the /chat/export/docx endpoint -- a stateless markdown-to-Word
converter used by the "download report" feature on deep-research messages."""
import io

import pytest
from docx import Document

pytestmark = pytest.mark.asyncio


async def test_export_docx_requires_auth(client):
    res = await client.post("/api/chat/export/docx", json={"title": "Report", "markdown": "# Hi"})
    assert res.status_code == 401


async def test_export_docx_returns_a_real_word_document(client, auth_headers):
    res = await client.post(
        "/api/chat/export/docx",
        headers=auth_headers,
        json={"title": "My Report", "markdown": "# My Report\n\nSome **bold** findings."},
    )
    assert res.status_code == 200
    assert res.headers["content-type"] == "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    assert "My_Report.docx" in res.headers["content-disposition"]

    doc = Document(io.BytesIO(res.content))
    texts = [p.text for p in doc.paragraphs]
    assert "My Report" in texts
    assert any("bold findings" in t for t in texts)


async def test_export_docx_sanitizes_the_filename(client, auth_headers):
    res = await client.post(
        "/api/chat/export/docx",
        headers=auth_headers,
        json={"title": "Report / with * bad : chars?", "markdown": "# Report"},
    )
    assert res.status_code == 200
    disposition = res.headers["content-disposition"]
    assert "/" not in disposition.split("filename=")[1]
    assert "*" not in disposition


async def test_export_docx_embeds_provided_chart_images(client, auth_headers):
    """Chart PNGs rendered client-side get embedded next to their refs, so an
    analyst report's figures survive the export instead of becoming dead refs."""
    png = (
        "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAAD"
        "UlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
    )
    res = await client.post(
        "/api/chat/export/docx",
        headers=auth_headers,
        json={
            "title": "Analysis",
            "markdown": "![Category Sales](chart:category_sales)",
            "images": {"chart:category_sales": png},
        },
    )
    assert res.status_code == 200
    doc = Document(io.BytesIO(res.content))
    assert len(doc.inline_shapes) == 1


async def test_export_docx_rejects_non_image_data_urls(client, auth_headers):
    res = await client.post(
        "/api/chat/export/docx",
        headers=auth_headers,
        json={
            "title": "Analysis",
            "markdown": "x",
            "images": {"chart:c1": "data:text/html;base64,PGI+"},
        },
    )
    assert res.status_code == 422


async def test_export_docx_rejects_empty_markdown(client, auth_headers):
    res = await client.post(
        "/api/chat/export/docx",
        headers=auth_headers,
        json={"title": "Report", "markdown": ""},
    )
    assert res.status_code == 422
