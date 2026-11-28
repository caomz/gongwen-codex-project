# 接入配套Skills：不再依赖临时拼接提示词

版本对：知识库0.1.1与集群0.2.0-alpha.2。总包提供两个完整目录，DSH仍只安装集群插件；Obsidian打开知识库目录。配套并不意味着自动发现用户路径。

## 给宿主的入口信息
```text
使用公文Skills 0.2.0-alpha.2和配套知识库0.1.1。
知识库根目录：<实际绝对路径/公文结果知识库>
集群根目录：<实际绝对路径/dsh-gongwen-cluster>
本次任务：07_任务/CASE-001.md
先运行knowledge.py doctor与prepare，再起草审校，最后check/deliver/verify。
不全库搜索、不代改确认勾选，技术通过不等于客户接受。
```

## 可执行流程
在集群根目录执行，下例是合成测试，不是客户任务：
```bash
python scripts/knowledge.py doctor --vault "../公文结果知识库"
python scripts/knowledge.py prepare --vault "../公文结果知识库" --task "80_合成演示/07_任务/DEMO-WEEK-01.md" --allow-demo --output "../公文结果知识库/70_导出/DEMO-WEEK-01-v1"
```
工作区必须与快照分开。候选稿和来源映射由宿主按专业Skills生成，并按实际order/context/document字节计算哈希，不复用演示值。
```bash
python scripts/knowledge.py check --vault "<库>" --case-root "<快照>" --document "<工作区>/document.json" --map "<工作区>/draft-map.json"
python scripts/knowledge.py deliver --vault "<库>" --case-root "<快照>" --document "<工作区>/document.json" --map "<工作区>/draft-map.json" --workspace "<新的交付目录>"
python scripts/knowledge.py verify --vault "<库>" --case-root "<快照>" --workspace "<交付目录>"
```
替换尖括号路径，重复执行使用新目录。交付增加knowledge-link.json，将本次handoff与产品manifest绑定；原outcome verify检查产品链，但不替代知识库对照。所有成功状态仍是待客户验收。

## 模板边界与写回
[[90_系统/integration/模板字段映射]]明确8类自动准备模板、6类人工记录模板。反馈、验收、实验JSON由宿主按原Schema整理，真实用户确认后执行outcome的feedback/accept/measure；没有后台同步或自动批准。
规则更新后新建或归档旧卡，递增知识版本，再重新导出，不往旧快照中写context-v2.json。旧验收不得挪用到新文稿。

## 合成联调
在知识库根目录运行：
```bash
python "90_系统/tools/run_compatibility.py" --cluster "<集群绝对路径>" --output "<尚不存在的QA目录>"
```
只复制演示任务选中的文件，不读取或临时复制真实业务区；执行明确指定的已审查集群工具，不自动下载、不调用模型、不安装字体。演示候选是预写夹具，不证明模型生成质量。需要本机已有示例字体及运行依赖。
