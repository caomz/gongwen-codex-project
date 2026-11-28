# 周期材料送审交付 Skills 集群

`dsh-gongwen-cluster` · **0.2.0-alpha.2（知识库配套交付版）** · 2026-11-25

一个DSH插件入口，十个专业Skills，默认围绕一件事：**把获准使用的本期资料做成可验收的简报／阶段总结送审候选包。** 不靠堆模板、增加代理或开源项目数量证明价值。

## 交付什么

可编辑候选稿 `document.docx` ＋ 事实来源对照 `facts.md` ＋ 待确认事项 `pending.md` ＋ 修改说明 `changes.md`。附有文本候选稿、订单与上下文快照、逐段来源映射、独立检查、版本回执和交付清单。

明确区分：技术检查通过、客户对交付的验收声明、最终签发审批。前两项可以记录；系统始终不授予最终审批、不认证身份、不承诺领导一次通过或固定省时比例。

**本版仍为Alpha：未在真实DSH、Word/WPS验收，未上架，未实现支付或订阅，也没有真实客户节时／复购数据。** 起草、语义审校与表达优化由宿主模型按专业Skill执行，本地脚本不会自动调用模型。

## 从工具集合变成交付流程

|阶段|专业职责与可执行检查|
|---|---|
|约定结果|明确材料类型、期间、章节、篇幅、模板、目标软件、修改范围和允许的数据链路|
|整理上下文|本期事实、有效口径、表达偏好、交付规范、确认后修改记录分离|
|起草与审校|每个实质段落有来源映射；关键事实、引用支持关系、口径与逻辑由独立审校核对|
|生成候选包|程序检查版本、引文区间、本期事实、有效规则、章节覆盖、字体可用性，并真实排版和检查|
|客户验收|用户核对具体版本后记录accept或request_changes；不代用户勾选|
|反馈与测量|规则先提案、再确认、可撤销；用A/B/C对照计总人工时间和供应方成本|

保留十个角色名称以兼容已有调用，但重写全部Skill内容。面向用户的会话只突出「整理本期材料」「按意见修改」「检查并导出」；不是新开发了三个GUI按钮。

## 快速验证

```bash
python -m pip install -r requirements.txt
python scripts/cluster.py doctor
python scripts/cluster.py self-check
python scripts/outcome.py deliver --case-root examples/outcome-demo --order examples/outcome-demo/order.json --context examples/outcome-demo/context.json --document examples/outcome-demo/document.json --map examples/outcome-demo/draft-map.json --workspace outcome-demo-run
python scripts/outcome.py verify outcome-demo-run
python scripts/outcome.py measure examples/outcome-demo/synthetic-metrics.json
```

工作区须不存在。示例资料、候选稿、确认状态和计时数字都是自编测试夹具，**不是客户效果案例，也不是模型自动起草结果**。示例使用本机已有Noto Sans CJK SC名称作非正式预览；未附字体文件，本机缺失时会阻断。请明确选择本机获准使用的实际字体并重新绑定文稿哈希，不要关闭检查。

最终客户不必手写JSON：由宿主依Skill从已提供的资料组织数据；JSON接口供维护、测试与复现使用。

## 文档入口

- [结果交付操作手册](docs/OUTCOME_WORKFLOW.md)：订单、来源、运行、验收、反馈、测量。
- [共同契约](shared/outcome-contracts.md)：数据边界、状态与职责。
- [试点与收费验收](docs/PILOT_PLAYBOOK.md)：先卖约定交付，不卖领导满意。
- [升级与修复记录](docs/MIGRATION-0.2.md)：C01—C07与旧流程迁移；C08的范围限制。
- [测试报告](TEST_REPORT.md)：实测范围、反例、未验收事项。
- [DSH分发说明](docs/PUBLISHING.md)：保留既有插件接口，未在本轮验证真实宿主。

## 本次同时修复的旧缺口

所有传入任务的generate入口执行任务限制；确认记录的预期原稿/任务哈希传到生成器；排版接收核对报告与独立可读取正文投影；只允许已审计文件进入交付；DOCX先验证OPC包入口与独立打开；错误根JSON与未知字段不泄漏堆栈或未知键。

原始附件与历史发布包未修改。上轮56项交叉用例原样纳入本版，未删除断言。一个旧正向阶段测试夹具按新契约补齐真实生成报告，并从该用例精确原稿生成文件；详见迁移记录。

## 产品首版限制

仅简报／阶段总结的短普通材料、单一material-basic-v1模板；不含正式红头、附件、表格、联合行文、原生Word修订或自动末页版记贴底。旧排版工具保留，但不等于自动纳入商品承诺。

只接收公开或明确获准在指定环境处理的非敏感资料。自动引文核对只支持UTF-8文本；其他原件需人工核对提取。规则确认、客户验收和数据标签均为声明，宿主仍须落实权限；本机脚本不联网不代表整个模型会话离线。

九个社区项目仍为候选参考，未宣称全部执行集成，不新增商业授权，不分发受限源码或字体。

## Obsidian配套
本版适配知识库0.1.1。使用[知识库操作手册](docs/KNOWLEDGE_WORKFLOW.md)中的knowledge.py命令，强制检查笔记→快照→交付的对应关系。所有10个Skills按需读取共同知识库契约；未指定知识库时仍可走原始结果流程。
