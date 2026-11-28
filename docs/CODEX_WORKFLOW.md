# Codex项目操作协议

## 固定路径与入口
项目根有 `project.py`。集群相对路径为 `dsh-gongwen-cluster/`，默认Vault为 `公文结果知识库/`。
`python project.py ...`始终切换到项目根，所有相对参数都相对该根；从其他目录调用时使用project.py绝对路径。
根 `.venv` 存在则使用其中解释器，不要求用户激活。没有.venv则使用当前Python，不静默安装。
Codex先按角色选Skill，再读取共同的[知识库契约](../dsh-gongwen-cluster/shared/knowledge-contracts.md)和[交付契约](../dsh-gongwen-cluster/shared/outcome-contracts.md)。
本适配不依赖DSH provider，不复制全库，不自动启用第三方插件或MCP。

## 先用合成演示验收环境

```bash
python project.py doctor
python project.py knowledge doctor
python project.py demo
python project.py demo --long
```

这些命令无模型调用，也不创建客户验收记录。demo默认新目录，明确指定存在的目录会拒绝覆盖。
输出含 `synthetic-vault/`（仅选集和固定系统资源）、`candidate/`、`delivery/`与 `demo-result.json`。
可编辑DOCX在交付目录内，具体文件路径以实际JSON结果为准；不要将整个目录认定成已审批稿。

## 真实任务：确认资料后才起草
先按知识库模板建立单位、交付规范、来源、事实、有效规则和任务；确认由真实用户完成。
本地Markdown不能证明资料获准发送给Codex使用的模型。未获准链路处理的资料不得放入会话。
真实任务不使用 `--allow-demo`。以下CASE-v1仅是新目录示例，不能覆盖已有记录。

```bash
python project.py knowledge prepare \
  --task "07_任务/CASE-01.md" \
  --output "公文结果知识库/70_导出/CASE-v1"
```

prepare通过后，由draft Skill按已确认章节编写 `runs/CASE-v1/candidate/document.json`，并制作 `draft-map.json`。
候选文件在快照外；按实际字节计算order/context/document三份哈希，不复用示例映射值。
review核对引文支持、事实和有效口径，style只调整表达，修改后再次审校与更新候选版本。

```bash
python project.py knowledge check \
  --case-root "公文结果知识库/70_导出/CASE-v1" \
  --document "runs/CASE-v1/candidate/document.json" \
  --map "runs/CASE-v1/candidate/draft-map.json"

python project.py knowledge deliver \
  --case-root "公文结果知识库/70_导出/CASE-v1" \
  --document "runs/CASE-v1/candidate/document.json" \
  --map "runs/CASE-v1/candidate/draft-map.json" \
  --workspace "runs/CASE-v1/delivery"

python project.py knowledge verify \
  --case-root "公文结果知识库/70_导出/CASE-v1" \
  --workspace "runs/CASE-v1/delivery"
```

这些命令的 `--vault` 默认是随附库；改用其他获准库需显式 `--vault "/实际库路径"`。
输出始终是 `candidate_pending_customer_acceptance`。用户在目标编辑器检查后，再按原[outcome说明](../dsh-gongwen-cluster/docs/OUTCOME_WORKFLOW.md)显式验收。
示例命令不提供自动accept；反馈/验收/实验等6类笔记不因填表而自动生效。

## 原工具和专业边界
需要非知识库模式可用 `python project.py outcome --help`；既有底层工具用 `python project.py cluster --help`。
不要用旧generate绕过任务和知识库交付链。原DOCX额外能力不等于当前商品承诺覆盖正式红头、表格或原生修订。
所有阻断保留；修改范围回任务笔记重新确认与导出，不仅改单独JSON使其过关。
