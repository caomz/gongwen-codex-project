> 默认产品入口见[OUTCOME_WORKFLOW.md](OUTCOME_WORKFLOW.md)。本页保留底层接口，layout现在必须提供唯一DOCX及匹配生成报告；release须接续真实审计并使用严格清单，历史结果须重做。

# alpha.2工作流、确认和阶段接收

这是本地确定性执行与证据接收接口，不是自动发文系统，也不是DSH宿主验收报告。

## 1. 最短可执行流程

在项目根目录执行。`run-demo`必须是尚不存在的新目录，父目录须存在：

```bash
python -m pip install -r requirements.txt
python scripts/cluster.py doctor
python scripts/cluster.py self-check
python scripts/cluster.py pipeline examples/document.json \
  --task examples/task-format.json --workspace run-demo
```

会生成输入/任务的原样副本、DOCX、生成报告、独立结构检查、三份阶段结果和三份接收回执、delivery-manifest.json。三个阶段是layout、docx-audit、release。各阶段核对真实文件与前序版本；交付清单明确保留人工待核项。

返回`ok:true`表示这条技术流程执行成功，最终status为`technical_checks_completed_manual_review_required`，`final_issue_approval:false`。不表示事实审核、字体授权、目标Word/WPS验收或签发审批完成。

工作区包含完整原稿，不应上传到公开仓库。既有工作区一律不覆盖；生成失败可留下完整或部分诊断产物，不能当成成功交付。确认失败、被阻断任务不会进入生成。

## 2. 独立内容确认

正式排版不能只设置文稿里的`user_confirmed:true`，也不能在排版指令中临时添加`--confirm`。用户实际核对过原稿后，由获得授权的调用者单独执行：

```bash
python scripts/cluster.py confirm document.json --task task.json \
  --actor "实际核对人声明" --acknowledge -o confirmation.json
python scripts/cluster.py generate document.json --task task.json \
  --approval confirmation.json -o output.docx
```

也可把`--approval confirmation.json`传给pipeline。确认绑定task_id、原稿字节和任务文件字节的SHA256；修改空白、日期、模式、正文或任务后都需要新记录。

actor是调用者声明，不是认证身份。这是普通本地JSON证据，没有数字签名，不能抵御可同时改写所有文件的人。宿主必须阻止模型未经真实授权调用confirm。正式排版还受字体、待核事实等原有检查约束，确认记录不会绕过它们。

单独使用vendor底层CLI时`--confirm`仍保留为显式本地调用者声明；低层Python API不提供宿主鉴权。集群应只通过上述入口执行正式排版。

## 3. 接收外部模型/专业Skill的阶段结果

工作区内保存任务、实际输入、阶段结果和产物；artifact路径使用工作区相对POSIX路径，不允许越界或符号链接。阶段schema版本为1.1，不自动接受旧1.0结果。

```bash
python scripts/cluster.py accept-stage 01-stage.json \
  --workspace run-demo --task task.json --input source.json \
  -o 01-receipt.json

python scripts/cluster.py accept-stage 02-stage.json \
  --workspace run-demo --task task.json --input document.docx \
  --previous 01-receipt.json -o 02-receipt.json
```

这里的相对文件名均相对于`--workspace`，不是进程当前目录；工作区内文件须已存在，回执文件须不存在。上例是接口示意，pipeline生成的同名回执已存在时会拒绝覆盖，不要把示意命令再对同一工作区执行。

结果对象至少包括：

```json
{
  "schema_version": "1.1",
  "task_id": "与任务完全相同的标识",
  "step": 1,
  "skill": "gongwen-layout",
  "status": "manual_review_required",
  "input_file_sha256": "实际输入文件的64位小写SHA256",
  "previous_receipt_sha256": null,
  "findings": [],
  "artifacts": [{"path": "document.docx", "sha256": "实际产物的64位小写SHA256"}],
  "unverified": ["尚未进行Word/WPS验收"]
}
```

这是结构说明，字符串占位符不是有效哈希，不能直接提交。pipeline会产生具有实际哈希的示例结果。

接收器拒绝：未知角色、任务不匹配、跳步、伪造或变动的文件哈希、工作区越界、有error还标passed、前序产物变更、未完成状态。DOCX诊断阶段还会重新执行结构检查，并核对提供的报告与实际结果一致。release不能标passed；本版不自动确认最终验收。

哈希回执证明的是文件版本关联，不证明模型确实完成了自然语言事实核查，也不证明某个人签发过文件。

## 4. 合法任务与交付矩阵

|task|deliverable|说明|
|---|---|---|
|draft|text / docx|起草仍由宿主模型执行|
|polish|text / docx|优化后必须回审|
|review|text / report|本版不生成DOCX审校报告|
|format|docx（须显式）|pipeline可执行的唯一任务|
|diagnose|text / report|检查报告，不把输入DOCX当交付DOCX|
|revise|docx（须显式）|当前计划仍带原生修订未接通阻断|
|deliver|report（须显式）|汇总已有证据，不生成新稿|

draft/polish/review/diagnose省略deliverable默认text；其他三类必须显式给出合法值。敏感/涉密类别仍带部署环境审批阻断，不通过参数静默解除。

## 5. 数量与字体检查的限制

polish保护检查数量所在字段、表格位置、顺序及上下文；对数字文字的局部改写保守阻断，允许人工核查并重新确认，不会自行裁决事实。即便返回ok，automatic_acceptance始终为false。

DOCX检查覆盖实际被引用的页脚、PAGE域完整结构、奇偶/首页配置，以及普通正文、标题、表格、页脚run的直接字号与样式继承。未知样式会报告不覆盖；可配置机关标志字号、元数据多字体角色、主题字体和复杂文字渲染仍明确列为未检查。XML字体名检查不证明本机实际命中了字库，也不证明字体许可。
