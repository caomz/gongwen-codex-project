"""Deterministic DOCX rendering from validated facts. No automatic content writing."""
from __future__ import annotations

from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from typing import Any

from docx import Document
from docx.document import Document as DocumentObject
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK, WD_LINE_SPACING, WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Mm, Pt, RGBColor

from .fonts import inspect_fonts, font_issues
from .model import InputError, Issue, MANUAL_CHECKS, prepare_document

PAGE_MM = {"width": 210, "height": 297, "top": 37, "bottom": 35, "left": 28, "right": 26}
BODY_WIDTH_PT = 156 / 25.4 * 72


def _element(tag: str, **attrs: Any):
    element = OxmlElement("w:" + tag)
    for key, value in attrs.items(): element.set(qn("w:" + key), str(value))
    return element


def _set_font(target, name: str, size: float, bold: bool = False, color: str = "000000") -> None:
    target.font.name = name
    target.font.size = Pt(size)
    target.font.bold = bold
    target.font.italic = False
    target.font.underline = False
    target.font.color.rgb = RGBColor.from_string(color)
    rpr = target._element.get_or_add_rPr()
    fonts = rpr.find(qn("w:rFonts"))
    if fonts is None:
        fonts = _element("rFonts")
        rpr.insert(0, fonts)
    for key in ("ascii", "hAnsi", "eastAsia", "cs"): fonts.set(qn("w:" + key), name)
    for key in ("asciiTheme", "hAnsiTheme", "eastAsiaTheme", "cstheme", "csTheme"):
        fonts.attrib.pop(qn("w:" + key), None)


def _no_grid(paragraph) -> None:
    ppr = paragraph._p.get_or_add_pPr()
    old = ppr.find(qn("w:snapToGrid"))
    if old is not None: ppr.remove(old)
    ppr.append(_element("snapToGrid", val=0))
    for name in ("autoSpaceDE", "autoSpaceDN"):
        old = ppr.find(qn("w:" + name))
        if old is not None: ppr.remove(old)
        ppr.append(_element(name, val=0))


def _pformat(paragraph, line: float = 28, first: float = 0, keep: bool = False) -> None:
    pf = paragraph.paragraph_format
    pf.space_before = Pt(0)
    pf.space_after = Pt(0)
    pf.line_spacing_rule = WD_LINE_SPACING.EXACTLY
    pf.line_spacing = Pt(line)
    pf.first_line_indent = Pt(first)
    pf.keep_together = False
    pf.keep_with_next = keep
    pf.widow_control = True
    _no_grid(paragraph)


def _paragraph(doc, text: str = "", style: str = "GW Body", line: float = 28, first: float = 0, keep: bool = False):
    p = doc.add_paragraph(style=style)
    _pformat(p, line, first, keep)
    if text: p.add_run(text)
    return p


def _border(paragraph, edge: str, size_eighth_pt: int, color: str = "000000", space: int = 0) -> None:
    ppr = paragraph._p.get_or_add_pPr()
    borders = ppr.find(qn("w:pBdr"))
    if borders is None:
        borders = _element("pBdr")
        ppr.append(borders)
    borders.append(_element(edge, val="single", sz=size_eighth_pt, color=color, space=space))


def _styles(doc, fonts: dict[str, str], line: float) -> None:
    base = doc.styles["Normal"]
    _set_font(base, fonts["body"], 16)
    base.paragraph_format.space_before = Pt(0)
    base.paragraph_format.space_after = Pt(0)
    base.paragraph_format.line_spacing = Pt(line)
    specs = {"GW Body": ("body", 16), "GW Title": ("title", 22), "GW Issuer": ("title", 26),
             "GW Meta": ("body", 16), "GW Imprint": ("body", 14), "GW Page": ("page", 14),
             "GW Attachment Label": ("heading1", 16), "GW Table": ("body", 14)}
    for name, (role, size) in specs.items():
        style = doc.styles.add_style(name, WD_STYLE_TYPE.PARAGRAPH)
        style.base_style = base
        _set_font(style, fonts[role], size)
        style.paragraph_format.space_after = Pt(0)
    for level in range(1, 5):
        style = doc.styles[f"Heading {level}"]
        style.base_style = base
        role = "heading1" if level == 1 else ("heading2" if level == 2 else "body")
        _set_font(style, fonts[role], 16)
        style.paragraph_format.space_before = Pt(0)
        style.paragraph_format.space_after = Pt(0)
        style.paragraph_format.keep_with_next = True
        ppr = style.element.get_or_add_pPr()
        outline = ppr.find(qn("w:outlineLvl"))
        if outline is None: ppr.append(_element("outlineLvl", val=level - 1))
        else: outline.set(qn("w:val"), str(level - 1))


def _page_numbers(doc, fonts: dict[str, str]) -> None:
    doc.settings.odd_and_even_pages_header_footer = True
    section = doc.sections[0]
    section.footer_distance = Mm(20)
    section.header_distance = Mm(12)
    section.different_first_page_header_footer = False
    for footer, alignment in ((section.footer, WD_ALIGN_PARAGRAPH.RIGHT), (section.even_page_footer, WD_ALIGN_PARAGRAPH.LEFT)):
        p = footer.paragraphs[0]
        p.style = doc.styles["GW Page"]
        _pformat(p, line=18)
        p.alignment = alignment
        p.paragraph_format.left_indent = Pt(14)
        p.paragraph_format.right_indent = Pt(14)
        _set_font(p.add_run("— "), fonts["page"], 14)
        begin = p.add_run(); begin._r.append(_element("fldChar", fldCharType="begin"))
        instruction = p.add_run()
        instr = _element("instrText"); instr.set(qn("xml:space"), "preserve"); instr.text = " PAGE "
        instruction._r.append(instr)
        separate = p.add_run(); separate._r.append(_element("fldChar", fldCharType="separate"))
        cached = p.add_run("1" if alignment == WD_ALIGN_PARAGRAPH.RIGHT else "2")
        _set_font(cached, fonts["page"], 14)
        end = p.add_run(); end._r.append(_element("fldChar", fldCharType="end"))
        _set_font(p.add_run(" —"), fonts["page"], 14)
    settings = doc.settings.element
    update = settings.find(qn("w:updateFields"))
    if update is None: settings.append(_element("updateFields", val="true"))
    else: update.set(qn("w:val"), "true")


def _header(doc, data: dict, fonts: dict) -> None:
    line = data["layout"]["line_spacing_pt"]
    label_lines = 0
    for text, role in ((data["copy_number"], "body"),
                       ((data["secret_level"] + ("★" + data["secret_period"] if data["secret_period"] else "")) if data["secret_level"] else "", "heading1"),
                       (data["urgency"], "heading1")):
        if text:
            p = _paragraph(doc, style="GW Meta", line=line, keep=True)
            _set_font(p.add_run(text), fonts[role], 16)
            label_lines += 1
    mode = data["header_mode"]
    if mode == "none":
        return
    p = _paragraph(doc, style="GW Issuer", line=max(36, data["layout"]["issuer_size_pt"] * 1.25), keep=True)
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(max(0, 35 / 25.4 * 72 - label_lines * line))
    if mode == "electronic":
        _set_font(p.add_run(data["issuer_mark"]), fonts["title"], data["layout"]["issuer_size_pt"], color="FF0000")
    p = _paragraph(doc, style="GW Meta", line=line, keep=True)
    p.paragraph_format.space_before = Pt(2 * line)
    if data["signatory"]:
        p.paragraph_format.left_indent = Pt(16)
        p.paragraph_format.right_indent = Pt(16)
        p.paragraph_format.tab_stops.add_tab_stop(Pt(BODY_WIDTH_PT - 32), WD_TAB_ALIGNMENT.RIGHT)
        p.add_run(data["doc_number"] + "\t签发人：")
        _set_font(p.add_run(data["signatory"]), fonts["heading2"], 16)
    else:
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.add_run(data["doc_number"])
    # Separate unindented paragraph: a signatory's left/right indents must
    # never shorten the red separator below the full 156 mm body width.
    rule = _paragraph(doc, style="GW Meta", line=1, keep=True)
    rule.paragraph_format.left_indent = Pt(0)
    rule.paragraph_format.right_indent = Pt(0)
    rule.paragraph_format.space_before = Mm(4)
    if mode == "electronic":
        _border(rule, "bottom", 8, "FF0000")


def _table(doc, block: dict, fonts: dict) -> None:
    rows = block["rows"]
    table = doc.add_table(rows=len(rows), cols=len(rows[0]))
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    table.style = "Table Grid"
    for column in table.columns: column.width = Mm(156 / len(rows[0]))
    for i, values in enumerate(rows):
        row = table.rows[i]
        row._tr.get_or_add_trPr().append(_element("cantSplit"))
        if i == 0 and block.get("header", True):
            row._tr.get_or_add_trPr().append(_element("tblHeader", val=1))
        for cell, text in zip(row.cells, values):
            cell.width = Mm(156 / len(rows[0]))
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            p = cell.paragraphs[0]
            p.style = doc.styles["GW Table"]
            _pformat(p, line=22)
            _set_font(p.add_run(text), fonts["body"], 14, bold=(i == 0 and block.get("header", True)))
    # Separate tables from following body without manufacturing visible text.
    p = _paragraph(doc, line=4)
    p.paragraph_format.keep_with_next = True


def _body(doc, blocks: list, fonts: dict, line: float) -> None:
    for block in blocks:
        if block["kind"] == "table":
            _table(doc, block, fonts)
        else:
            heading = block["kind"] == "heading"
            p = _paragraph(doc, block["text"], f"Heading {block['level']}" if heading else "GW Body", line, first=32, keep=heading)
            p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
            if heading: p.paragraph_format.keep_together = True


def _attachment_notes(doc, attachments: list, line: float) -> None:
    for i, item in enumerate(attachments, 1):
        label = ("附件：" if i == 1 else "") + (f"{i}. " if len(attachments) > 1 else "")
        p = _paragraph(doc, label + item["title"], line=line, keep=True)
        # Title continuation aligns after the label (not simply at left margin).
        label_width = 48 + (24 if len(attachments) > 1 else 0)
        p.paragraph_format.left_indent = Pt(32 + label_width)
        p.paragraph_format.first_line_indent = Pt(-label_width if i == 1 else -24)
        if i == 1: p.paragraph_format.space_before = Pt(line)


def _signature(doc, data: dict, line: float) -> None:
    signature, signed_date = data["issuer_signature"], data["signed_date"]
    if not signature and not signed_date:
        return
    # Keep the final body/attachment paragraph with the signature group where feasible.
    if doc.paragraphs:
        doc.paragraphs[-1].paragraph_format.keep_with_next = True
    date_width = sum(16 if ord(c) > 127 else 8 for c in signed_date)
    sig_width = sum(16 if ord(c) > 127 else 8 for c in signature)
    if data["signature_mode"] == "seal_space":
        date_right = 64
        signature_right = max(32, 64 + (date_width - sig_width) / 2)
    else:
        # Unsealed: date starts two characters to the right of the signature,
        # or the longer date is right-aligned two characters from the edge.
        date_right = 32 if date_width > max(0, sig_width - 32) else 32 + sig_width - 32 - date_width
        signature_right = 64 + date_width - sig_width if date_right == 32 else 32
    if signature:
        p = _paragraph(doc, signature, line=line, keep=bool(signed_date))
        p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        p.paragraph_format.right_indent = Pt(max(0, signature_right))
        p.paragraph_format.space_before = Pt(line)
        p.paragraph_format.keep_together = True
    if signed_date:
        p = _paragraph(doc, signed_date, line=line, keep=bool(data["note"]))
        p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        p.paragraph_format.right_indent = Pt(date_right)
        p.paragraph_format.keep_together = True
        if not signature: p.paragraph_format.space_before = Pt(line)


def _imprint(doc, data: dict) -> None:
    if not (data["copy_to"] or data["print_issuer"] or data["print_date"]):
        return
    table = doc.add_table(rows=1 + bool(data["copy_to"] and (data["print_issuer"] or data["print_date"])), cols=1)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    table.columns[0].width = Mm(156)
    properties = table._tbl.tblPr
    borders = _element("tblBorders")
    for edge, size in (("top", 8), ("bottom", 8), ("insideH", 6)):
        borders.append(_element(edge, val="single", sz=size, color="000000"))
    for edge in ("left", "right", "insideV"):
        borders.append(_element(edge, val="nil"))
    properties.append(borders)
    margins = _element("tblCellMar")
    for edge, value in (("left", 0), ("right", 0), ("top", 0), ("bottom", 0)):
        margins.append(_element(edge, w=value, type="dxa"))
    properties.append(margins)
    for row in table.rows:
        row._tr.get_or_add_trPr().append(_element("cantSplit"))
        row.cells[0].width = Mm(156)
        p = row.cells[0].paragraphs[0]
        p.style = doc.styles["GW Imprint"]
        _pformat(p, line=22, keep=True)
        p.paragraph_format.left_indent = Pt(14)
        p.paragraph_format.right_indent = Pt(14)
    index = 0
    if data["copy_to"]:
        p = table.rows[0].cells[0].paragraphs[0]
        p.paragraph_format.left_indent = Pt(56)
        p.paragraph_format.first_line_indent = Pt(-42)
        text = "、".join(data["copy_to"])
        p.add_run("抄送：" + text + ("" if text.endswith("。") else "。"))
        index = 1
    if data["print_issuer"] or data["print_date"]:
        p = table.rows[index if data["copy_to"] else 0].cells[0].paragraphs[0]
        p.paragraph_format.tab_stops.add_tab_stop(Pt(BODY_WIDTH_PT - 28), WD_TAB_ALIGNMENT.RIGHT)
        p.add_run(data["print_issuer"] + "\t" + (data["print_date"] + "印发" if data["print_date"] else ""))
    table.rows[-1].cells[0].paragraphs[-1].paragraph_format.keep_with_next = False


def build_document(raw: dict, *, extra_issues: list[Issue] | None = None) -> tuple[DocumentObject, dict]:
    """Validate and render to memory. Formal mode blocks missing/nonstandard fonts."""
    data, issues = prepare_document(raw)
    issues = list(extra_issues or []) + issues
    font_report = inspect_fonts(data["fonts"])
    issues += font_issues(font_report, data["mode"] == "formal")
    if any(i.severity == "error" for i in issues):
        raise InputError(issues)
    fonts = {role: item["resolved"] or item["requested"] for role, item in font_report["fonts"].items()}
    doc = Document()
    section = doc.sections[0]
    section.page_width, section.page_height = Mm(210), Mm(297)
    section.top_margin, section.bottom_margin = Mm(37), Mm(35)
    section.left_margin, section.right_margin = Mm(28), Mm(26)
    # Eliminate template docGrid ambiguity; this implementation uses explicit line spacing.
    for grid in list(section._sectPr.findall(qn("w:docGrid"))): section._sectPr.remove(grid)
    line = data["layout"]["line_spacing_pt"]
    _styles(doc, fonts, line)
    _page_numbers(doc, fonts)
    _header(doc, data, fonts)
    title = _paragraph(doc, data["title"], "GW Title", line=32, keep=True)
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    title.paragraph_format.keep_together = True
    title.paragraph_format.space_before = Pt(2 * line if data["header_mode"] != "none" else 0)
    title.paragraph_format.space_after = Pt(line)
    if data["recipients"]:
        recipient = "、".join(data["recipients"])
        _paragraph(doc, recipient + ("" if recipient.endswith(("：", ":")) else "："), line=line, keep=True)
    _body(doc, data["body_blocks"], fonts, line)
    # Keep a conventional short closing with the preceding substantive
    # paragraph. This is pagination only: no closing is inserted or rewritten.
    endings = {"特此通知。", "妥否，请批示。", "特此报告。", "请予研究函复。", "特此通报。", "以上报告，请审阅。"}
    if len(doc.paragraphs) > 1 and doc.paragraphs[-1].text.strip() in endings:
        doc.paragraphs[-2].paragraph_format.keep_with_next = True
    if doc.paragraphs and (data["attachments"] or data["issuer_signature"] or data["signed_date"]):
        doc.paragraphs[-1].paragraph_format.keep_with_next = True
    _attachment_notes(doc, data["attachments"], line)
    _signature(doc, data, line)
    if data["note"]:
        note = data["note"]
        _paragraph(doc, note if note.startswith("（") and note.endswith("）") else "（" + note + "）", line=line, first=32)
    for i, attachment in enumerate(data["attachments"], 1):
        if "body_blocks" not in attachment:
            continue
        label = _paragraph(doc, "附件" + (str(i) if len(data["attachments"]) > 1 else ""), "GW Attachment Label", line=line, keep=True)
        label.paragraph_format.page_break_before = True
        title = _paragraph(doc, attachment["title"], "GW Title", line=32, keep=True)
        title.alignment = WD_ALIGN_PARAGRAPH.CENTER
        title.paragraph_format.space_before = Pt(line)
        title.paragraph_format.space_after = Pt(line)
        _body(doc, attachment["body_blocks"], fonts, line)
    _imprint(doc, data)
    props = doc.core_properties
    props.author = ""
    props.last_modified_by = ""
    props.title = data["title"]
    props.subject = "公文草稿" if data["mode"] == "draft" else "正式排版待人工验收"
    props.comments = "Generated locally; no claim of full standards compliance."
    report = {
        "version": "2.0.1+outcome.1", "status": "draft_generated" if data["mode"] == "draft" else "formal_pending_review",
        "normalized_document_sha256": sha256(json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")).hexdigest(),
        "normalization_version": "official-doc-writer/2.0.1/canonical-json-v1",
        "issues": [i.to_dict() for i in issues], "fonts": font_report,
        "manual_checks": MANUAL_CHECKS, "full_compliance_certified": False,
        "content_policy": "仅排版用户提供的文字；不自动补日期、机关、结尾、事实或附件内容。",
    }
    return doc, report


from .files import safe_write


def generate_document(raw: dict, output_path: str | Path, *, overwrite: bool = False, extra_issues: list[Issue] | None = None) -> dict:
    output = Path(output_path)
    if output.suffix.lower() != ".docx":
        raise ValueError("输出文件必须使用.docx扩展名")
    doc, report = build_document(raw, extra_issues=extra_issues)
    buffer = BytesIO()
    doc.save(buffer)
    content = buffer.getvalue()
    safe_write(output, content, overwrite=overwrite)
    report["output_sha256"] = sha256(content).hexdigest()
    return report
