from __future__ import annotations
from copy import deepcopy
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
import warnings
import zipfile

import pytest
from lxml import etree
from docx import Document

from official_doc_writer.model import DOCUMENT_TYPES, InputError, adapt_legacy, detect_heading, normalize_date, prepare_document
from official_doc_writer.generator import build_document, generate_document, safe_write
from official_doc_writer.checks import check_docx
from official_doc_writer.cli import generate_main, read_json, validate_main
from scripts.dialog_manager import DialogStep, DocumentDialogManager

ROOT = Path(__file__).resolve().parents[1]
NS = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}

@pytest.fixture
def minimal():
    return {"schema_version": "2.0", "doc_type": "通知", "title": "示例通知（虚构）",
            "body_blocks": [{"kind": "paragraph", "text": "这是用于测试的文字，不是实际发文。"}]}

@pytest.fixture
def legacy():
    return {"issuer": "示例单位", "title": "示例通知（虚构）", "body": ["一、工作安排", "测试正文。", "特此通知。"],
            "date": "2026年11月20日", "copy_to": ["示例甲单位", "示例乙单位"]}

def codes(exc): return {i.code for i in exc.value.issues}

def test_prepare_is_pure(minimal):
    original = deepcopy(minimal)
    data, _ = prepare_document(minimal)
    assert minimal == original
    assert data["signed_date"] == data["print_issuer"] == ""

@pytest.mark.parametrize("field,value", [
    ("title", ""), ("title", None), ("doc_type", "不存在的文种"), ("body_blocks", "正文不能逐字拆"),
    ("body_blocks", []), ("copy_to", "不是列表"), ("recipients", None), ("attachments", "附件名称"),
    ("mode", "final"), ("fonts", []), ("layout", []), ("user_confirmed", "yes"),
    ("signed_date", "今天"), ("signed_date", "2026-02-29"), ("title", "控制\x00字符"),
    ("fonts", {"unknown": "字体"}), ("layout", {"line_spacing_pt": True}),
    ("signature_mode", "auto_seal"), ("urgency", "平急"), ("sources", "来源"),
])
def test_bad_fields_rejected(minimal, field, value):
    minimal[field] = value
    with pytest.raises(InputError): prepare_document(minimal)

@pytest.mark.parametrize("raw", [{}, [], "not an object", None])
def test_bad_root(raw):
    with pytest.raises(InputError): prepare_document(raw)

@pytest.mark.parametrize("value,expected", [("2026-11-20", "2026年11月20日"), ("2024-02-29", "2024年2月29日"), ("2026年01月02日", "2026年1月2日"), ("", "")])
def test_dates(value, expected): assert normalize_date(value) == expected

@pytest.mark.parametrize("value", ["2025-02-29", "2026-13-01", "2026-00-01", "next Friday", "2026/01/02", "26-01-02"])
def test_bad_dates(value):
    with pytest.raises(ValueError): normalize_date(value)

@pytest.mark.parametrize("text,level", [("一、事项", 1), ("四、事项", 1), ("二十一、事项", 1), ("（三）事项", 2), ("（十二）事项", 2), ("10. 事项", 3), ("（12）事项", 4), ("1.25亿元", None), ("普通正文", None), ("时间为1.事项", None)])
def test_heading_import(text, level): assert detect_heading(text) == level

@pytest.mark.parametrize("block", [
    {"kind": "heading", "level": 5, "text": "坏标题"}, {"kind": "heading", "level": True, "text": "坏标题"},
    {"kind": "paragraph", "text": ""}, {"kind": "paragraph", "text": "正文", "execute": "cmd"},
    {"kind": "image", "path": "somewhere"}, {"kind": "table", "rows": [["a"], ["b", "c"]]},
    {"kind": "table", "rows": [[12]]}, {"kind": "table", "rows": []},
])
def test_bad_blocks(minimal, block):
    minimal["body_blocks"] = [block]
    with pytest.raises(InputError): prepare_document(minimal)

@pytest.mark.parametrize("kind", DOCUMENT_TYPES)
def test_all_ten_types_are_draft_renderable(minimal, kind):
    minimal["doc_type"] = kind
    document, report = build_document(minimal)
    assert report["status"] == "draft_generated"
    assert any(minimal["title"] == p.text for p in document.paragraphs)


def test_legacy_copy_to_and_attachments(legacy):
    legacy["attachments"] = ["示例清单"]
    payload, migration = adapt_legacy("通知", legacy)
    document, report = build_document(payload, extra_issues=migration)
    buffer = BytesIO(); document.save(buffer)
    xml = zipfile.ZipFile(buffer).read("word/document.xml").decode()
    assert "示例甲单位、示例乙单位" in xml
    assert "示例清单" in xml
    assert "附件正文" not in xml
    assert any(i["code"] == "ATTACHMENT_CONTENT_MISSING" for i in report["issues"])


def test_no_automatic_or_duplicate_closing(legacy):
    payload, _ = adapt_legacy("通知", {**legacy, "closing": "特此通知。"})
    document, _ = build_document(payload)
    assert sum(p.text == "特此通知。" for p in document.paragraphs) == 1
    payload, _ = adapt_legacy("通知", {**legacy, "body": ["用户仅提供这一段。"]})
    document, _ = build_document(payload)
    assert not any("特此通知" in p.text for p in document.paragraphs)


def test_no_fabricated_office_or_date(legacy):
    legacy.pop("date")
    payload, _ = adapt_legacy("通知", legacy)
    data, _ = prepare_document(payload)
    assert data["print_issuer"] == data["print_date"] == data["signed_date"] == ""


def test_legacy_string_body_errors(legacy):
    legacy["body"] = "正文测试"
    with pytest.raises(InputError) as exc: adapt_legacy("通知", legacy)
    assert "BODY_TYPE" in codes(exc)


def test_ambiguous_signer_blocks(legacy):
    legacy["signer"] = "某人"
    with pytest.raises(InputError) as exc: adapt_legacy("报告", legacy)
    assert "AMBIGUOUS_SIGNER" in codes(exc)


def test_signer_adapter_semantics(legacy):
    legacy["signer"] = "示例署名"
    a, _ = adapt_legacy("通知", legacy, "default")
    b, _ = adapt_legacy("通知", legacy, "alternate")
    assert a["issuer_signature"] == b["signatory"] == "示例署名"
    assert "signatory" not in a and "issuer_signature" not in b


def test_alias_conflict(legacy):
    legacy["signed_date"] = "2026年11月21日"
    with pytest.raises(InputError): adapt_legacy("通知", legacy)


def test_unknown_fields_not_silently_dropped(minimal, legacy):
    minimal["typo"] = "text"
    with pytest.raises(InputError): prepare_document(minimal)
    legacy["typo"] = "text"
    with pytest.raises(InputError): adapt_legacy("通知", legacy)


def test_material_never_auto_redhead(minimal):
    minimal["issuer"] = "示例单位"
    document, _ = build_document(minimal)
    assert not any(p.text == "示例单位文件" for p in document.paragraphs)
    assert "FF0000" not in document.element.xml


def test_canonical_does_not_reclassify_explicit_paragraph(minimal):
    minimal["body_blocks"] = [{"kind": "paragraph", "text": "四、这是用户明确指定的普通段落。"}]
    document, _ = build_document(minimal)
    assert document.paragraphs[-1].style.name == "GW Body"


def test_native_heading_sizes_page_fields_and_geometry(minimal, tmp_path):
    minimal["body_blocks"] = [{"kind": "heading", "level": n, "text": f"标题{n}"} for n in range(1, 5)] + minimal["body_blocks"]
    out = tmp_path / "test.docx"
    generate_document(minimal, out)
    report = check_docx(out)
    assert report["structure_passed"]
    assert report["counts"]["native_heading_paragraphs"] == 4
    assert not report["full_compliance_certified"]


def test_attachments_have_pages_and_shared_numbering(minimal, tmp_path):
    minimal["attachments"] = [{"title": "示例附件", "body_blocks": [{"kind": "table", "rows": [["名称", "说明"], ["示例", "测试"]]}]}]
    doc, _ = build_document(minimal)
    assert len(doc.sections) == 1
    paragraph = next(p for p in doc.paragraphs if p.text == "附件")
    assert paragraph.paragraph_format.page_break_before
    assert len(doc.tables) == 1


def test_red_rule_is_border_not_underscores(minimal):
    minimal.update(layout_profile="general", header_mode="electronic", issuer_mark="示例单位文件", doc_number="示例〔2026〕1号")
    doc, _ = build_document(minimal)
    assert '<w:bottom w:val="single" w:sz="8" w:color="FF0000"' in doc.element.xml
    assert "________" not in doc.element.xml


def test_preprinted_has_no_red_or_issuer_text(minimal):
    minimal.update(layout_profile="general", header_mode="preprinted", issuer_mark="不应印出", doc_number="示例〔2026〕1号")
    doc, _ = build_document(minimal)
    assert "FF0000" not in doc.element.xml
    assert not any(p.text == "不应印出" for p in doc.paragraphs)


def test_imprint_is_table_with_explicit_warning(minimal):
    minimal.update(copy_to=["示例机关"], print_issuer="示例印发机关", print_date="2026-11-21")
    doc, report = build_document(minimal)
    assert len(doc.tables) == 1
    assert any(i["code"] == "IMPRINT_FLOW_ONLY" for i in report["issues"])
    assert not report["full_compliance_certified"]


def test_formal_requires_confirmation_and_fields(minimal):
    minimal["mode"] = "formal"
    with pytest.raises(InputError) as exc: prepare_document(minimal)
    assert {"FORMAL_REQUIRED", "CONFIRM_REQUIRED", "FORMAL_PROFILE", "DIRECTION_REQUIRED"} <= codes(exc)


def formal_payload(minimal):
    return {**minimal, "mode": "formal", "layout_profile": "general", "header_mode": "electronic",
            "issuer": "示例机关", "issuer_mark": "示例机关文件", "doc_number": "示例〔2026〕1号", "issuer_signature": "示例机关",
            "signed_date": "2026-11-20", "recipients": ["示例单位"], "writing_direction": "downward", "user_confirmed": True}


def test_formal_missing_fonts_blocked(minimal, monkeypatch):
    import official_doc_writer.fonts as fonts
    monkeypatch.setattr(fonts, "installed_families", lambda: (frozenset(), "test empty inventory"))
    with pytest.raises(InputError) as exc: build_document(formal_payload(minimal))
    assert "FONT_MISSING" in codes(exc)


def test_formal_with_available_fonts_is_still_pending(minimal, monkeypatch):
    import official_doc_writer.fonts as fonts
    from official_doc_writer.model import DEFAULT_FONTS
    monkeypatch.setattr(fonts, "installed_families", lambda: (frozenset(DEFAULT_FONTS.values()), "test inventory (not target Word)"))
    _, report = build_document(formal_payload(minimal))
    assert report["status"] == "formal_pending_review"
    assert not report["full_compliance_certified"]


def test_formal_order_not_claimed_supported(minimal):
    payload = formal_payload(minimal); payload["doc_type"] = "命令（令）"
    with pytest.raises(InputError) as exc: prepare_document(payload)
    assert "SPECIAL_LAYOUT_UNSUPPORTED" in codes(exc)


def test_formal_upward_signatory_and_direction(minimal):
    payload = formal_payload(minimal); payload.update(doc_type="请示", writing_direction="upward")
    with pytest.raises(InputError) as exc: prepare_document(payload)
    assert "SIGNATORY_REQUIRED" in codes(exc)


def test_source_reference_validation(minimal):
    minimal["sources"] = [{"id": "S1", "title": "用户提供资料", "location": "附件第1页"}]
    minimal["facts"] = [{"id": "F1", "text": "某项事实", "source_ids": ["S9"], "status": "provided"}]
    with pytest.raises(InputError) as exc: prepare_document(minimal)
    assert "SOURCE_REFERENCE" in codes(exc)
    minimal["facts"][0]["source_ids"] = ["S1"]
    prepare_document(minimal)


def test_pending_blocks_formal(minimal):
    payload = formal_payload(minimal); payload["pending_items"] = ["待确认"]
    with pytest.raises(InputError) as exc: prepare_document(payload)
    assert "PENDING_ITEMS" in codes(exc)


def test_input_not_overwritten_and_output_protected(minimal, tmp_path):
    path = tmp_path / "safe.docx"
    generate_document(minimal, path)
    before = path.read_bytes()
    with pytest.raises(FileExistsError): generate_document(minimal, path)
    assert path.read_bytes() == before
    generate_document(minimal, path, overwrite=True)


def test_symlink_output_refused(tmp_path):
    target = tmp_path / "target.txt"; target.write_text("protected")
    link = tmp_path / "link.txt"; link.symlink_to(target)
    with pytest.raises(ValueError): safe_write(link, b"changed", overwrite=True)
    assert target.read_text() == "protected"


def test_cli_does_not_overwrite_input(minimal, tmp_path, capsys):
    path = tmp_path / "input.json"; path.write_text(json.dumps(minimal))
    before = path.read_bytes()
    assert generate_main([str(path), "-o", str(path), "--overwrite"]) == 2
    assert path.read_bytes() == before


def test_duplicate_json_keys_blocked(tmp_path):
    path = tmp_path / "duplicate.json"; path.write_text('{"title":"first","title":"last"}')
    with pytest.raises(ValueError): read_json(str(path))


def test_cli_works_from_other_directory(minimal, tmp_path):
    source = tmp_path / "input.json"; source.write_text(json.dumps(minimal), encoding="utf8")
    output = tmp_path / "output.docx"
    proc = subprocess.run([sys.executable, str(ROOT / "scripts/generate.py"), str(source), "-o", str(output)], cwd=tmp_path, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    report = json.loads(output.with_suffix(".report.json").read_text())
    assert report["docx_checks"]["structure_passed"]
    assert "这是用于测试" not in output.with_suffix(".report.json").read_text()


def test_legacy_api_both_routes_use_new_core(legacy, tmp_path):
    from scripts.generate_official_doc import create_official_document
    from document_generator import generate_document as legacy_generate
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        doc = create_official_document("通知", legacy)
        doc.save(tmp_path / "a.docx")
        legacy_generate("通知", legacy, str(tmp_path / "b.docx"))
    assert check_docx(tmp_path / "a.docx")["structure_passed"]
    assert check_docx(tmp_path / "b.docx")["structure_passed"]


def test_font_check_and_dry_run_are_read_only(monkeypatch, tmp_path, capsys):
    import scripts.install_fonts as installer
    monkeypatch.chdir(tmp_path)
    before = list(tmp_path.iterdir())
    assert installer.main(["--check"]) == 0
    assert installer.main(["--dry-run"]) == 0
    assert installer.main(["--install"]) == 2
    assert list(tmp_path.iterdir()) == before


def test_dialog_custom_dates_retained():
    d = DocumentDialogManager(); d.current_step = DialogStep.DATE
    assert d.process_user_input("custom")
    assert d.current_step == DialogStep.DATE
    d.process_user_input("2026年11月20日")
    assert d.content.date == "2026年11月20日"
    d.current_step = DialogStep.ISSUE_DATE
    d.process_user_input("different")
    assert d.current_step == DialogStep.ISSUE_DATE
    d.process_user_input("2026-11-22")
    assert d.content.issue_date == "2026年11月22日"


def test_dialog_attachment_yes_does_not_drop_names():
    d = DocumentDialogManager(); d.current_step = DialogStep.ATTACHMENT
    d.process_user_input("yes")
    assert d.current_step == DialogStep.ATTACHMENT
    d.process_user_input("附件甲\n附件乙")
    assert d.content.attachments == ["附件甲", "附件乙"]


def test_dialog_preview_confirm_completes():
    d = DocumentDialogManager(); d.content.doc_type = "通知"; d.content.title = "示例标题"; d.content.body = ["测试内容"]
    d.current_step = DialogStep.PREVIEW
    assert d.process_user_input("confirm") is False
    assert d.current_step == DialogStep.COMPLETE and d.user_confirmed
    doc, _ = build_document(d.get_document_content())
    assert doc.paragraphs[-1].text == "测试内容"


def test_dialog_edit_preserves_other_fields_and_back():
    d = DocumentDialogManager(); d.content.doc_type = "通知"; d.content.body = ["保留正文"]
    d.current_step = DialogStep.PREVIEW
    d.process_user_input("edit title 新标题")
    assert d.content.title == "新标题" and d.content.body == ["保留正文"]
    d.current_step = DialogStep.TITLE
    d.process_user_input("关于测试的通知")
    assert d.content.title == "关于测试的通知"
    d.process_user_input("back")
    assert d.current_step == DialogStep.TITLE


def test_dialog_no_default_office_or_date():
    d = DocumentDialogManager(); d.content.issuer = "示例机关"
    d.current_step = DialogStep.ISSUER_OFFICE; d.process_user_input("")
    assert not d.content.issuer_office
    d.current_step = DialogStep.DATE; d.process_user_input("skip")
    assert not d.content.date
    assert not any("user_input" in row for row in d.dialog_history)


def test_dialog_cancel_and_invalid_input():
    d = DocumentDialogManager(); d.current_step = DialogStep.DOC_TYPE
    assert d.process_user_input("unknown") and d.current_step == DialogStep.DOC_TYPE
    assert d.process_user_input("cancel") is False
    assert d.current_step == DialogStep.CANCELLED


def test_smart_prompts_mark_fictitious_and_no_title_duplication():
    from scripts.smart_prompts import SmartPromptSystem
    hints = SmartPromptSystem()
    assert hints.generate_sample_content("通知").startswith("【虚构示例")
    assert hints.suggest_title("通知", "单位", "关于检查的通知") == "关于检查的通知"
    with pytest.raises(ValueError): hints.suggest_doc_number("", 2026, 1)


def test_headings_do_not_inherit_italic(minimal):
    doc, _ = build_document(minimal)
    for level in range(1, 5):
        assert doc.styles[f"Heading {level}"].font.italic is False
        assert doc.styles[f"Heading {level}"].font.bold is False


def test_upward_red_line_has_zero_indents(minimal):
    minimal.update(layout_profile="general", header_mode="electronic", issuer_mark="示例机关文件", doc_number="示例〔2026〕1号", signatory="示例甲")
    doc, _ = build_document(minimal)
    rule = next(p for p in doc.paragraphs if 'w:color="FF0000"' in p._p.xml and '<w:pBdr>' in p._p.xml)
    assert rule.paragraph_format.left_indent.pt == rule.paragraph_format.right_indent.pt == 0


def test_closing_is_kept_with_preceding_body(minimal):
    minimal["body_blocks"].append({"kind": "paragraph", "text": "特此通知。"})
    doc, _ = build_document(minimal)
    assert doc.paragraphs[-2].paragraph_format.keep_with_next is True


def test_schema_examples_validate():
    import jsonschema
    schema = json.loads((ROOT / "schemas/document.schema.json").read_text())
    for path in (ROOT / "examples").glob("*.json"):
        if path.name.startswith("legacy"): continue
        payload = json.loads(path.read_text())
        jsonschema.validate(payload, schema)
        prepare_document(payload)


def test_upward_opinion_dialog_collects_signatory():
    d = DocumentDialogManager()
    d.content.doc_type = "意见"
    d.writing_direction = "upward"
    d.header_mode = "electronic"
    d.current_step = DialogStep.URGENCY_LEVEL
    d.process_user_input("none")
    assert d.current_step == DialogStep.SIGNER
