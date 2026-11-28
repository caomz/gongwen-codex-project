# 配套知识库操作手册

版本对：集群 `0.2.0-alpha.2` ＋ 知识库 `0.1.1`。笔记协议仍为1.0，订单与上下文仍为1.0，文稿仍为2.0；新快照协议为1.1。旧0.1.0知识快照不静默迁移，保留归档并从笔记重新导出。

## 路径与边界
知识库是外部业务数据，不随插件自动扫描。即使两个文件夹在同一总包中，使用时仍须提供 `--vault`。配套包内 bridge 的SHA256已固定；本地修改它后必须重新审查与配套测试，不应只改锁文件以绕过检查。执行本地已审查代码不等于可信环境认证。

在集群根目录先执行：
```bash
python scripts/knowledge.py doctor --vault "../公文结果知识库"
python scripts/knowledge.py prepare --vault "../公文结果知识库" --task "80_合成演示/07_任务/DEMO-WEEK-01.md" --allow-demo --output "../公文结果知识库/70_导出/DEMO-WEEK-01-v1"
```
路径含空格时必须加引号。再次执行使用新目录名，不能覆盖。

上一步不生成候选稿。宿主按专业Skills在独立工作目录保存document.json/draft-map.json，先review，再运行：
```bash
python scripts/knowledge.py check --vault "<库绝对路径>" --case-root "<快照目录>" --document "<工作目录>/document.json" --map "<工作目录>/draft-map.json"
python scripts/knowledge.py deliver --vault "<库绝对路径>" --case-root "<快照目录>" --document "<工作目录>/document.json" --map "<工作目录>/draft-map.json" --workspace "<新的交付目录>"
python scripts/knowledge.py verify --vault "<库绝对路径>" --case-root "<快照目录>" --workspace "<交付目录>"
```
尖括号路径须替换。最终交付另附knowledge-link.json；原outcome verify仍可检查产品交付链，但只有knowledge verify同时检查当前知识笔记与该快照的推导关系。

## 反馈、验收与实验
保持原 `docs/OUTCOME_WORKFLOW.md` 的accept/feedback/measure接口。这三种操作没有被知识库连接器自动调用；人工卡片本身也不构成已执行回执。对应JSON必须符合原Schema，用户实际确认后才允许执行。原生Word修订仍未实现。

## 失败处理
任何命令退出非零：不得将工作区标记完成。失败可能留下不完整工作区，先保留检查，再用新目录重试；不自动覆盖或强制删除。脚本错误只输出固定码，不输出笔记正文。环境依赖和字体安装须由操作者显式处理。

## 历史与当前
知识笔记或引用文件改动后，旧快照对照当前库会拒绝；这不是原交付自动失效的业务判定。原outcome verify可验证历史交付内部自洽。需要将旧稿改成新稿时，重新导出、起草、审校、交付、验收，不复制旧确认。
