# 开发与复测

## 本地测试

```bash
python -m pip install -r requirements-dev.txt
node --test tests/*.test.mjs
python -m pytest -q tests
(cd vendor/official-doc-writer && PYTHONPATH=. python -m pytest -q)
python scripts/cluster.py self-check
npm pack --ignore-scripts
```

这些命令需要相应本机工具；Python依赖安装需要用户授权及可信来源。测试使用合成资料，不使用真实业务公文。
`npm pack --ignore-scripts`仅打包，不发布到npm。Node provider只有标准库依赖，无postinstall/prepare脚本。

添加专业技能时同步更新 `registry/skills.json`、其 `SKILL.md`、角色路由、任务契约、测试、文档与版本。
不能只增加一个文件夹就声称provider会自动发现它。变更vendored引擎先记录修改及来源，再更新锁；不能删除校验来掩盖来源不明的变更。

## 目标环境验收

本地JS独立测试的Node版本不等于DSH运行时版本。发布前必须在 `engines.dsh` 声明的真实宿主中测试。
阶段结果的 `passed` 仅代表其范围内通过；模型写作质量、证据真实性、版面视觉、审批状态分别记录。
一个MIT项目能读取资料，不意味着可以绕过宿主权限或对外发送资料。

## alpha.2回归纪律

`tests/test_release_gates.py`与二次复核包的14条反例保持字节一致；不能通过删除、跳过或改写其断言使结果变绿。新增硬化用例在`tests/test_hardening.py`。旧集群测试只更新两处既有语义：正向任务用例按合法交付矩阵选择交付形式；含数量文字的任何改写转为人工复核。相应拒绝路径有新增测试。引擎104条历史测试保持不变。

测试使用临时合成仓库/文件，不触碰用户配置或网络。Git辅助程序测试仅尝试创建无害本地标记，修复后标记不得出现。多文件DOCX/报告写入不是整体事务；报告发布失败可能留下完整DOCX，但命令仅输出一次失败，不声称整批成功。使用新工作区运行pipeline可避免覆盖旧交付。
