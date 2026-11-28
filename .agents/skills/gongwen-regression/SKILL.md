---
name: gongwen-regression
description: "用户要求回归测试、检查Skills与Obsidian配套、验证修改或检查发布件时使用。实际运行本项目测试并保留失败；不用于代写材料或模拟客户验收。"
metadata:
  version: "0.1.0"
  license: "MIT"
---

# 项目回归与交叉验证

先读[项目回归说明](../../../docs/REGRESSION.md)与[项目约束](../../../AGENTS.md)。
项目根是包含 `project.py` 的目录，不是本Skill目录。

1. 运行 `python project.py doctor` 与 `python project.py check`。缺依赖时报告缺项；只有用户允许安装时才执行 `python project.py bootstrap`。不安装字体、Codex或Node，不修改全局配置。
2. 运行 `python project.py test`。默认生成全新的 `runs/regression-时间/`，保留各组日志、JUnit和summary。原618项与Codex适配测试分组，反复执行不累加独立用例数。
3. 需要验证生成链时，运行 `python project.py demo` 和 `python project.py demo --long`。这两条命令使用预写合成内容，不证明模型自动写作或客户接受。
4. 查看 `summary.json`，任何失败、错误、未完成或跳过都不能声称“完整通过”。因Windows或权限缺少POSIX夹具而跳过时，保留记录，在Linux/WSL2进行严格复测，不改断言。
5. 发布件另外运行 `python project.py verify-release`。不要通过重新计算清单、删测试、放宽检查或改确认字段掩盖问题。项目变更后校验不匹配是预期提示，重新审查后再显式更新发布材料。
6. 报告本次真实结果、解释具体失败、标注运行时与环境。没有Codex登录会话、Obsidian/Word/WPS图形环境或视觉检查就明确未测。

不扫描真实业务库，不上传资料，不自动执行 accept/feedback，不替用户授权。

## 明确请求Darwin式Skills优化时
先读[受控优化协议](../../../docs/skill-evolution/SKILL.md)，从 `python project.py evolve check` 开始。
新候选不在默认发现目录；没有独立模型执行与留出证据，不把程序回归通过说成Skill更好，不激活候选。
普通材料任务不进入该维护流程，不读取整个业务库或代用户确认。
