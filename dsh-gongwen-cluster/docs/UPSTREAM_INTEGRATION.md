# 社区工具怎样变成专业能力

## 本版的真实复用情况

附件v2生成器作为本地代码引擎已接通；其源文件、版本和SHA256在 `registry/vendor-lock.json`。
九个GitHub项目的评估基础来自用户提供的前轮审查报告；许可与DSH接口记录沿用alpha.1，alpha.2没有再次逐仓核验。
本轮没有逐个下载固定提交并完成这些上游的端到端执行验收，因此它们的 `commit` 是 `null`、`integration_status` 是 `not-vendored`。
不把“列出链接”或“角色说明参考过设计”宣传成九个项目全部集成。

|来源ID|仓库|拟接入角色|许可记录|当前状态|
|---|---|---|---|---|
|`mizzlelover`|https://github.com/mizzlelover/gongwen-gbt9704-skill|gongwen-layout, gongwen-docx-audit|MIT|未内置代码|
|`linhut`|https://github.com/linhut/gongwen-skill|gongwen-revision|MIT|未内置代码|
|`liuxiangjian`|https://github.com/Liuxiangjian-ai/official-document-skill|gongwen-review, gongwen-style|MIT|未内置代码|
|`kagura-writing`|https://github.com/KaguraNanaga/official-document-writing-skill|gongwen-genre, gongwen-draft|MIT|未内置代码|
|`kagura-format`|https://github.com/KaguraNanaga/document-format-skills|gongwen-docx-audit, gongwen-revision|MIT|未内置代码|
|`cwyalpha`|https://github.com/cwyalpha/Word-Formatter-Pro|gongwen-docx-audit, gongwen-revision|MIT|未内置代码|
|`dyz`|https://github.com/duyunzhoudyz/dyz-gongwen-skills|gongwen-intake, gongwen-genre, gongwen-draft, gongwen-review|PolyForm-Noncommercial-1.0.0|未内置代码|
|`lieflat`|https://github.com/larashero3-dotcom/lieflat-gongwen|gongwen-style|PolyForm-Noncommercial-1.0.0|未内置代码|
|`cycleuser`|https://github.com/cycleuser/Skills|gongwen-genre|UNRESOLVED (subskill MIT / root GPL-3.0)|未内置代码|


上表许可名称是审查记录，接入时必须重新阅读**选中commit**的实际许可证和第三方资源清单。
MIT不免除保留版权声明，也不替第三方字体、标准全文和语料授权。
`dyz`与`lieflat`的PolyForm Noncommercial有使用条件，不得默认装进可无条件商业再分发的MIT集成包；许可中包含的特定非商业/机构用途须结合主体和用途核对。
`cycleuser`子技能与根许可证范围存在未澄清问题，本版阻断接入。

## 角色与引擎不是同一层

推荐优先级：文种/结构可参考Kagura写作资料；事实与表达审校可参考Liuxiangjian；格式引擎评估mizzlelover；既有Word修订评估linhut；诊断/批处理评估Kagura格式工具与cwyalpha。
这些是接入规划，不是已经调用相应仓库的声明。已有v2排版路径保持可用，不因某个可选上游未接入而失效。

## 已实现：本地参考绑定

维护者先自行取得并审核本地Git仓库、使用范围、选定文件和依赖。本工具不执行下载或安装。
在仓库的真实HEAD与审核提交一致、选定参考和许可证是提交中的普通文件且工作树字节与原始blob完全相同时：

```bash
python scripts/cluster.py bind liuxiangjian \
  --role gongwen-style \
  --root "$REVIEWED_LOCAL_REPO" \
  --entry SKILL.md \
  --license-file LICENSE \
  --commit "$REVIEWED_40_HEX_COMMIT" \
  --license-reviewed --code-reviewed \
  -o upstreams.local.json
```

两个reviewed参数是操作者的明确确认，**不是脚本已完成法律或安全审查的证明**。
脚本记录实际HEAD、选定参考和LICENSE的SHA256，不会覆盖已有锁文件。
在DSH插件配置中将 `upstreamLockfile` 设为该文件的绝对路径。
provider按角色加载时再次检查文件哈希，并仅提供已审核参考文件的路径，不注入无关上游全文、不运行它的脚本。

仅所选入口与LICENSE被锁定。参考文件继续引用的其他文件没有因此自动获得信任；逐项审阅和锁定后才能使用。
当前模式为 **reference-only**，并非执行适配器。不得把本机绝对路径锁文件提交到公共仓库。

## 下一步真正的执行适配器需达到什么条件

执行适配器应固定上游commit、许可、依赖、入口、允许的输入输出、输出目录、超时、原稿保护及错误契约。
它只能接收角色分配的资料；输出一个与 `stage-result.schema.json` 兼容的结果，附实际生成文件的哈希和检查范围。
只有经过真实上游运行、失败用例、复杂DOCX结构保留和目标Word/WPS验收，才把状态改为 `native-adapter-tested`。

原生修订适配器应证明：原稿不改写、正文和表格中的修订可接受/拒绝、批注作者与范围正确、页眉页脚/图片/脚注不丢失。
没有这些证据时，`gongwen-revision`只能输出方案，不能交付宣称已带原生修订的文档。

alpha.2绑定通过受控Git对象读取核验，不调用git status或属性过滤器。工作树换行转换也可能导致字节不一致并被拒绝；不得为通过核验自动执行上游过滤器。
