# 示例

示例均为虚构的软件测试资料，不得把其中时间、单位、事项当成真实输入。

| 输入 | 演示内容 |
|---|---|
| `examples/material_notice.json` | 普通材料，无自动红头，四级原生标题与署名日期 |
| `examples/general_notice.json` | 电子红头、文号、附件另页、简单表格、抄送和版记警告 |
| `examples/upward_request.json` | 文号与个人签发人同行；机关署名独立；一文一事提示 |
| `examples/legacy_notice.json` | 旧接口字段自动转换、标题编号识别及仅附件名称的告警 |

```bash
python scripts/generate.py examples/material_notice.json -o demo-material.docx
python scripts/generate.py examples/general_notice.json -o demo-general.docx
python scripts/generate.py examples/upward_request.json -o demo-request.docx
python scripts/generate.py examples/legacy_notice.json -o demo-legacy.docx
```

输出同名 `.report.json`，必须读取其中的警告与人工待核项。原包的字体需要按用户授权在本机安装；不满足字体条件的草稿仍可生成，但报告会告警。

`examples/outputs/`是发布测试产生的3份DOCX及其报告。样例输出可编辑、未嵌入字体。其版记仍为连续排版，不能将样例当成已通过单位正式印制验收的模板。
