> **当前集群本地补丁2.0.1+outcome.1：追加预期版本绑定、OPC完整性与未知字段隐私修复；下文保留历史说明，当前能力以根README为准。**

> **集群补丁说明：本目录已由v2.0.0修补为2.0.1+cluster.2，不再是原包的逐字副本。**
> 修复了安全写入、文件身份检查、真实页脚引用及生效字号检查、依赖退出码、输入/规范化哈希区分。底层CLI正式排版需显式调用者声明；集群CLI另要求独立版本确认记录。低层Python API不承担宿主授权。完整变更见集群`docs/FIXES-alpha.2.md`。以下是保留的v2历史使用资料；发生差异时以集群文档为准。

# official-doc-writer 2.0.0

基于用户提供的 `official-doc-writer.zip` v1.0.0直接优化的可运行版本，不是另一套社区技能合集。保留原技能名、MIT声明、原有规范资料与写作提示；生成业务统一到一个核心。

**定位：公文起草辅助、一般版式DOCX生成、输入与结构检查。不是自动签发系统，也不是完整国标认证工具。**

## 安装与首次使用

Python 3.10或以上。依赖版本固定为本次测试使用版本，不表示“最新版”。将完整 `official-doc-writer/` 目录放到宿主实际配置的技能目录。不要只复制 `SKILL.md`。本次未接入用户DSH，未验证其扫描路径；若原技能已经能加载，备份原目录后在同一位置替换最稳妥。

以下命令均在技能根目录执行。依赖安装会使用用户配置的软件源；离线环境须事先准备审核过的依赖包。运行生成器本身不联网。

```bash
# 建议使用独立虚拟环境；这一步由用户主动执行。
python -m venv .venv
# Linux/macOS: source .venv/bin/activate
# Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt

# 只读检查依赖与字体；缺字体不自动安装。
python scripts/doctor.py
python scripts/install_fonts.py --check

# 先检查数据，再生成Word和报告。
python scripts/validate.py examples/material_notice.json
python scripts/generate.py examples/material_notice.json -o output.docx
python scripts/check_docx.py output.docx
```

已有输出默认拒绝覆盖；确认需要覆盖时加 `--overwrite`。父目录须预先存在。`--report` 可指定报告JSON的路径。输入、输出和报告不允许指向同一文件，拒绝写入符号链接。

新包不包含任何字体文件。用户在操作系统中使用已获适用授权的本地字库。只读检查会读取字体内部family名称；不以文件名或替代字体命中冒充目标字体已安装。详情见 `fonts/README.md`。

## 本次实际修复

| 原版问题 | v2实现 |
|---|---|
| 两套生成器字段/版式冲突 | 唯一核心 `official_doc_writer/generator.py`，原入口改为适配层 |
| 空数据、未知文种、正文字符串仍生成 | 生成前校验；错误结构直接阻断 |
| 抄送列表导致TypeError | 抄送统一为列表 |
| 日期/附件采集丢失，预览确认卡住 | 重写状态转移，支持指定日期、附件名称、返回、编辑、确认、取消 |
| 签发人和机关署名混用 | `signatory` 与 `issuer_signature` 分开；旧上行文歧义signer明确拒绝 |
| 自动补当天日期、办公室、结尾 | 删除这些隐式补写，只排用户明确提供的文字 |
| 下边距错误、缺页码 | A4与37/35/28/26毫米边距；连续PAGE域及奇偶页脚 |
| 横线用重复字符模拟 | 红线使用全版心段落边框，版记使用表格边框 |
| 四级标题识别残缺 | 显式正文块＋四级原生Heading样式；清除模板继承斜体 |
| 字体“检查”实际安装 | `--check`只读；原自动安装入口停用 |
| 附件只有名称 | 明确报告；提供正文块时生成附件新页，可含简单表格 |
| 无可执行回归测试 | `tests/`自动测试、独立DOCX检查、3份经渲染检查的虚构样例 |

## 新接口

```python
from official_doc_writer import generate_document

payload = {
    "schema_version": "2.0",
    "doc_type": "通知",
    "mode": "draft",
    "layout_profile": "material",
    "header_mode": "none",
    "title": "关于资料核对的通知",
    "body_blocks": [
        {"kind": "heading", "level": 1, "text": "一、核对范围"},
        {"kind": "paragraph", "text": "请按照已经确认的资料目录进行核对。"}
    ],
    "pending_items": ["待用户确认发文机关与实际成文日期"]
}
report = generate_document(payload, "output.docx")
# Python函数返回报告，不自动写报告文件；CLI会同时写入.report.json。
print(report["status"])
```

完整字段见 `schemas/document.schema.json`；交叉字段规则由 `prepare_document` 再校验。不要把正文字符串传成 `body_blocks`。生成器不负责自动写稿；写作由宿主根据资料和 `rules/writing.md` 完成，再交给确定性排版模块。

## 模式及边界

`draft` 为草稿；即使缺字库也可生成，但报告明确提示目标软件可能替换字体。`formal` 是“正式排版待人工验收”：要求关键字段、明确行文方向、内容确认、完整附件及字体可用；并不表示获得签发批准或全部格式合规。未由用户确认，不传 `--confirm`。

`material` 是普通材料；`general` 是一般公文。预印纸模式只保留本版的固定版头位置，不自动读取单位纸张参数，不保证与任意预印纸匹配。

**明确尚未完成：**

- 版记自动贴到末页版心下边缘。目前为末尾连续表格，报告发出 `IMPRINT_FLOW_ONLY` 警告，须人工调版。
- 信函/命令/纪要特定版式、联合发文、多签发人、横向附件、既有复杂DOCX无损修复、Word原生修订与批注。
- 逐页22行×28字、标题语义回行、字号实际字形与打印位置的跨Word/WPS认证。默认28磅行距属于实施参数，不是标准原文。
- 事实真实性、政策有效性、签发权限、字体授权与印制装订的自动核验。

## 测试与示例

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

`TEST_REPORT.md` 记录实际执行结果、环境与未测试项目。`examples/` 包括普通材料、电子红头含附件、上行请示和旧接口输入。`examples/outputs/` 中的3份DOCX及报告使用虚构资料，不能直接当真实公文使用。

样例渲染时通过临时配置读取原附件字体，未安装到系统、未复制入发布包；你本机仍须单独具备适用字体。样例报告的字体结果属于测试环境，不代表你的电脑。

## 目录与迁移

- `official_doc_writer/`：输入契约、单一生成器、只读字体检查、独立结构检查与CLI。
- `scripts/`：薄入口、修复后的对话模块及保留的写作提示。
- `rules/`：写作规则、文种说明、格式实施矩阵。
- `schemas/`：JSON Schema。
- `references/`：从原附件保留的规范转录资料，未冒充官方发布原件。
- `tests/`、`evals/`：自动测试与实测记录。
- `MIGRATION.md`、`CHANGELOG.md`、`SECURITY.md`：接口变化、修复说明与安全边界。

原 `scripts.generate_official_doc.create_official_document`、根目录 `generate_document` 和5个 `create_*` 入口仍可调用；旧 `OfficialDocumentGenerator().add_*()` 增量接口不再保留。详细字段对照和行为变化见 `MIGRATION.md`。

## 来源与许可

原作者信息和原MIT许可完整保留在 `LICENSE`。本次新增代码基于附件问题重构，没有拷贝9个社区仓库的代码或大段技能文本。字体不随包提供；依赖库的各自许可不因本包MIT而改变。`PROVENANCE.json`记录原包及保留源文件哈希。
