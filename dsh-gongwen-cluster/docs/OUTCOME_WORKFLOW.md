# 周期材料送审包：操作与验收

## 0. 与旧版本的区别
0.2.0-alpha.1保留十个Skill名称和DSH provider接口，新增结果导向数据契约及本地工具。默认产品不再以「万能公文写作」「多个开源工具集成数量」为价值主张。

专业技能仍由宿主模型按需执行。本地脚本不会自动调用云模型，也不在后台自动起草。用户通过自然语言给材料，宿主按Skill整理JSON；JSON命令是维护/复现接口，不要求最终客户掌握它。

## 1. 试点准入与交付范围
先用1—2位明确获准的真实写作者做一类重复材料。收集用途、期间、章节、篇幅、模板和目标软件；首次使用3—5份获准范文足够评估，不要求十年原始文稿。

只处理公开或获准在指定环境处理的非敏感资料。模型调用、日志、备份、客服支持均属于链路。敏感和涉密任务不属于本产品路径。授权/分类由用户与部署方负责，本工具不自动判密或认证环境。

本版支持简报与阶段总结的普通材料候选稿，篇幅按订单设置，上限3000字符（标题＋正文）；无附件/表格/正式红头。max_revisions记录修改范围，尚未实现账户级扣次或自动收费；超范围须人工重新约定。

## 2. 数据准备
`order.json`按outcome-order schema填写；实际用户同意后才将scope_confirmed写true。

`context.json`把来源、事实、口径、偏好和待核项分开。来源必须是本地授权目录sources/下的UTF-8 .txt或.md，记录原字节SHA256。事实的start/end以Unicode字符计数，左闭右开，与quote逐字一致。PDF/Word原件需先取得经核对的文本提取，本脚本不自动解析、验证原件。没有来源的关键结论不补写。

已确认本期事实才可用；引用的事实期间必须落在订单期间内。规则按订单period_end判断是否有效，适用材料类型必须匹配；若客户要求按实际发稿日判口径，应先更新订单与规则，不能偷偷改日期。

`document.json`继续使用底层2.0契约。brief/period_summary不是法定文种枚举，普通材料可用doc_type=报告作为渲染标签；不据此声称完成法定公文流程。例子使用已有中文字体名称Noto Sans CJK SC仅作非正式预览，不附字体，不认定适合所有用户。所有字体必须在本机检测可用，缺失会阻断新产品路径。可用不等于显示必然完整，仍需目标软件逐页检查。

`draft-map.json`固定order/context/document字节哈希，映射所有正文块和章节。章节标题按订单精确匹配，每个实质段落必须引用本期已确认事实。模型须核对引用是否真正支持表达，不能只凑ID。

## 3. 运行合成示例
在包根目录执行，依赖须由操作者明确安装；不会安装字体或联网获取上游：

```bash
python -m pip install -r requirements.txt
python scripts/cluster.py doctor
python scripts/cluster.py self-check
python scripts/outcome.py plan --case-root examples/outcome-demo --order examples/outcome-demo/order.json --context examples/outcome-demo/context.json
python scripts/outcome.py check --case-root examples/outcome-demo --order examples/outcome-demo/order.json --context examples/outcome-demo/context.json --document examples/outcome-demo/document.json --map examples/outcome-demo/draft-map.json
python scripts/outcome.py deliver --case-root examples/outcome-demo --order examples/outcome-demo/order.json --context examples/outcome-demo/context.json --document examples/outcome-demo/document.json --map examples/outcome-demo/draft-map.json --workspace outcome-demo-run
python scripts/outcome.py verify outcome-demo-run
```

工作区必须不存在。示例使用自编虚构材料、预写候选稿，**不是模型自动起草演示，更不是省时客户案例**。若缺预览字体，先显式配置本机已有且获准使用的字体，然后由宿主重新计算映射的文稿哈希。不能只为过关而放宽字体检查。

## 4. 四件交付物与证据
- `document.docx`：可编辑候选稿；另有`candidate.md`便于文本审阅。
- `facts.md`：事实、原文、来源位置、对应段落。含正文资料，不视为可公开日志。
- `pending.md`：语义支持、目标Word/WPS逐页检查及其他待核项。
- `changes.md`：候选修改说明，系统未自动改写。

另存订单、上下文、映射、来源快照、生成报告、独立审计、阶段回执与outcome-manifest.json。候选包经过所有本地检查仍保持candidate_pending_customer_acceptance。

## 5. 客户验收
从schema填写独立human-review.json，manifest_sha256用当前outcome-manifest.json的字节哈希。客户实际在约定编辑器检查后，填写实际时间、审阅人声明、全部准则以及accept/request_changes。不能将技术通过自动转成所有true。

```bash
python scripts/outcome.py accept outcome-demo-run --review human-review.json --acknowledge -o customer-acceptance.json
```

任一必需准则未满足或关键问题未解决时，accept被拒绝；可以记录request_changes。customer_accepted_declared只是当事人的交付验收声明，不认证身份、不授予签发权。记录不应由模型未经真实同意自行创建。新版文件不能复用旧验收。

## 6. 修改与规则复用
客户意见先归类，事实修改回资料环节；口径变化重新确认；表达意见可以形成outcome-feedback提案；新增范围重新约定。原生Word修订功能仍未接入。

新增规则的status必须为proposed，包含有效期、适用类型、理由；proposal绑定当前context及交付manifest。真实用户同意后：

```bash
python scripts/outcome.py feedback --context context.json --proposal feedback-proposal.json --workspace outcome-demo-run --actor "实际确认人声明" --acknowledge -o context-v2.json
```

旧context不覆盖，另存context-v2及feedback-receipt；只修改rules，sources/facts保留。撤销使用operation=revoke，rule必须与当前已确认规则完全一致，再确认生成新版本。当前规则回执是本地证据，不是防管理员篡改的审计服务。

## 7. 结果测量：必须有B对照
A＝原流程；B＝同一个模型、同一批材料、不用集群；C＝本产品。记录准备、起草、核对、修改、排版、返工的人工作业时间。初始化按真实重复任务分摊；供应方人工单列，不拿人工代写补贴冒充自动化。

```bash
python scripts/outcome.py measure examples/outcome-demo/synthetic-metrics.json
```

净节省＝A人工总时间－C人工总时间（含各自初始化摊销）；产品增量＝B－C。贡献＝收入－变动费用－供应方时间×时薪；未扣固定成本、获客与退款。对照模型/资料不一致、重复组、负数或零基线被拒绝；不完整A/B/C组不生成对比。质量低于A/B或关键错误>0时不报value_signal=true。

每组数据是申报，不自动读取计时器，不认证真实客户、随机化或统计显著。必须在实验记录中安排任务顺序与难度匹配，避免同一稿第二次写更快的学习效应。示例数字是计算夹具，不能对外宣传省时比例。

## 8. 上架与商业边界
未公开发布、未连接收款、未实现订阅、未实测DSH/Word/WPS。客户验收并不替代目标环境权限控制。插件只作分发入口；先完成获准真实任务验收与复购验证。

九个候选上游仍为参考登记，没有新增商业授权。未把受限许可代码或字体混入发行包。出售结果不自动解除第三方许可限制。
