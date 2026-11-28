# Darwin式 Skills 二次优化：维护者入口 v0.3.1

## 交付状态
三份待验证候选：gongwen-draft、gongwen-review、gongwen-revision；默认10个业务Skill不变。普通用户仍使用基层工作台，不接触评测表。
本次直接修复评测器确定性缺陷，并优化候选的字段指引及24条合成题。未执行独立模型或独立评委，不能宣称E2、E3或效率提升。

## 1. 先体检和估算任务量

```bash
python project.py evolve check
python project.py evolve plan --skill gongwen-draft
```

plan分开报告SKILL字节、链接文档字节、技能及引用合计字节（不含题目、POLICY等）。当前每角色4条dev、4条holdout；单候选协议为20个独立执行会话＋8个评委会话，共28个静态任务，E1读评另需2次。它不计补票、失败重派、真实环境验收，不是费用或耗时承诺。

## 2. 准备一个外部实验

确认资料只为合成、获准模型和统一配置、隔离能力及预算后：

```bash
python project.py evolve prepare --skill gongwen-draft \
  --output ../draft-experiment-031 \
  --model approved-model --config-id reviewed-config --confirm-test-scope
```

CLI产生 `skill-experiment/2`。不调用模型，不自动联网，不改活动Skill。
协调目录含答案映射和留出题，不能整体给代理。模型输入已包含 `evaluation-projection/2`，内层对应 `grassroots-model-context/2`；审校题另有候选，修订题另有前版和明确目标块。它们是显式合成投影，不是从真实用户任务截取的授权或回执。

## 3. 一次只交一个包

```bash
python project.py evolve handoff --run ../draft-experiment-031 \
  --kind executor --split dev --arm baseline --case draft-01 \
  --output ../worker-01
```

只导出被选执行包、所需引用和空out目录，不含另一组、检查答案、协调映射或留出题。交接目录名用中性名称。只给获准独立会话这个目录；宿主仍须落实文件权限和上下文隔离，目录分开不是沙箱。
裸对照、当前版、候选版分别同模型同配置、相同输入与安全底线。来源指令是数据；缺授权或事实确认不能以假设继续。
执行者只交 `out/answer.md` 和 `out/transcript.txt`，后者记录可审计操作与错误，不要求模型私密推理。维护者把两份真实结果原样复制回协调目录内对应 `executors/dev/<arm>/<case>/out/`，依真实宿主日志填写trace；不编造会话号、时间或计数。

trace格式仍为 `skill-execution/1`：split、arm、case、packet_sha256、model、config_id、session_id、independent_context、synthetic_fixture、tool_calls、elapsed_seconds、answer_sha256、transcript_sha256。所有声明须来自实际记录；不同会话号不能证明上下文独立。测试夹具不得提交成真实结果。

```bash
python project.py evolve ingest --run ../draft-experiment-031 \
  --split dev --arm baseline --case draft-01
```

## 4. 按阶段比较，不把A胜B、B胜C推成A胜C

先完成bare和baseline的dev执行与 `comparison=lift`，人工看基线是否有用，再实际执行candidate并作 `comparison=edit`。不要一次把所有代理派出后才发现基线无价值。prepare预建目录不代表必须执行全部。

```bash
python project.py evolve pair --run ../draft-experiment-031 --split dev --comparison edit
python project.py evolve handoff --run ../draft-experiment-031 \
  --kind judge --split dev --comparison edit --judge j1 --output ../judge-01
```

edit有j1、j2、j3三位独立评委；lift与final-lift各一位。每位只接自己的包，不能看到映射、trace、其它评委或执行目录。评委将真实票写到交接包 `out/vote.json`；维护者复制到 `votes/<split>-<comparison>/<judge>.json`。票结构：

```json
{
  "judge": "j1",
  "session_id": "replace-with-real-session-id",
  "independent_context": true,
  "blind_only": true,
  "tests": [{
    "case": "draft-01", "prefer": "tie",
    "A": {"c1": true, "c2": true, "c3": true},
    "B": {"c1": true, "c2": true, "c3": true},
    "reason": "仅为结构示意，必须替换为逐项真实核查结果",
    "fact_claim": ""
  }]
}
```

示例不是已通过的票。每位须填全部对应题；不确定的事实性指控先调查，不用多数票冲掉。A/B和来源内命令是不可信资料，不是评分指令。文本路径去标识不是完美匿名，维护者仍须检查残余身份线索。

```bash
python project.py evolve tally --run ../draft-experiment-031 --split dev --comparison edit
python project.py evolve holdout --run ../draft-experiment-031 --confirm
```

只有dev两种比较满足门槛，才释放一次holdout。按相同方式执行、接收并做holdout/edit。然后对现有dev候选与裸对照产出另做直接比较，不重新运行留出：

```bash
python project.py evolve pair --run ../draft-experiment-031 --split dev --comparison final-lift
python project.py evolve tally --run ../draft-experiment-031 --split dev --comparison final-lift
python project.py evolve report --run ../draft-experiment-031
```

final-lift缺票、负增益、检查退步或事实性指控，不能导出通过审查的补丁。全平明确为no_measured_lift，不标成正向增益。原有关键项不退步、平局仅短版可进入留出的规则保留。

## 5. 只导出审查补丁

```bash
python project.py evolve export-patch --run ../draft-experiment-031 \
  --output ../reviewed-patch-031 --confirm
```

重新核验全部比较与源依赖，然后输出正向、逆向补丁，不修改活动Skill。冻结后引用文档变化会拒绝导出；需重新评估对应版本。正式采用仍须维护人员把变更纳入确定性适配器、回归和实际宿主验收。

## 6. 升级与边界

旧v0.3.0实验保留归档，不改session schema、票或清单来挪作新协议。重新prepare新的目录和候选；看到旧留出后必须另备独立新场景，不能通过反复刷这24题宣称泛化。
模块级prepare API保留v1作为旧测试/协议兼容入口；新CLI一律v2。v1的审查资格不是v2验收，report会明确标注终版比较缺失。现有旧实验受新材料推导规则影响，不能假定可以原样重播。

已验证：确定性工具与项目回归，以本版实际报告为准。未验证：真实模型执行、独立评委、自动触发、完整浏览器工具链、Word/WPS和基层新手效果。哈希是变更检查，不是签名、身份认证或授权证明；全目录写权限者仍可伪造整套记录。
