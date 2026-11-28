"""Single, versioned input contract. No networking, text invention, or file writes."""
from __future__ import annotations

from copy import deepcopy
from dataclasses import asdict, dataclass
from datetime import date
import re
from typing import Any

SCHEMA_VERSION = "2.0"
DOCUMENT_TYPES = ("通知", "报告", "请示", "函", "通报", "纪要", "决定", "意见", "批复", "命令（令）")
TYPE_ALIASES = {"命令": "命令（令）", "命令(令)": "命令（令）", "令": "命令（令）"}
DEFAULT_FONTS = {"title": "方正小标宋_GBK", "body": "仿宋", "heading1": "黑体", "heading2": "楷体", "page": "宋体"}
ALLOWED_FIELDS = {
    "schema_version", "doc_type", "mode", "layout_profile", "header_mode", "writing_direction",
    "issuer", "issuer_mark", "issuer_signature", "signatory", "doc_number", "recipients", "title",
    "signed_date", "body_blocks", "attachments", "copy_to", "print_issuer", "print_date", "note",
    "copy_number", "secret_level", "secret_period", "urgency", "sources", "facts", "pending_items",
    "user_confirmed", "fonts", "layout", "signature_mode",
}
TEXT_FIELDS = ("issuer", "issuer_mark", "issuer_signature", "signatory", "doc_number", "title", "note",
               "copy_number", "secret_level", "secret_period", "urgency", "signed_date", "print_issuer", "print_date")
MANUAL_CHECKS = [
    "在实际 Word/WPS 中更新页码域并检查全部页面、字体命中及打印结果。",
    "核对标题回行、首页有正文、一般22行×28字及特殊情况下的调整；28磅是默认实施参数，不是标准原文。",
    "核对版头标志位置、红线与文字间距；预印纸套打须与实际纸张逐项对位。",
    "存在版记时，需人工将其末条分隔线定位至末页版心下边缘；本版只保证连续排版，不自动贴底。",
    "核对署名日期与正文衔接、印章位置；软件不生成印章，也不代替签发审批。",
    "核对附件内容、事实来源、文种与行文关系；来源编号存在不等于事实已经核验。",
    "特定信函/命令/纪要版式、联合行文、横向附件和实体印制装订不属于本版自动验收范围。",
]

@dataclass(frozen=True)
class Issue:
    severity: str
    code: str
    field: str
    message: str

    def to_dict(self) -> dict[str, str]:
        return asdict(self)


class InputError(ValueError):
    def __init__(self, issues: list[Issue]):
        self.issues = issues
        super().__init__("; ".join(f"{i.field}: {i.message}" for i in issues if i.severity == "error"))


def normalize_type(value: str) -> str:
    return TYPE_ALIASES.get(value, value)


def normalize_date(value: str) -> str:
    """Accept ISO or unambiguous Chinese calendar dates. Never infer a date."""
    if not isinstance(value, str):
        raise ValueError("日期必须是字符串")
    if not value:
        return ""
    match = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", value) or re.fullmatch(r"(\d{4})年(\d{1,2})月(\d{1,2})日", value)
    if not match:
        raise ValueError("日期须为YYYY-MM-DD或YYYY年M月D日，不接受相对日期")
    parsed = date(*(int(v) for v in match.groups()))
    return f"{parsed.year}年{parsed.month}月{parsed.day}日"


def detect_heading(text: str) -> int | None:
    """Only used for legacy paragraph lists. Explicit v2 blocks are never reclassified."""
    patterns = [r"^[一二三四五六七八九十百千万零〇]+、\S", r"^（[一二三四五六七八九十百千万零〇]+）\S",
                r"^\d+\.(?!\d)\s*\S", r"^（\d+）\S"]
    for level, pattern in enumerate(patterns, 1):
        if re.match(pattern, text):
            return level
    return None


def legacy_blocks(body: Any) -> list[dict[str, Any]]:
    if not isinstance(body, list) or not all(isinstance(t, str) for t in body):
        raise InputError([Issue("error", "BODY_TYPE", "body", "旧版body必须为字符串列表，不能传入单个字符串")])
    result = []
    for text in body:
        level = detect_heading(text)
        result.append({"kind": "heading", "level": level, "text": text} if level else {"kind": "paragraph", "text": text})
    return result


def adapt_legacy(doc_type: str, content: dict[str, Any], origin: str = "default") -> tuple[dict[str, Any], list[Issue]]:
    """Resolve the two original APIs' different signer meanings, explicitly."""
    if not isinstance(content, dict):
        raise InputError([Issue("error", "ROOT_TYPE", "$", "输入必须为对象")])
    if "schema_version" in content:
        payload = deepcopy(content)
        if payload.get("doc_type", doc_type) != normalize_type(doc_type):
            raise InputError([Issue("error", "TYPE_CONFLICT", "doc_type", "调用参数与数据中的文种不一致")])
        payload.setdefault("doc_type", normalize_type(doc_type))
        return payload, []
    issues = [Issue("warning", "LEGACY_INPUT", "$", "已转换旧版字段；建议迁移至schema_version=2.0")]
    dt = normalize_type(doc_type)
    payload: dict[str, Any] = {"schema_version": SCHEMA_VERSION, "doc_type": dt, "mode": "draft",
                              "layout_profile": "general", "header_mode": "electronic" if content.get("issuer") else "none"}
    passthrough = ALLOWED_FIELDS - {"schema_version", "doc_type", "body_blocks", "attachments", "copy_to", "recipients"}
    for key in passthrough:
        if key in content and content[key] is not None:
            payload[key] = deepcopy(content[key])
    mapping = {"date": "signed_date", "issuer_office": "print_issuer", "issue_date": "print_date",
               "print_org": "print_issuer", "classification": "secret_level", "classification_period": "secret_period",
               "urgency_level": "urgency", "notes": "note"}
    for old, new in mapping.items():
        value = content.get(old)
        if value is not None:
            if new in payload and payload[new] != value:
                raise InputError([Issue("error", "ALIAS_CONFLICT", old, "新旧字段值冲突，请只保留新字段")])
            payload[new] = deepcopy(value)
    if "body_blocks" in content and "body" in content:
        raise InputError([Issue("error", "ALIAS_CONFLICT", "body", "body与body_blocks不可同时提供")])
    payload["body_blocks"] = deepcopy(content["body_blocks"]) if "body_blocks" in content else legacy_blocks(content.get("body", []))
    # Preserve old minutes input without inventing attendance, dates or meeting facts.
    if dt == "纪要":
        prefix = []
        for key in ("time_location", "overview"):
            if content.get(key):
                prefix.append({"kind": "paragraph", "text": content[key]})
        for key, label in (("attendees", "出席"), ("absent", "请假")):
            if content.get(key):
                prefix.append({"kind": "paragraph", "text": f"{label}：{content[key]}"})
        payload["body_blocks"] = prefix + payload["body_blocks"]
        if not payload.get("title") and content.get("meeting_name"):
            payload["title"] = content["meeting_name"] + "纪要"
    if "recipient" in content and "recipients" in content:
        raise InputError([Issue("error", "ALIAS_CONFLICT", "recipient", "recipient与recipients不可同时提供")])
    for new, old in (("recipients", "recipient"), ("copy_to", "copy_to")):
        value = content.get(new, content.get(old, []))
        payload[new] = [value] if isinstance(value, str) and value else ([] if value is None or value == "" else deepcopy(value))
    if "attachment" in content and "attachments" in content:
        raise InputError([Issue("error", "ALIAS_CONFLICT", "attachment", "attachment与attachments不可同时提供")])
    attachments = content.get("attachments", content.get("attachment", []))
    if isinstance(attachments, str):
        attachments = [attachments] if attachments else []
    if attachments is None:
        attachments = []
    if not isinstance(attachments, list):
        raise InputError([Issue("error", "ATTACHMENT_TYPE", "attachments", "附件须为列表")])
    payload["attachments"] = [{"title": a} if isinstance(a, str) else deepcopy(a) for a in attachments]
    signer = content.get("signer")
    if signer:
        target = "signatory" if origin == "alternate" else "issuer_signature"
        if origin == "default" and dt in ("报告", "请示"):
            raise InputError([Issue("error", "AMBIGUOUS_SIGNER", "signer", "旧版上行文signer含义不明，请改用signatory（个人）或issuer_signature（机关）")])
        if target in payload and payload[target] != signer:
            raise InputError([Issue("error", "ALIAS_CONFLICT", "signer", "signer与新字段冲突")])
        payload[target] = signer
        issues.append(Issue("warning", "SIGNER_MIGRATED", "signer", f"按旧入口语义映射为{target}，请核对"))
    if "writing_direction" not in payload:
        payload["writing_direction"] = "upward" if dt in ("报告", "请示") else "unspecified"
    if payload.get("issuer") and not payload.get("issuer_mark") and payload.get("header_mode") == "electronic":
        payload["issuer_mark"] = payload["issuer"] + "文件"
        issues.append(Issue("warning", "LEGACY_MARK", "issuer_mark", "旧入口按历史规则组合机关标志；新接口须显式填写标志"))
    closing = content.get("closing")
    if closing:
        if not isinstance(closing, str):
            raise InputError([Issue("error", "CLOSING_TYPE", "closing", "结尾须为字符串")])
        last = payload["body_blocks"][-1].get("text", "") if payload["body_blocks"] else ""
        if last.strip() != closing.strip():
            payload["body_blocks"].append({"kind": "paragraph", "text": closing})
    known = ALLOWED_FIELDS | set(mapping) | {"body", "recipient", "attachment", "signer", "closing", "meeting_name", "time_location", "overview", "attendees", "absent"}
    unknown = set(content) - known
    if unknown:
        raise InputError([Issue("error", "UNKNOWN_FIELD", "unknown_field", "未知字段，未静默丢弃") for k in sorted(unknown)])
    return payload, issues


def prepare_document(raw: Any) -> tuple[dict[str, Any], list[Issue]]:
    issues: list[Issue] = []
    def add(severity: str, code: str, field: str, message: str) -> None:
        issues.append(Issue(severity, code, field, message))
    def error(code: str, field: str, message: str) -> None:
        add("error", code, field, message)
    def warn(code: str, field: str, message: str) -> None:
        add("warning", code, field, message)
    if not isinstance(raw, dict):
        raise InputError([Issue("error", "ROOT_TYPE", "$", "输入必须为JSON对象")])
    data = deepcopy(raw)
    for key in data.keys() - ALLOWED_FIELDS:
        error("UNKNOWN_FIELD", "unknown_field", "未知字段，未静默忽略")
    defaults = {"schema_version": SCHEMA_VERSION, "mode": "draft", "layout_profile": "material", "header_mode": "none",
                "writing_direction": "unspecified", "user_confirmed": False, "signature_mode": "unsealed",
                "body_blocks": [], "attachments": [], "recipients": [], "copy_to": [], "sources": [], "facts": [], "pending_items": [], "fonts": {}, "layout": {}}
    for key, value in defaults.items():
        data.setdefault(key, deepcopy(value))
    for field in TEXT_FIELDS:
        data.setdefault(field, "")
        if not isinstance(data[field], str):
            error("TEXT_TYPE", field, "必须为字符串，不接受null或其他类型")
    enums = {"schema_version": (SCHEMA_VERSION,), "mode": ("draft", "formal"), "layout_profile": ("material", "general"),
             "header_mode": ("none", "electronic", "preprinted"), "writing_direction": ("upward", "downward", "parallel", "unspecified"),
             "signature_mode": ("unsealed", "seal_space")}
    if isinstance(data.get("doc_type"), str):
        data["doc_type"] = normalize_type(data["doc_type"])
    enums["doc_type"] = DOCUMENT_TYPES
    for key, options in enums.items():
        if data.get(key) not in options:
            error("ENUM", key, "取值不在支持范围内")
    if type(data["user_confirmed"]) is not bool:
        error("BOOL_TYPE", "user_confirmed", "必须为布尔值")
    # Reject non-XML control characters anywhere, without echoing private input.
    def scan_strings(value: Any, path: str = "$") -> None:
        if isinstance(value, str) and re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]", value):
            error("XML_CHARACTER", path, "包含不能写入DOCX的控制字符")
        elif isinstance(value, dict):
            for key, v in value.items(): scan_strings(v, path + "." + str(key))
        elif isinstance(value, list):
            for index, v in enumerate(value): scan_strings(v, f"{path}[{index}]")
    scan_strings(data)
    for field in ("recipients", "copy_to", "pending_items"):
        value = data[field]
        if not isinstance(value, list) or any(not isinstance(v, str) or not v.strip() for v in value):
            error("LIST_TYPE", field, "必须为非空字符串组成的列表（允许空列表）")
    def check_blocks(blocks: Any, path: str) -> None:
        if not isinstance(blocks, list) or not blocks:
            error("BODY_REQUIRED", path, "须提供非空正文块列表")
            return
        for index, block in enumerate(blocks):
            field = f"{path}[{index}]"
            if not isinstance(block, dict):
                error("BLOCK_TYPE", field, "正文块必须为对象")
                continue
            kind = block.get("kind")
            allowed = {"kind", "text"} if kind == "paragraph" else ({"kind", "text", "level"} if kind == "heading" else {"kind", "rows", "header"})
            if kind not in ("paragraph", "heading", "table"):
                error("BLOCK_KIND", field, "仅支持paragraph、heading、table")
                continue
            if block.keys() - allowed:
                error("UNKNOWN_FIELD", field, "正文块含未知字段")
            if kind in ("paragraph", "heading"):
                if not isinstance(block.get("text"), str) or not block["text"].strip():
                    error("BLOCK_TEXT", field + ".text", "文字不能为空")
                if kind == "heading" and (type(block.get("level")) is not int or block["level"] not in (1, 2, 3, 4)):
                    error("HEADING_LEVEL", field + ".level", "标题级别必须为1至4的整数")
            else:
                rows = block.get("rows")
                if not isinstance(rows, list) or not rows or not all(isinstance(row, list) for row in rows):
                    error("TABLE_ROWS", field + ".rows", "表格须为二维字符串数组")
                elif not 1 <= len(rows[0]) <= 12 or len(rows) > 1000 or any(len(row) != len(rows[0]) or any(not isinstance(cell, str) for cell in row) for row in rows):
                    error("TABLE_SHAPE", field + ".rows", "表格须等宽、单元格为字符串，最多12列1000行")
                if "header" in block and type(block["header"]) is not bool:
                    error("BOOL_TYPE", field + ".header", "必须为布尔值")
    check_blocks(data["body_blocks"], "body_blocks")
    if not isinstance(data["title"], str) or not data["title"].strip():
        error("TITLE_REQUIRED", "title", "标题不能为空")
    for key in ("signed_date", "print_date"):
        try:
            data[key] = normalize_date(data[key])
        except (ValueError, TypeError):
            error("DATE_FORMAT", key, "须为有效的YYYY-MM-DD或YYYY年M月D日，不接受相对日期")
    attachments = data["attachments"]
    if not isinstance(attachments, list):
        error("ATTACHMENT_TYPE", "attachments", "附件必须为列表")
    else:
        for i, item in enumerate(attachments):
            path = f"attachments[{i}]"
            if not isinstance(item, dict) or not isinstance(item.get("title"), str) or not item["title"].strip():
                error("ATTACHMENT_TITLE", path, "附件须为含非空title的对象")
                continue
            if item.keys() - {"title", "body_blocks"}:
                error("UNKNOWN_FIELD", path, "附件仅支持title/body_blocks；不会自动读取本机路径")
            if "body_blocks" in item:
                check_blocks(item["body_blocks"], path + ".body_blocks")
            else:
                add("error" if data["mode"] == "formal" else "warning", "ATTACHMENT_CONTENT_MISSING", path, "只有附件说明，未提供附件正文；生成器不会伪造附件页")
    if not isinstance(data["fonts"], dict) or data["fonts"].keys() - DEFAULT_FONTS.keys() or any(not isinstance(v, str) or not v.strip() for v in data["fonts"].values()):
        error("FONT_CONFIG", "fonts", "字体配置仅允许title/body/heading1/heading2/page及非空字体family名")
    else:
        data["fonts"] = {**DEFAULT_FONTS, **data["fonts"]}
    limits = {"line_spacing_pt": (22, 36, 28), "issuer_size_pt": (22, 48, 26)}
    if not isinstance(data["layout"], dict) or data["layout"].keys() - limits.keys():
        error("LAYOUT_CONFIG", "layout", "仅支持line_spacing_pt和issuer_size_pt；不静默接受特定版式")
    else:
        for key, (lower, upper, default) in limits.items():
            data["layout"].setdefault(key, default)
            val = data["layout"][key]
            if type(val) not in (int, float) or not lower <= val <= upper:
                error("LAYOUT_RANGE", "layout." + key, f"取值范围为{lower}至{upper}")
    # Source ledger: integrity checks, never claims of fact verification.
    sources, facts = data["sources"], data["facts"]
    source_ids: set[str] = set()
    if not isinstance(sources, list):
        error("SOURCE_TYPE", "sources", "须为列表")
    else:
        for i, source in enumerate(sources):
            p = f"sources[{i}]"
            if not isinstance(source, dict) or set(source) - {"id", "title", "location"} or any(not isinstance(source.get(k), str) or not source[k].strip() for k in ("id", "title", "location")):
                error("SOURCE_FIELDS", p, "来源须含非空id、title、location，不能含未知字段")
            elif source["id"] in source_ids:
                error("SOURCE_DUPLICATE", p + ".id", "来源编号重复")
            else:
                source_ids.add(source["id"])
    fact_ids: set[str] = set()
    if not isinstance(facts, list):
        error("FACT_TYPE", "facts", "须为列表")
    else:
        for i, fact in enumerate(facts):
            p = f"facts[{i}]"
            if not isinstance(fact, dict) or set(fact) - {"id", "text", "source_ids", "status"}:
                error("FACT_FIELDS", p, "事实记录必须是对象，且不能含未知字段")
                continue
            for key in ("id", "text"):
                if not isinstance(fact.get(key), str) or not fact[key].strip():
                    error("FACT_FIELDS", p + "." + key, "须为非空字符串")
            if isinstance(fact.get("id"), str):
                if fact["id"] in fact_ids: error("FACT_DUPLICATE", p + ".id", "事实编号重复")
                fact_ids.add(fact["id"])
            refs = fact.get("source_ids")
            if not isinstance(refs, list) or not refs or any(not isinstance(ref, str) or ref not in source_ids for ref in refs):
                error("SOURCE_REFERENCE", p + ".source_ids", "来源引用为空或不存在")
            if fact.get("status") not in ("provided", "verified", "pending"):
                error("FACT_STATUS", p + ".status", "状态须为provided/verified/pending；verified仅表示用户已核验")
            if fact.get("status") == "pending":
                add("error" if data["mode"] == "formal" else "warning", "FACT_PENDING", p, "存在待核事实")
    if any(i.severity == "error" for i in issues):
        raise InputError(issues)
    # From this point, all structural types above are safe to inspect.
    if data["layout_profile"] == "material" and data["header_mode"] != "none":
        error("HEADER_PROFILE", "header_mode", "普通材料不能自动加红头，请显式选择general")
    if data["header_mode"] == "electronic" and not data["issuer_mark"].strip():
        error("ISSUER_MARK", "issuer_mark", "电子红头须显式提供发文机关标志，不自动附加“文件”")
    if data["signatory"] and data["header_mode"] == "none":
        error("SIGNATORY_LAYOUT", "signatory", "存在签发人时须选择electronic或preprinted版头，不将其误排为机关署名")
    if data["secret_level"] and data["secret_level"] not in ("秘密", "机密", "绝密"):
        error("SECRET_ENUM", "secret_level", "密级仅支持秘密、机密、绝密；不得由程序自动定密")
    if data["urgency"] not in ("", "特急", "加急"):
        error("URGENCY_ENUM", "urgency", "本版普通公文仅支持特急/加急；电报紧急程度不适用")
    if data["secret_level"]:
        warn("CLASSIFIED_OFFLINE", "secret_level", "密级由有权限人员确定；请仅在经批准的离线环境处理真实涉密资料")
    if data["doc_number"] and not re.fullmatch(r"[^\s〔〕]+〔\d{4}〕[1-9]\d*号", data["doc_number"]):
        add("error" if data["mode"] == "formal" else "warning", "DOC_NUMBER", "doc_number", "普通发文字号应使用六角括号及不补零的正整数序号，请人工核对")
    if data["copy_number"] and not re.fullmatch(r"\d{6}", data["copy_number"]):
        warn("COPY_NUMBER", "copy_number", "份号一般为6位阿拉伯数字，请核对")
    if bool(data["print_issuer"]) != bool(data["print_date"]):
        add("error" if data["mode"] == "formal" else "warning", "IMPRINT_PAIR", "print_issuer", "印发机关和日期不完整；不会推断缺失项")
    if data["copy_to"] or data["print_issuer"] or data["print_date"]:
        warn("IMPRINT_FLOW_ONLY", "copy_to", "版记已整体排版，但未自动贴末页版心底边，须在目标软件验收调整")
    if data["pending_items"]:
        add("error" if data["mode"] == "formal" else "warning", "PENDING_ITEMS", "pending_items", "存在待确认事项")
    if not data["sources"]:
        warn("NO_SOURCE_LEDGER", "sources", "未提供来源台账；程序不核实正文中的事实")
    if data["doc_type"] == "报告" and any(re.search(r"(妥否.*批示|请予批准|特此请示)", b.get("text", "")) for b in data["body_blocks"]):
        warn("REPORT_REQUEST_LANGUAGE", "body_blocks", "报告出现请示性表达；规则提示不能代替文种审查")
    if data["doc_type"] == "请示":
        warn("ONE_REQUEST", "doc_type", "请人工核对是否一文一事，程序不自动判断请示事项数量")
    if data["mode"] == "formal":
        for field in ("issuer", "title", "doc_number", "issuer_signature", "signed_date"):
            if not data[field].strip(): error("FORMAL_REQUIRED", field, "正式排版待验收模式的必填项缺失")
        if not data["user_confirmed"]:
            error("CONFIRM_REQUIRED", "user_confirmed", "正式排版前必须确认内容；不得由工具自行标记确认")
        if data["layout_profile"] != "general" or data["header_mode"] == "none":
            error("FORMAL_PROFILE", "layout_profile", "正式排版仅支持一般公文版式及电子红头/同参数套打")
        if data["writing_direction"] == "unspecified":
            error("DIRECTION_REQUIRED", "writing_direction", "正式排版须明确行文方向")
        if data["writing_direction"] == "upward" and not data["signatory"].strip():
            error("SIGNATORY_REQUIRED", "signatory", "上行文须提供个人签发人，与机关署名分开")
        if data["doc_type"] in ("报告", "请示") and data["writing_direction"] != "upward":
            error("DIRECTION_CONFLICT", "writing_direction", "报告/请示应明确为上行文")
        if data["doc_type"] == "命令（令）":
            error("SPECIAL_LAYOUT_UNSUPPORTED", "doc_type", "命令特定格式尚未实现，仅支持普通材料草稿")
        if data["doc_type"] in ("通知", "报告", "请示", "函", "批复") and not data["recipients"]:
            error("RECIPIENT_REQUIRED", "recipients", "本版该文种正式模式须提供主送机关；特殊豁免需人工版式")
        if data["secret_level"] and not data["secret_period"]:
            error("SECRET_PERIOD_REQUIRED", "secret_period", "标注密级时需由用户提供保密期限")
    if data["doc_type"] in ("函", "纪要", "命令（令）"):
        warn("SPECIAL_LAYOUT_REVIEW", "doc_type", "此处使用选定的一般/材料版式，不声称实现该文种的特定格式")
    if len(data["title"]) > 56:
        warn("LONG_TITLE", "title", "标题较长，须检查语义回行及首页是否仍有正文")
    if any(i.severity == "error" for i in issues):
        raise InputError(issues)
    return data, issues
