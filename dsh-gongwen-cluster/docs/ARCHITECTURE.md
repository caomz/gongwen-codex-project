# 架构：一个产品入口，专业职责分离

## 设计决策

不是“一个仓库对应一个Skill”。九个仓库存在功能交叉，直接装入九份全流程说明可能造成相互竞争的写作、排版和文件修改规则。
本工程按专业责任划分角色，同一角色可以选择经过审阅的不同底层实现；一个上游也可为多个角色提供资料，但由总控维持唯一任务状态。

```text
用户 / DSH会话
      │
      └─ gongwen-orchestrator（只路由和汇总）
              │
              ├─ intake → genre → draft → review ↔ style
              ├─ layout → docx-audit → release
              └─ docx-audit → revision（外部引擎待接）
                         │
共享事实台账 + document.json + findings + 文件SHA256
                         │
附件v2代码引擎 / 经审核上游参考 / 未来明确接通的执行适配器
```

## 专业角色

| Skill | 专业职责 | 当前实现 |
|---|---|---|
| `gongwen-orchestrator` | 公文任务总控 | planning+local-stage-acceptance |
| `gongwen-intake` | 资料与事实台账 | model-guided |
| `gongwen-genre` | 文种与结构设计 | model-guided |
| `gongwen-draft` | 公文内容起草 | model-guided |
| `gongwen-review` | 事实与内容审校 | model-guided+local-check |
| `gongwen-style` | 行文表达优化 | model-guided |
| `gongwen-layout` | DOCX专业排版 | local-tool |
| `gongwen-docx-audit` | Word结构诊断 | local-tool |
| `gongwen-revision` | 修订与格式修复 | external-required |
| `gongwen-release` | 交付与人工验收 | model-guided+local-check |

每个角色各有 `skills/<name>/SKILL.md`。provider只在目录阶段返回名称和描述，完整正文在取用时读取。
没有将十份完整说明同时塞进初始提示词。共用约束位于 `shared/contracts.md`，避免各自发明日期字段、附件类型或事实规则。

## 交接与最小权限

`schemas/task.schema.json` 定义任务类型与交付目标；`schemas/document.schema.json` 继承附件v2的数据契约；`schemas/stage-result.schema.json` 定义阶段状态、证据与问题结构。
事实台账和提纲目前是模型侧结构化约定，并没有宣称所有自然语言结论均能通过机器完整验证。

|角色|允许写入|不得越权|
|---|---|---|
|资料台账|事实、出处、待确认事项|把缺失信息补成事实|
|文种设计|文种理由、提纲、待核项|修改来源、擅定机关关系|
|起草|依据台账形成正文块|编造数字、成效、政策文号|
|审校|问题清单和修改建议|静默改稿或自我审批|
|表达优化|经授权的表达修改建议|改事实或追求绕过AI检测|
|排版|DOCX样式和排版结果|改正文与签发信息|
|结构诊断|只读问题与检查范围|将有限检查当完整合规认证|
|修订|原稿保护、修订方案|缺引擎时假称生成原生修订|
|交付验收|交付清单与人工待核|代替单位发文审批|

`guard --scope format` 比较结构化正文和元数据；`polish`检查受保护元数据和数量所在字段、位置及上下文（保守检查）。
这些是辅助回归检查，不是语义验证器，不能发现所有人名、机构和表述含义的变化。

## 三层产品结构

**插件层**：DSH bundle负责安装、配置和卸载；provider向 `ctx.skills` 注册专业角色。
**技能层**：说明何时做、做什么、交付什么、何时停止；可独立测试和替换。
**执行层**：Python确定性处理文档，未来适配器按同一输入/输出契约接入。模型能力不伪装成确定性代码结果。

## 扩展路线与准入条件

第一优先：真实DSH安装/卸载/重载与最短排版链验收。
第二优先：选一个MIT上游做**真正执行适配器**，例如Word修订；同一份输入用原工具与适配器比较，检查修订可接受/拒绝、批注、表格与页眉页脚保留。
第三优先：接入可选写作知识、单位模板和批量修复；每项都有版本、来源和领域样例验收。

不靠Skill数量衡量效果。应持续记录：正确路由率、事实变化、用户确认次数、修改可追踪性、目标Word/WPS显示效果、单次任务成本。

## alpha.2执行与接收边界

增加`confirm`（独立版本确认声明）、`accept-stage`（按1.1契约接收证据）和`pipeline`（仅format的确定性三阶段）。`plan`依然不执行模型起草。阶段结果包含task_id、step、实际输入文件哈希、产物哈希和前序回执哈希；接收时验证工作区范围、真实文件、角色、顺序、阻断状态并递归复核前序，不能只改accepted字段。

回执的accepted只表示证据契约接受，不表示事实真伪、作者身份、发文批准或完整格式认证。控制工作区全部文件的人仍能重写整条记录；真实权限必须由宿主提供。完整用法见[工作流](WORKFLOW.md)。
