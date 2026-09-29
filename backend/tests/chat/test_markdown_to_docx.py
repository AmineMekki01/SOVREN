"""Unit tests for markdown_to_docx -- headings, formatting, tables, lists,
and links must survive the mistune-AST -> python-docx conversion."""
import io

from docx import Document

from app.domains.chat.services.markdown_to_docx import markdown_to_docx


def _doc(markdown_text: str) -> Document:
    return Document(io.BytesIO(markdown_to_docx(markdown_text)))


def test_headings_map_to_word_heading_styles():
    doc = _doc("# Title\n\n## Section\n\n### Subsection\n")
    styles = [p.style.name for p in doc.paragraphs if p.text.strip()]
    assert styles == ["Heading 1", "Heading 2", "Heading 3"]


def test_bold_and_italic_runs_are_preserved():
    doc = _doc("Some **bold** and *italic* text.")
    runs = [(r.text, r.bold, r.italic) for r in doc.paragraphs[0].runs]
    assert ("bold", True, False) in runs
    assert ("italic", False, True) in runs


def test_strikethrough_is_preserved():
    doc = _doc("Some ~~struck~~ text.")
    struck = next(r for r in doc.paragraphs[0].runs if r.text == "struck")
    assert struck.font.strike is True


def test_bullet_and_numbered_lists_use_word_list_styles():
    doc = _doc("1. first\n2. second\n\n- alpha\n- beta\n")
    styles_and_text = [(p.style.name, p.text) for p in doc.paragraphs if p.text.strip()]
    assert ("List Number", "first") in styles_and_text
    assert ("List Number", "second") in styles_and_text
    assert ("List Bullet", "alpha") in styles_and_text
    assert ("List Bullet", "beta") in styles_and_text


def test_nested_list_items_are_indented_further_than_their_parent():
    doc = _doc("- top\n  - nested\n")
    top = next(p for p in doc.paragraphs if p.text == "top")
    nested = next(p for p in doc.paragraphs if p.text == "nested")
    top_indent = top.paragraph_format.left_indent or 0
    nested_indent = nested.paragraph_format.left_indent or 0
    assert nested_indent > top_indent


def test_table_rows_and_columns_are_preserved():
    md = "| A | B |\n| --- | --- |\n| 1 | 2 |\n| 3 | 4 |\n"
    doc = _doc(md)
    assert len(doc.tables) == 1
    table = doc.tables[0]
    assert [c.text for c in table.rows[0].cells] == ["A", "B"]
    assert [c.text for c in table.rows[1].cells] == ["1", "2"]
    assert [c.text for c in table.rows[2].cells] == ["3", "4"]


def test_links_become_real_hyperlinks_not_plain_text():
    doc = _doc("See [source one](https://example.com/one) for details.")
    p = doc.paragraphs[0]
    assert "source one" in p.text
    assert "hyperlink" in p._p.xml
    assert "https://example.com/one" in p.part.rels[
        next(rel_id for rel_id in p.part.rels if p.part.rels[rel_id].target_ref == "https://example.com/one")
    ].target_ref


def test_horizontal_rule_does_not_crash_and_produces_a_paragraph():
    doc = _doc("Before\n\n---\n\nAfter\n")
    texts = [p.text for p in doc.paragraphs]
    assert "Before" in texts
    assert "After" in texts


def test_empty_markdown_produces_a_valid_empty_document():
    doc = _doc("")
    assert doc.paragraphs == []


_PNG_DATA_URL = (
    "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAAD"
    "UlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)


def test_chart_image_is_embedded_when_a_png_is_provided():
    doc_bytes = markdown_to_docx(
        "![Monthly Sales](chart:monthly_sales)",
        images={"chart:monthly_sales": _PNG_DATA_URL},
    )
    doc = Document(io.BytesIO(doc_bytes))
    assert len(doc.inline_shapes) == 1


def test_chart_ref_without_an_image_falls_back_to_alt_placeholder():
    doc = _doc("![Monthly Sales](chart:monthly_sales)")
    assert "[Monthly Sales]" in doc.paragraphs[0].text


def test_invalid_data_url_is_ignored_not_fatal():
    doc_bytes = markdown_to_docx(
        "![C](chart:c1)",
        images={"chart:c1": "data:image/png;base64,not-valid-b64!!!"},
    )
    doc = Document(io.BytesIO(doc_bytes))
    assert len(doc.inline_shapes) == 0
    assert "[C]" in doc.paragraphs[0].text
