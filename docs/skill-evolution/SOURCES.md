# 上游来源、实际读取范围与改造说明

核对日期：2026-11-26。用户指定仓库与Releases为本轮设计依据。

| 来源 | 实际核对内容 |
|---|---|
| https://github.com/alchaincyf/darwin-skill | README：行为评测、对照、留出集、证据等级与人工检查点。 |
| https://github.com/alchaincyf/darwin-skill/releases | 当前页面最新发布 v3.0.2，11月18日；v3.0.1为盲评路径去标识，v3.0.2改善缺票与重跑提示。 |
| https://github.com/alchaincyf/darwin-skill/commit/5a8e633a20ea5bb2bf8b9c697c6da04ad85740ba | 发布提交标识及该次差异。 |
| https://github.com/alchaincyf/darwin-skill/blob/master/SKILL.md | 当前可读正文 metadata 为3.0.2；核对流程、证据定义、保护身份层与失败分支。 |
| https://github.com/alchaincyf/darwin-skill/blob/master/references/eval-protocol.md | 核对执行/评审分离、盲评、泄题风险与“无人确认时带假设继续”的原文要求。 |
| https://github.com/alchaincyf/darwin-skill/blob/master/LICENSE | 仓库MIT许可信息。 |
| https://developers.openai.com/blog/skills-agents-sdk | 项目级Skill、AGENTS与按需读取的说明，作为项目集成参考。 |

**不是上游镜像。** 本环境未成功下载上游完整固定版本源码，也未取得完整 darwin.py 的可运行副本；可读正文来自上述master页面，不能声称已逐字证明等同于标签归档。发布提交用于溯源，不是捆绑代码的字节锁。没有复制或执行上游脚本，未复现上游研究数字、分数或性能结论。`scripts/skill_evolution.py` 是本项目独立编写的受控适配实现，兼容性只限本文件记录的理念和协议，非其CLI替身。

## 采纳与有意不同

- 采纳：实际产出优先、裸对照/当前/候选、开发与留出分开、随机A/B、独立评委、事实性问题阻断、平局偏向短版、保留人工决策和逆向补丁。
- 公文场景覆盖：缺授权或事实确认必须停止，不沿用上游“无人回复则带假设继续”的执行提示。三组使用一致安全底线，bare因此是“无业务Skill”而非无任何约束。
- 不在活动Skill目录放实验快照；不扫描业务知识库，不自动下载、联网或派代理。
- 本轮没有E2环境，正式业务Skill保留原字节；只交付三份结构精简候选，不冒充已通过行为棘轮。
- 检查项采取更保守的逐项不退步门槛：任一评委报告关键失败或任一旧通过项转为不通过，均停止进入下一阶段；不只比较总数。
- 不实现自动3轮演化与重跑；一次实验一个候选、holdout一次。失败的运行原件保留，不在同一输出目录覆盖。
- 本地目录与哈希不等于操作系统沙箱或签名。会话ID、模型配置与独立性是提交方声明；需要实际宿主审阅。没有认证runner，就不能保证声明真伪。
- 本套24题来自历史本地故障的合成改写；12 dev、12 holdout均随包公开，作者知道题目。可防程序误混用，不能证明统计泛化或客观隔离。
- E2范围：给定接口投影后的起草/审校/修订文本行为；不是Word排版、原稿授权或完整浏览器工具链。E3仍需真实环境。

不以“根据达尔文”宣传本项目经上游作者认证或已经证明能力提升。

## v0.3.1 本轮重新核对
再次直接读取仓库主页、Releases、master/SKILL.md、master/references/eval-protocol.md和5a8e633提交差异。发布页可见最新仍为v3.0.2。固定标签raw和完整darwin.py本轮未能获取，容器直连DNS失败；未执行上游脚本。
补入与上游Phase4第2步相对应的终版对无Skill直接比较，并修复本项目自有评测器缺陷。这不是上游完整实现，不声称完成其所有阶段。无子agent能力时不伪造独立评委。本次无E2/E3，三候选未激活。
