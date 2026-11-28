"""Deterministic collection state machine. Never auto-fills a factual date or office."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from enum import Enum
from pathlib import Path
import sys
from typing import Any
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from official_doc_writer.model import DOCUMENT_TYPES, InputError, legacy_blocks, normalize_date, normalize_type, prepare_document


class DocumentType(Enum):
    NOTICE = "通知"
    REPORT = "报告"
    REQUEST = "请示"
    LETTER = "函"
    CIRCULAR = "通报"
    MINUTES = "纪要"
    DECISION = "决定"
    OPINION = "意见"
    REPLY = "批复"
    ORDER = "命令（令）"


class UrgencyLevel(Enum):
    EXTRA_URGENT = "特急"
    URGENT = "加急"
    NONE = "不需要"


class SecretLevel(Enum):
    TOP_SECRET = "绝密"
    SECRET = "机密"
    CONFIDENTIAL = "秘密"
    NONE = "不需要"


class DialogStep(Enum):
    START = "start"
    DOC_TYPE = "doc_type"
    LAYOUT = "layout"
    WRITING_DIRECTION = "writing_direction"
    ISSUER = "issuer"
    ISSUER_MARK = "issuer_mark"
    RECIPIENT = "recipient"
    TITLE = "title"
    DOC_NUMBER = "doc_number"
    DATE = "date"
    SECRET_LEVEL = "secret_level"
    SECRET_PERIOD = "secret_period"
    URGENCY_LEVEL = "urgency_level"
    SIGNER = "signer"
    BODY = "body"
    ATTACHMENT = "attachment"
    ISSUER_SIGNATURE = "issuer_signature"
    COPY_TO = "copy_to"
    ISSUER_OFFICE = "issuer_office"
    ISSUE_DATE = "issue_date"
    NOTE = "note"
    PREVIEW = "preview"
    CONFIRM = "confirm"
    COMPLETE = "complete"
    CANCELLED = "cancelled"


@dataclass
class DocumentContent:
    doc_type: str = ""
    issuer: str = ""
    issuer_mark: str = ""
    recipient: str = ""
    title: str = ""
    doc_number: str = ""
    date: str = ""
    secret_level: str = ""
    secret_period: str = ""
    urgency_level: str = ""
    signatory: str = ""
    issuer_signature: str = ""
    body: list[str] = field(default_factory=list)
    attachments: list[str] = field(default_factory=list)
    copy_to: list[str] = field(default_factory=list)
    issuer_office: str = ""
    issue_date: str = ""
    notes: str = ""

    @property
    def signer(self):
        """Old dialogue signer always denoted a person; export uses signatory."""
        return self.signatory

    @signer.setter
    def signer(self, value):
        self.signatory = value


TYPE_KEYS = {member.name.lower(): member.value for member in DocumentType}
ORDER = [step for step in DialogStep if step not in (DialogStep.CONFIRM, DialogStep.COMPLETE, DialogStep.CANCELLED)]


class DocumentDialogManager:
    def __init__(self, *, mode: str = "draft"):
        if mode not in ("draft", "formal"): raise ValueError("mode须为draft/formal")
        self.content = DocumentContent()
        self.mode = mode
        self.layout_profile = "material"
        self.header_mode = "none"
        self.writing_direction = "unspecified"
        self.current_step = DialogStep.START
        self.dialog_history: list[dict[str, Any]] = []
        self.error = ""
        self._stack: list[DialogStep] = []
        self._awaiting_attachment = False
        self.user_confirmed = False
        self.required_steps = [DialogStep.DOC_TYPE, DialogStep.TITLE, DialogStep.BODY]
        self.optional_steps = []

    def get_next_prompt(self) -> dict[str, Any]:
        prompts = {
            DialogStep.START: "开始收集公文要素。缺失信息不会自动补造；输入cancel取消、back返回。",
            DialogStep.DOC_TYPE: "请选择文种：" + "、".join(DOCUMENT_TYPES),
            DialogStep.LAYOUT: "请选择版式：material（普通材料）、electronic（一般公文电子红头）、preprinted（同参数预印纸套打）。",
            DialogStep.WRITING_DIRECTION: "行文方向：upward（上行）、downward（下行）、parallel（平行），草稿不确定可unspecified：",
            DialogStep.ISSUER: "发文机关全称/规范简称（草稿可输入skip）：",
            DialogStep.ISSUER_MARK: "发文机关标志原文（输入same明确使用发文机关名称；不会自动添加“文件”）：",
            DialogStep.RECIPIENT: "主送机关；多项可用顿号分隔。没有则输入skip：",
            DialogStep.TITLE: "请输入完整标题，按原文保存，不自动套入“关于…的…”：",
            DialogStep.DOC_NUMBER: "请输入已有发文字号；尚未取得请输入skip，不自动编造：",
            DialogStep.DATE: "请输入实际成文日期YYYY-MM-DD或YYYY年M月D日；明确选择today才使用今天，草稿可skip：",
            DialogStep.SECRET_LEVEL: "密级由有权人员确定。输入none/秘密/机密/绝密；真实涉密内容仅限批准的离线环境：",
            DialogStep.SECRET_PERIOD: "请输入已确定的保密期限：",
            DialogStep.URGENCY_LEVEL: "请输入none/特急/加急；此处不是电报格式：",
            DialogStep.SIGNER: "请输入个人签发人，与发文机关署名分开：",
            DialogStep.BODY: "请输入已经确认的正文，每个自然段一行；本模块只收集，不改写事实：",
            DialogStep.ATTACHMENT: "请输入附件名称，每行一个；也可输入yes继续填写或no跳过。这里只收集附件说明：",
            DialogStep.ISSUER_SIGNATURE: "请输入发文机关署名；输入same明确使用已填写的发文机关名称，或skip：",
            DialogStep.COPY_TO: "请输入抄送机关，多个用顿号或换行分隔；没有则skip：",
            DialogStep.ISSUER_OFFICE: "请输入实际印发机关；没有则skip，不默认补“办公室”：",
            DialogStep.ISSUE_DATE: "请输入实际印发日期；输入same明确使用成文日期；可skip：",
            DialogStep.NOTE: "请输入附注；没有则skip：",
            DialogStep.PREVIEW: "请核对预览；confirm确认，back返回，或edit 字段 新值修改（正文可含换行）：",
            DialogStep.CONFIRM: "confirm确认，或edit 字段 新值修改：",
            DialogStep.COMPLETE: "内容已确认，可交给统一生成器。仍需字体、版式与人工验收。",
            DialogStep.CANCELLED: "已取消，没有生成文件。",
        }
        result = {"type": "preview" if self.current_step in (DialogStep.PREVIEW, DialogStep.CONFIRM) else "text", "message": prompts[self.current_step]}
        if self.error: result["error"] = self.error
        if self.current_step in (DialogStep.PREVIEW, DialogStep.CONFIRM): result["content"] = self._generate_preview()
        return result

    def _skip(self, step):
        return ((step == DialogStep.ISSUER_MARK and self.header_mode != "electronic") or
                (step == DialogStep.SIGNER and ((self.content.doc_type not in ("报告", "请示") and self.writing_direction != "upward") or self.header_mode == "none")) or
                (step == DialogStep.SECRET_PERIOD and not self.content.secret_level))

    def _advance(self):
        self._stack.append(self.current_step)
        index = ORDER.index(self.current_step) + 1
        while index < len(ORDER) and self._skip(ORDER[index]): index += 1
        self.current_step = ORDER[min(index, len(ORDER) - 1)]

    def process_user_input(self, user_input: str) -> bool:
        if not isinstance(user_input, str):
            self.error = "输入必须为字符串"
            return True
        if self.current_step in (DialogStep.COMPLETE, DialogStep.CANCELLED): return False
        # Metadata only, no plaintext prompt/body stored in history.
        self.dialog_history.append({"step": self.current_step.value, "timestamp": datetime.now().isoformat()})
        text = user_input.strip()
        self.error = ""
        if text in ("cancel", "取消"):
            self.current_step = DialogStep.CANCELLED
            self.user_confirmed = False
            return False
        if text in ("back", "返回"):
            self.user_confirmed = False
            if self._stack: self.current_step = self._stack.pop()
            return True
        if text.startswith("edit "):
            parts = text.split(" ", 2)
            if len(parts) != 3:
                self.error = "修改格式为edit 字段 新值"
                return True
            try: self.modify_field(parts[1], parts[2])
            except (ValueError, InputError) as exc: self.error = str(exc)
            return True
        if self.current_step in (DialogStep.PREVIEW, DialogStep.CONFIRM):
            if text in ("confirm", "确认"):
                self.user_confirmed = True
                try: prepare_document(self.get_document_content())
                except InputError as exc:
                    self.user_confirmed = False
                    self.error = str(exc)
                    return True
                self.current_step = DialogStep.COMPLETE
                return False
            self.error = "请输入confirm，或edit 字段 新值；修改不会清空其他已填字段"
            return True
        if self.current_step == DialogStep.START:
            self._advance(); return True
        if self.current_step == DialogStep.ATTACHMENT and text in ("yes", "有"):
            self._awaiting_attachment = True
            self.error = "请继续输入附件名称，每行一个；当前步骤不会跳过"
            return True
        if self.current_step in (DialogStep.DATE, DialogStep.ISSUE_DATE) and text in ("custom", "different"):
            self.error = "请输入具体日期，当前步骤保持不变"
            return True
        try:
            self._set(self.current_step.value, text)
        except (ValueError, InputError) as exc:
            self.error = str(exc)
            return True
        self.user_confirmed = False
        self._advance()
        return True

    def _set(self, key: str, text: str):
        skip = text in ("", "skip", "跳过", "none", "不需要")
        if key == "doc_type":
            value = normalize_type(TYPE_KEYS.get(text, text))
            if value not in DOCUMENT_TYPES: raise ValueError("请选择已支持的文种")
            self.content.doc_type = value
        elif key == "layout":
            if text not in ("material", "electronic", "preprinted"): raise ValueError("版式须为material/electronic/preprinted")
            self.layout_profile = "material" if text == "material" else "general"
            self.header_mode = "none" if text == "material" else text
        elif key == "writing_direction":
            if text not in ("upward", "downward", "parallel", "unspecified"):
                raise ValueError("无效行文方向")
            self.writing_direction = text
        elif key in ("date", "issue_date"):
            if skip:
                value = ""
            elif key == "date" and text == "today":
                today = date.today(); value = f"{today.year}年{today.month}月{today.day}日"
            elif key == "issue_date" and text == "same":
                if not self.content.date: raise ValueError("成文日期为空，无法使用same")
                value = self.content.date
            else:
                value = normalize_date(text)
            setattr(self.content, key, value)
        elif key == "secret_level":
            mapping = {"confidential": "秘密", "secret": "机密", "top_secret": "绝密"}
            value = "" if skip else mapping.get(text, text)
            if value not in ("", "秘密", "机密", "绝密"): raise ValueError("无效密级")
            self.content.secret_level = value
            if not value: self.content.secret_period = ""
        elif key == "urgency_level":
            value = "" if skip else {"urgent": "加急", "extra_urgent": "特急"}.get(text, text)
            if value not in ("", "特急", "加急"): raise ValueError("普通公文只接受特急/加急；平急不适用此格式")
            self.content.urgency_level = value
        elif key == "body":
            if skip: raise ValueError("正文不能为空")
            self.content.body = [line for line in text.splitlines() if line.strip()]
        elif key == "attachment":
            self.content.attachments = [] if skip or text in ("no", "没有", "无") else [line.strip() for line in text.splitlines() if line.strip()]
            self._awaiting_attachment = False
        elif key == "copy_to":
            self.content.copy_to = [] if skip else [x.strip() for x in text.replace("\n", "、").split("、") if x.strip()]
        elif key in ("issuer_signature", "issuer_mark"):
            if text == "same":
                if not self.content.issuer: raise ValueError("发文机关为空，无法使用same")
                value = self.content.issuer
            else: value = "" if skip else text
            setattr(self.content, key, value)
        elif key in ("title", "issuer", "recipient", "doc_number", "secret_period", "signer", "issuer_office", "note"):
            if key == "title" and skip: raise ValueError("标题不能为空")
            target = {"signer": "signatory", "note": "notes"}.get(key, key)
            setattr(self.content, target, "" if skip else text)
        else:
            raise ValueError("不支持修改该字段")

    def modify_field(self, field: str, value: str):
        """Modify without resetting all previously collected data."""
        self._set(field, value.strip())
        self.user_confirmed = False

    def _generate_preview(self) -> str:
        data = self.get_document_content()
        labels = [("doc_type", "文种"), ("issuer", "发文机关"), ("issuer_mark", "机关标志"), ("title", "标题"),
                  ("doc_number", "发文字号"), ("signatory", "签发人（个人）"), ("issuer_signature", "机关署名"),
                  ("signed_date", "成文日期"), ("print_issuer", "印发机关"), ("print_date", "印发日期")]
        lines = [f"{label}：{data.get(key) or '【未提供】'}" for key, label in labels]
        lines += ["主送：" + "、".join(data["recipients"]), "正文："] + self.content.body
        lines += ["附件说明：" + "、".join(self.content.attachments), "抄送：" + "、".join(self.content.copy_to)]
        return "\n".join(lines)

    def get_document_content(self) -> dict:
        c = self.content
        return {"schema_version": "2.0", "doc_type": c.doc_type, "mode": self.mode,
                "layout_profile": self.layout_profile, "header_mode": self.header_mode,
                "writing_direction": self.writing_direction,
                "issuer": c.issuer, "issuer_mark": c.issuer_mark, "title": c.title, "doc_number": c.doc_number,
                "recipients": [c.recipient] if c.recipient else [], "signed_date": c.date,
                "secret_level": c.secret_level, "secret_period": c.secret_period, "urgency": c.urgency_level,
                "signatory": c.signatory, "issuer_signature": c.issuer_signature,
                "body_blocks": legacy_blocks(c.body), "attachments": [{"title": t} for t in c.attachments],
                "copy_to": list(c.copy_to), "print_issuer": c.issuer_office, "print_date": c.issue_date,
                "note": c.notes, "user_confirmed": self.user_confirmed}


def create_dialog_manager():
    return DocumentDialogManager()
