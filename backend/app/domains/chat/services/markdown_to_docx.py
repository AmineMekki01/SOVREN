"""Markdown -> Word document conversion, for the chat "download report as
Word" export.

Walks mistune's AST directly rather than round-tripping through HTML --
python-docx has no markdown or HTML importer. Headings become real Word
heading styles (not just bold text) so Word's own Navigation Pane, and a
Table of Contents field the user inserts, both work on the exported file.
"""

import base64
import io

import mistune
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt

_MARKDOWN = mistune.create_markdown(renderer=None, plugins=["table", "strikethrough"])

_HYPERLINK_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink"
_LIST_INDENT_PT = 18
_IMAGE_WIDTH = Inches(6.0)


def markdown_to_docx(markdown_text: str, images: dict[str, str] | None = None) -> bytes:
    """Convert markdown to a Word file, embedding `images` for matching srcs.

    `images` maps a markdown image src (for example `chart:monthly_sales`) to an
    image data URL. The caller renders charts client-side and sends the PNGs so
    sandbox-produced figures land inside the document instead of dead refs.
    """
    doc = Document()
    for node in _MARKDOWN(markdown_text):
        _render_block(doc, node, images=images)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _decode_data_url(data_url: str | None) -> bytes | None:
    """Return the decoded bytes of an image data URL, or None when unusable."""
    if not data_url or not data_url.startswith("data:image/"):
        return None
    try:
        _, b64 = data_url.split(",", 1)
        return base64.b64decode(b64, validate=True)
    except Exception:
        return None


def _render_block(doc: Document, node: dict, images: dict[str, str] | None = None, list_depth: int = 0) -> None:
    node_type = node.get("type")
    if node_type == "heading":
        level = node.get("attrs", {}).get("level", 1)
        style = f"Heading {min(max(level, 1), 9)}"
        p = doc.add_paragraph(style=style)
        _render_inline_children(p, node.get("children", []), images=images)
    elif node_type == "paragraph":
        p = doc.add_paragraph()
        _render_inline_children(p, node.get("children", []), images=images)
    elif node_type == "list":
        ordered = node.get("attrs", {}).get("ordered", False)
        style = "List Number" if ordered else "List Bullet"
        for item in node.get("children", []):
            _render_list_item(doc, item, style, list_depth, images)
    elif node_type == "table":
        _render_table(doc, node)
    elif node_type == "block_quote":
        for child in node.get("children", []):
            _render_block(doc, child, images, list_depth)
    elif node_type == "thematic_break":
        doc.add_paragraph("_" * 40)
    elif node_type == "block_code":
        p = doc.add_paragraph()
        run = p.add_run(node.get("raw", ""))
        run.font.name = "Consolas"


def _render_list_item(doc: Document, item: dict, style: str, depth: int, images: dict[str, str] | None = None) -> None:
    for child in item.get("children", []):
        child_type = child.get("type")
        if child_type == "block_text":
            p = doc.add_paragraph(style=style)
            p.paragraph_format.left_indent = Pt(_LIST_INDENT_PT * depth)
            _render_inline_children(p, child.get("children", []), images=images)
        elif child_type == "list":
            ordered = child.get("attrs", {}).get("ordered", False)
            nested_style = "List Number" if ordered else "List Bullet"
            for nested_item in child.get("children", []):
                _render_list_item(doc, nested_item, nested_style, depth + 1, images)
        else:
            _render_block(doc, child, images, depth)


def _render_table(doc: Document, node: dict) -> None:
    head = next((c for c in node["children"] if c["type"] == "table_head"), None)
    body = next((c for c in node["children"] if c["type"] == "table_body"), None)
    if head is None:
        return
    n_cols = len(head["children"])
    n_rows = 1 + (len(body["children"]) if body else 0)
    if n_cols == 0 or n_rows == 0:
        return
    table = doc.add_table(rows=n_rows, cols=n_cols)
    table.style = "Light Grid Accent 1"
    for col_idx, cell in enumerate(head["children"]):
        p = table.rows[0].cells[col_idx].paragraphs[0]
        _render_inline_children(p, cell.get("children", []), bold=True)
    if body:
        for row_idx, row in enumerate(body["children"], start=1):
            for col_idx, cell in enumerate(row.get("children", [])):
                p = table.rows[row_idx].cells[col_idx].paragraphs[0]
                _render_inline_children(p, cell.get("children", []))


def _render_inline_children(paragraph, children: list[dict], bold: bool = False, italic: bool = False, images: dict[str, str] | None = None) -> None:
    for node in children:
        _render_inline(paragraph, node, bold, italic, images)


def _render_inline(paragraph, node: dict, bold: bool, italic: bool, images: dict[str, str] | None = None) -> None:
    node_type = node.get("type")
    if node_type == "text":
        run = paragraph.add_run(node.get("raw", ""))
        run.bold = bold
        run.italic = italic
    elif node_type == "strong":
        _render_inline_children(paragraph, node.get("children", []), bold=True, italic=italic, images=images)
    elif node_type == "emphasis":
        _render_inline_children(paragraph, node.get("children", []), bold=bold, italic=True, images=images)
    elif node_type == "image":
        url = node.get("attrs", {}).get("url", "")
        alt = "".join(_flatten_text(c) for c in node.get("children", []))
        image_bytes = _decode_data_url((images or {}).get(url))
        if image_bytes:
            paragraph.add_run().add_picture(io.BytesIO(image_bytes), width=_IMAGE_WIDTH)
        else:
            placeholder = paragraph.add_run(f"[{alt}]" if alt else "[image]")
            placeholder.italic = True
    elif node_type == "strikethrough":
        for child in node.get("children", []):
            run = paragraph.add_run(_flatten_text(child))
            run.bold = bold
            run.italic = italic
            run.font.strike = True
    elif node_type == "codespan":
        run = paragraph.add_run(node.get("raw", ""))
        run.font.name = "Consolas"
    elif node_type == "link":
        text = "".join(_flatten_text(c) for c in node.get("children", [])) or node["attrs"]["url"]
        _add_hyperlink(paragraph, node["attrs"]["url"], text)
    elif node_type in ("softbreak", "linebreak"):
        paragraph.add_run().add_break()


def _flatten_text(node: dict) -> str:
    if node.get("type") == "text":
        return node.get("raw", "")
    return "".join(_flatten_text(c) for c in node.get("children", []))


def _add_hyperlink(paragraph, url: str, text: str) -> None:
    """python-docx has no hyperlink API -- add the external relationship,
    then build the <w:hyperlink> run through the low-level oxml API."""
    part = paragraph.part
    r_id = part.relate_to(url, _HYPERLINK_REL, is_external=True)

    hyperlink = OxmlElement("w:hyperlink")
    hyperlink.set(qn("r:id"), r_id)

    run = OxmlElement("w:r")
    r_pr = OxmlElement("w:rPr")
    color = OxmlElement("w:color")
    color.set(qn("w:val"), "2563EB")
    r_pr.append(color)
    underline = OxmlElement("w:u")
    underline.set(qn("w:val"), "single")
    r_pr.append(underline)
    run.append(r_pr)

    text_el = OxmlElement("w:t")
    text_el.text = text
    run.append(text_el)
    hyperlink.append(run)
    paragraph._p.append(hyperlink)
