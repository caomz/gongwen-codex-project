# 从附件v1.0.0迁移至v2.0.0

先备份原目录，完整替换目录后运行只读检查、测试和虚构样例。不要将两个版本的 `scripts/` 混在一起。未改动用户提供的原ZIP。

## 保留的高层入口

```python
from scripts.generate_official_doc import create_official_document

doc = create_official_document("通知", {
    "issuer": "示例单位",
    "title": "示例通知",
    "body": ["示例正文。"],
    "date": "2026年11月20日",
    "signer": "示例单位",
    "copy_to": ["示例甲组", "示例乙组"]
})
doc.save("legacy-output.docx")
```

该入口返回原生 `python-docx Document`，因此它的 `.save()` 仍遵从第三方库行为，会覆盖同名文件。需要防覆盖保护时，使用新 `generate_document()` 或CLI，不要依赖原生 `.save()`。

根目录原有 `generate_document(doc_type, content, output_path)`、`create_notice`、`create_report`、`create_request`、`create_letter`、`create_minutes` 保留。返回包装器仍有 `.doc` 与 `.save()`；其 `.save()` 默认不覆盖。

旧 `OfficialDocumentGenerator()` 无参数构造以及 `add_*` 增量接口已退役。替代方式为收集一个完整payload后调用新核心，不在两个引擎间逐项添加内容。这是版本号升至2.0的原因之一。

## 字段映射

| v1字段 | v2字段 | 说明 |
|---|---|---|
| `body: list[str]` | `body_blocks` | v2要求显式块类型；旧适配器保留有限编号识别 |
| `recipient` | `recipients[]` | 旧字符串按一个原文项保存，不擅自拆机构名 |
| `date` | `signed_date` | 支持有效ISO/中文日期，统一显示；不默认今天 |
| `attachment/attachments` | `attachments[]` | 字符串转为title对象；仅名称不假装已附全文 |
| `copy_to` | `copy_to[]` | 旧字符串或列表均可转换，新接口必须列表 |
| `issuer_office/print_org` | `print_issuer` | 不自动追加“办公室” |
| `issue_date` | `print_date` | 不默认与成文日期相同 |
| `classification` | `secret_level` | 仅映射已提供值，不自动定密 |
| `classification_period` | `secret_period` | 已提供的保密期限 |
| `urgency_level` | `urgency` | 一般公文支持特急/加急；平急需其他格式 |
| `notes` | `note` | 附注 |
| `closing` | 正文末尾块 | 只有明确提供才添加；与最后一段完全相同不重复 |

新旧同义字段同时出现且值不同会报错；未知字段报错，不再悄悄丢弃。

## signer必须特别处理

原附件中两个生成入口和对话模块给 `signer` 赋予不同含义。为避免用个人姓名替代机关署名：

- 默认旧生成入口：非上行文 `signer` 按历史含义映射到 `issuer_signature`；报告/请示中的旧 `signer` 一律报歧义错误，要求明确改名。
- 根目录旧生成入口：按历史代码映射为个人 `signatory`，不再因文种分支而忽略。
- 修复后的对话模块：直接输出 `signatory`，不再导出歧义字段。

最稳妥的新写法：

```json
{
  "signatory": "由用户明确提供的个人签发人",
  "issuer_signature": "由用户明确提供的发文机关署名"
}
```

## 有意改变的默认行为

空正文、未知文种、错误数据类型、非法日期、未知字段均阻断；不会逐字拆开正文字符串。普通材料默认无红头。新电子红头接口要求显式 `issuer_mark`；旧接口只为迁移延续“机关＋文件”的历史拼接，并发出警告。

对话标题按用户完整输入保存，不再无条件套“关于…的…”。输入 `custom/different` 会停留并要求具体日期；输入附件 `yes` 会停留等待名称。确认、返回、编辑与取消有明确状态。对话日志只保留步骤和时间，不保留正文。

`get_document_content()` 现在输出v2契约；接入方应更新字段读取逻辑。附件对话只收集名称，正式模式下有附件时应在结构化JSON补入正文。`mode=formal`不会将标题占位附件当作完整附件放行。

`install_fonts.py` 名称保留但变为只读；`--check`及无参数运行都不会安装，`--install`返回退出码2并说明已停用。

## 返回状态与退出码

CLI退出码0：命令通过自身检查；2：输入/路径/环境等错误；3：生成后结构检查失败。退出码0不是人工验收通过。

生成报告状态是 `draft_generated` 或 `formal_pending_review`；永不返回“完全符合国标”。请务必读取 `issues`、`fonts`、`docx_checks`、`manual_checks`。
