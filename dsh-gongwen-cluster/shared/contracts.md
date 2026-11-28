> 这是兼容的底层契约；默认结果产品另遵循[outcome-contracts.md](outcome-contracts.md)。0.2.0收紧layout/release的产物证据，见[迁移说明](../docs/MIGRATION-0.2.md)。

# 集群共同契约 v1.1（alpha.2）

## 单一事实源与职责
资料、事实台账与原稿不可被专业技能静默覆盖。总控负责路由与证据接收；intake负责资料；genre负责文种；draft负责内容；review负责问题；style负责表达；layout负责版面；docx-audit负责只读诊断；revision负责原稿修改；release负责证据汇总。默认串行按需加载，不要求十个代理并行。

起草、润色生成候选版本；排版没有事实修改权、用户确认权或模式升级权。`guard --scope format`不豁免`mode`和`user_confirmed`。它只允许字体、版式参数及显式版头方案变化。润色保护保留数量的字段、顺序、单位、符号和上下文；含数量局部改写保守回人工核对。guard的ok仅表示有限检查未发现冲突，不能把它用作事实审校或审批通过。

## 数据与权限
文档仍用`schemas/document.schema.json`（2.0）；任务用`schemas/task.schema.json`（1.0）；阶段结果升级为`schemas/stage-result.schema.json`（1.1）。未知字段或类型冲突拒绝，不猜测修复。合法任务交付矩阵见`docs/WORKFLOW.md`，不支持的组合在规划前拒绝。

文稿内的`user_confirmed=true`不是授权。集群正式排版须单独运行confirm，在真实用户已确认的前提下生成绑定task_id、任务文件哈希和原稿字节哈希的记录，再用--approval引用。记录不是数字签名，不认证actor身份；宿主须提供权限隔离。排版角色不得自行补--acknowledge或替用户填确认。

输出必须不同于输入，不默认覆盖。显式允许覆盖输出仍不允许覆盖原稿；底层文件相同也拒绝。脚本不自动联网、安装依赖/字体或上传正文；宿主模型与其他插件可能联网，本地脚本不等于获批准的保密环境。

## 哈希名称
- `input_file_sha256`：原始输入文件字节。
- `normalized_document_sha256`：按标明normalization_version处理后的对象；不当作原文件身份。
- `output_sha256`：最终DOCX字节。
- 生成报告的旧`input_sha256`仅保留为原文件哈希的废弃别名；新阶段结果不使用此模糊字段。

## 阶段交接
结果必须包含task_id、step、实际注册角色、阶段状态、input_file_sha256、previous_receipt_sha256、产物路径/哈希、分级问题及unverified。`passed`不得同时带error、待确认事项或未核项；error只能进入blocked/awaiting_input，不能接收。

使用`accept-stage`实际核验任务路由、步骤、文件哈希、工作区范围及前序回执。不能只依赖模型声明passed或编辑accepted字段。前序回执递归重验；修改被接收的原稿/结果/产物会使后续验证失败。回执accepted只是阶段证据被接收，不是语义真实性或最终发文批准。

`plan`仍只规划；`pipeline`只执行format的确定性三阶段，不执行模型写作。最终状态为technical_checks_completed_manual_review_required；任何未执行的Word/WPS、视觉、事实或审批检查明确保留。没有原生修订执行器时revision被阻断，不伪造修订完成。

## 上游治理
默认不启用外部上游、不自动下载。固定commit、许可和选定文件哈希；上游绑定只读原始Git对象，禁止辅助程序与自动获取。`upstreams.json`是候选目录，不是九个工具已经集成的声明。受限或不明确许可项目不进入默认分发；参考入口之外的其他资源也须单独审阅。
