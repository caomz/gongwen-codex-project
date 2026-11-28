# F01–F09修复与验证记录

对象：用户交付的dsh-gongwen-cluster 0.1.0-alpha.1及二次复核报告。输出：0.1.0-alpha.2。日期：2026-11-25。

本轮重新打开原源码、TGZ、复核报告和原测试，先复跑基线，再改代码；没有以先前对话摘要代替源码。alpha.1原有172项测试通过，原14条新增验收断言全部失败，均得到复现。

## 按问题对应实现

|编号|本版实际修改|验证范围与边界|
|---|---|---|
|F01|mode和user_confirmed移出版式豁免；增加独立confirm记录，绑定task_id、任务及原稿字节哈希；正式集群生成必须提供approval|格式/润色改确认状态均拒绝；旧记录不能用于修改后的文件。记录不是身份认证、数字签名或最终审批|
|F02|生成前比较规范路径与samefile；覆盖采用临时完整文件＋替换目录项，不用O_TRUNC；只返回一次最终JSON|输入/输出、输入/报告、输出/报告硬链接别名均拒绝；符号链接拒绝；替换失败不损坏旧目标。多文件报告/DOCX不是整体事务|
|F03|移除git status；受控环境下用rev-parse、ls-tree和cat-file读取固定提交原始blob；禁fsmonitor、交互、延迟获取和协议，不启用filters/textconv|原fsmonitor标记反例及新增filter/GIT环境注入测试均未触发辅助脚本。可信Git/本地环境仍是前提；只锁定选定文件|
|F04|检查节→footerReference→关系→实际页脚；识别完整PAGE域、奇偶设置、首页页脚和对齐；解析run直接格式与字符/段落样式继承|断开引用、错误关系、孤立指令、40pt覆盖、字符样式覆盖、未知样式均不能被当作通过。字体名不证明实际命中字库；特殊角色和视觉事项仍not_checked|
|F05|由全局数字计数改为按字段位置、顺序及数量上下文保守比较；含数量文字变化转人工核对|符号、单位、主体位置、顺序、表格/附件及中文数量反例被拦；可能保守误报，不能证明全部语义不变。任何polish结果均不自动审批|
|F06|明确input_file_sha256、normalized_document_sha256、normalization_version、output_sha256|原文件空白改变只改变原文件哈希，规范化哈希不变；输出哈希与实际DOCX一致。旧input_sha256作为原文件哈希的废弃别名保留|
|F07|doctor给出整体ok和依赖状态，任一必要依赖缺失即失败；字体按strict策略阻断；集群另检查运行时jsonschema|模拟缺少各核心依赖、仅缺字体、缺jsonschema均有测试；没有卸载真实环境依赖|
|F08|阶段契约1.1＋accept-stage；校验真实角色、任务、步号、输入/产物/前序回执哈希，递归验证已接收链；拒绝阻断状态；新增format三阶段pipeline|测试跳步、串任务、篡改输入/产物/阶段/回执、伪造报告、越界和符号链接。接收是文件关联核验，不证明模型事实审核或人工签发|
|F09|运行校验与JSON Schema使用相同任务交付矩阵；review/diagnose不接受docx，deliver只接受report|7类任务×5种交付输入（含省略/非法）共35种组合比对；不能实现的组合在规划前拒绝|

## 代码位置

核心修复：scripts/cluster.py、scripts/workflow.py、schemas/task.schema.json、schemas/stage-result.schema.json、vendor/official-doc-writer/official_doc_writer/{files,cli,generator,checks}.py。

契约和十个Skill入口同步更新，不依赖用户只复制一份SKILL.md。原稿文档Schema保持2.0。阶段结果升级1.1，不直接接受旧结果。

## 测试纪律

原test_release_gates.py以字节一致方式纳入tests，14条反例没有删除或弱化。为了避免“仅因升级Schema而使旧反例失败”的假修复，新测试还对有效1.1对象验证未知角色、error+passed、错误状态及真实接收路径。

原引擎104条测试未改。原集群48条保留数量，只调整与收紧行为冲突的正向预期：任务按合法交付矩阵选值；含数量文字改写不再自动通过。相应拒绝路径增加测试。新增127条硬化测试，加Node20，共313项。

## 工程边界

只读Git对象核验不是对Git解析器漏洞的沙箱；安全文件替换不抵御有目录写权限的恶意管理员；回执不防止控制全部证据的人重写整条链。确认声明和阶段接收也不自动取得发文权限。上述限制不通过“换名”掩盖，已写入README、SECURITY和Skills共同契约。

未在本轮接通九个社区工具执行适配器、原生Word修订、末页版记自动贴底或特定公文版式。没有DSH实机、Word/WPS最终验收或公开上架。

## 官方技术说明（辅助核对，不代替本地证据）

Git cat-file的原始对象读取与可选filters/textconv语义： https://git-scm.com/docs/git-cat-file
Git配置与fsmonitor说明： https://git-scm.com/docs/git-config
Open XML FooterReference关系说明： https://learn.microsoft.com/en-us/dotnet/api/documentformat.openxml.wordprocessing.footerreference?view=openxml-3.0.1

修复是否有效依据附带测试和真实文件检查，以上资料只用于说明接口行为，不是第三方认证。
