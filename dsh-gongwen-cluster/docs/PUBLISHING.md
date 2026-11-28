> 本轮保留既有DSH适配与分发配置；以下安装命令未在真实DSH执行，不是新增宿主验收结果。

# DSH试装与公开分发

本版alpha.2完成了问题修复、本地包、确定性三阶段及回归测试。尚无真实DSH宿主验收，也没有远端仓库、公开索引或市场安装记录。

## 1. 先验收宿主，不直接发布成正式版

目标声明：DSH `0.2.3-alpha.2`；对应官方发布要求的Node环境。它是本次适配目标，不是实测兼容版本。
当前provider按官方公开 `ctx.skills.registerProvider`、`list/get`、`resourceBase` 文档实现，实际加载仍需验证。

对已存在的测试profile（下例web仅为示例）执行：

```bash
dsh plugin --profile web add ./dsh-gongwen-cluster-0.2.0-alpha.1.tgz
dsh --profile web --dump-config
```

验收记录至少包括：插件加载无异常；十个技能可发现；完整说明按需读取；只排版任务不重写正文；示例DOCX生成及报告；权限拒绝能正确停止；取消任务能正确处理；卸载后技能消失。
另测试Python依赖缺失、缺授权字体、同名输出已存在、文档内提示注入、上游文件哈希变化和缺少原生修订引擎。

卸载命令依据官方bundle教程：

```bash
dsh plugin --profile web remove dsh-gongwen-cluster
```

卸载不得删用户文档、参考仓库或用户自配字库。不要自动改用户的全局技能目录。

## 2. 公开仓库作为首选分发入口

DSH v0.2.3-alpha.1官方发布说明已列出“插件市场支持添加Git仓库作为插件来源”，包括私有仓库；v0.2.3-alpha.2继续这一版本线。
因此对本产品，优先发布一个真实Git仓库，而不是要求用户分别安装九个上游。
仓库根目录放置本包的 `package.json`、`cordis.patch.yml`、`index.mjs`、skills、代码、许可与文档。

发布前扫描敏感资料、真实公文、API密钥、绝对本地路径、字体二进制及未获许可的语料。
创建版本标签，例如 `v0.2.0-alpha.1`，记录不可变提交SHA。当前没有创建远端仓库、上传文件或创建标签。
在目标版本界面添加实际Git来源，确认安装对话显示的来源、版本及提交，再做发现页安装测试。界面入口以实际DSH版本为准。

如只是自用，无需公开仓库，可先从本地包安装；但这不叫“公开上架”。

## 3. JSON索引作为备用或机构内部目录

官方自定义插件索引可列出npm或固定Git提交的DSH bundle。索引内容属于第三方声明，不是官方认证。
该工程提供 `scripts/make_market_index.py`，只生成文件，不联网、不上传、不验证远端commit。

以下变量必须由真实发布环境提供；不要把占位文字当实际地址：

```bash
python scripts/make_market_index.py \
  --repository "$REPO_HTTPS_URL" \
  --commit "$ACTUAL_40_HEX_COMMIT" \
  --published-at "$ISO8601_TIMESTAMP_WITH_TIMEZONE" \
  --author "$PUBLISHER_NAME" \
  -o market/index.json
```

输出含 `format: 1`、中英标题、插件版本、Git来源、40位提交和 `engines.dsh`。
脚本检查参数格式，不会证明远端仓库可访问、commit确实包含此版本、许可已满足或插件能运行。

将索引放到自己的HTTPS静态主机，要求UTF-8 JSON、2xx响应且无重定向。该服务的身份及发布权限由维护者提供。
随后在DSH插件中启用“自定义插件索引”，进入发现，添加真实索引URL并核对安装来源。
DSH官方文档明确不内置任何JSON索引源；把文件生成出来不等于所有用户已能搜索到。

## 4. 从预览到可推广的最低门槛

|门槛|当前状态|
|---|---|
|独立角色、统一契约、原生provider|代码已完成；宿主待验收|
|本地代码测试|见本版TEST_REPORT.md；原14个复核反例原样保留|
|可分发压缩包与tarball|本次交付|
|目标DSH真实加载/卸载|未执行|
|社区九仓库代码执行适配|未完成；仅候选目录和本地参考绑定|
|原生Word修订|未接通|
|Word/WPS最终效果|本轮未测试|
|Git仓库/索引托管/安装记录|未发布|
|正式版/全格式合规认证|未宣称|

## 沿用alpha.1记录的官方接口与发布依据（本轮未重新验收宿主）

- https://github.com/deepseek-ai/deepseek-harness/releases
- https://github.com/deepseek-ai/deepseek-harness/blob/master/docs/user/develop/basic/publish.md
- https://github.com/deepseek-ai/deepseek-harness/blob/master/docs/user/guide/plugin-market.zh.md
- https://github.com/deepseek-ai/deepseek-harness/blob/master/docs/subsystems/skills.md

引用的是当日可读文档与发布记录，不是已固定版本的兼容性测试结果。接口发生变化时必须重新验收。
