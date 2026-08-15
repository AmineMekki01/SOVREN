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


async def test_export_docx_rejects_empty_markdown(client, auth_headers):
    res = await client.post(
        "/api/chat/export/docx",
        headers=auth_headers,
        json={"title": "Report", "markdown": ""},
    )
    assert res.status_code == 422
