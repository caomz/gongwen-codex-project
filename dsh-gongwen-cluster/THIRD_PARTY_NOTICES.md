# 许可、来源与未分发组件

## 已纳入代码

`vendor/official-doc-writer` 来自用户附件 `official-doc-writer-v2.0.0-optimized.zip`。
原附件SHA256：`881a801bd0ce443c24c4a109ed6755b53e818b91c71cb5a0d7a5c46407c6496e`。
其中MIT许可证原样保留，含 `Copyright (c) 2026 wonderqi`；本项目根LICENSE沿用该声明以保留原有归属。
文件内容校验见 `registry/vendor-lock.json`。

alpha.1中的生成器已按F01–F09作本地修补，当前版本2.0.1+cluster.2；原引擎104条测试仍未修改。修改清单见docs/FIXES-alpha.2.md及vendor的PROVENANCE.json。未打包原输出样例、历史测试报告、evals、缓存及vendor内.gitignore。
标准全文转录替换为查阅与授权说明，防止把代码许可误当全文再分发许可。
保留的README/CHANGELOG等是附件v2的历史文档；本集群当前状态以根README、TEST_REPORT和release-readiness为准。

本次新增provider、角色说明、路由辅助工具、测试与发布文档按根MIT许可提供。不会把其他作者代码抹去出处重新冠名。

## 未随包分发

九个候选社区仓库的源码、原始语料、样例公文和字体均未整体复制到本包。
`registry/upstreams.json` 只是来源与接入候选记录；它不授予对那些仓库的使用或再分发许可。
PolyForm Noncommercial的项目不被本包MIT许可覆盖；有许可歧义的项目保持阻断。
本地reference-only绑定不意味着取得商用权，也不意味着上游代码已进入本插件。

## 依赖

运行依赖 `python-docx`、`lxml`、`fonttools`、`jsonschema` 仅在requirements声明版本，没有将它们的安装包或源码嵌入本包。
开发依赖pytest/PyYAML同理。安装及再分发各依赖时分别遵守其许可。

无字体二进制随包提供；用户应使用具有相应用途授权的本机字体。没有附带完整国家标准转录或原始语料库。

## 0.2本地改动
本轮未纳入新的社区源码或字体。仅在既有MIT附件代码上修复C01—C07并添加自编结果交付流程、Schema和测试。vendor-lock记录本轮修改后的文件，原始来源哈希不变。受限上游依然只登记候选，不因“卖结果”改变许可适用性。
