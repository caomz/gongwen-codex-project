# Codex目录约定与兼容边界

核对日期：2026-11-25。以下两项来自本次读取的OpenAI官方说明，不据旧帖子猜测。

- 项目技能放在 `.agents/skills/<name>/SKILL.md`；必要字段是name和description，按需读取正文。
- 项目根的 `AGENTS.md` 提供持久项目说明。未发现Git根时应从当前项目根启动。

来源：
- https://developers.openai.com/codex/skills （本次重定向到 https://learn.chatgpt.com/docs/build-skills ）
- https://developers.openai.com/codex/guides/agents-md （本次重定向到 https://learn.chatgpt.com/docs/agent-configuration/agents-md ）

本包使用真实文件，不依赖Windows符号链接；不使用过时的 `.codex/skills` 目录，不把文件装到用户家目录。
不会增加不受限制的sandbox、自动批准、远端MCP、API密钥或固定模型配置。没有提供Codex安装器或账号。
11个Codex Skill中，10个是原专业Skill的受检视图，1个是项目回归Skill；不是新增11个可并行运行的进程。
官方目录约定检查和静态加载结构检查不等于真实Codex已发现/触发：本环境未安装Codex，未运行登录会话或模型任务。
项目Python/Node测试可独立于Codex执行。本次测试Linux，其他平台另行验收。
