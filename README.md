# 基层材料工作台 v0.4.1 · 资源链路修复版

## Windows 快速开始

准备 Python 3.11 或以上版本。在 GitHub 的 Releases 下载源码 ZIP 并完整解压，或在 PowerShell 运行：

```powershell
git clone https://github.com/caomz/gongwen-codex-project.git
cd gongwen-codex-project
```

第一次打开项目时，在**项目根目录**运行以下命令。安装使用项目自己的 `.venv`，不打包字体或 Python 安装器。

```powershell
py -3 --version
py -3 project.py bootstrap
py -3 project.py check
.\.venv\Scripts\python.exe easy.py serve
```

如果 Windows 找不到 `py`，用已配置到 PATH 的 `python` 执行前三条命令。以后可双击 `启动工作台.bat`，或再次运行最后一条命令。使用自动打开的浏览器标签页并保留启动窗口，会话口令随启动链接生成。

要导出 Word，先用 `.\.venv\Scripts\python.exe easy.py fonts` 查看工作台识别到的本机字体。将项目根目录打开到获准的 Codex 会话，然后从工作台复制任务编号。完整回归的 POSIX 测试可使用 WSL2；Windows 上的实际页面和 Word 排版仍需在目标电脑核对。

修复v0.4.0资源层的五类缺口：资源漏登记、字体绑定回退、实际用字未自动检查、wheel内部校验和安装版本替换。保留10文种参考、要素清单和原工作台。**不分发字体文件，不附带尚未下载的wheel；不是免安装EXE。**

```bash
python project.py resources list
python project.py resources check
python project.py resources font-check --profile preview
```
维护者步骤见[内置资源接入](docs/内置资源接入.md)，来源审阅见[资源来源](resources/SOURCE_REVIEW.md)。原工作台三步操作不变。新增全文字形检查已接入简易生成；技术覆盖不代表目标Word/WPS显示验收。迁移与边界见[本轮修复说明](docs/v0.4.1-资源修复.md)。

---

# v0.3.1：Darwin式 Skills 二次优化版

修复评测输入／盲评材料与冻结原件不一致的问题，补齐真实投影字段、终版对无业务Skill直接比较和单包交接。三份候选进一步明确入口和字段；**默认业务Skills不替换，没有真实模型收益结论。**

普通用户工作台不变。维护者先读[二次优化说明](docs/skill-evolution/README.md)。

```bash
python project.py evolve check
python project.py evolve plan --skill gongwen-draft
```

`plan`给出文件与依赖体积及静态会话任务数，不调用模型、不预测节时或质量。

---

# 基层材料工作台 v0.2.3

面向普通简报和阶段总结的本机试用项目。**首次由维护人员配置，日常用户使用页面；不是免安装EXE。**

先读 [开始使用](开始使用.md)。新任务只有三步：说清任务、选择获准资料并核对、查看候选稿。资料不充分只列提纲，不补造数字。页面本身不调用模型；起草由获准的Codex会话完成。

## 本版重点
保留全部旧工程入口与原稿保护。修复部分数量单位漏检、Word特殊字符静默遗漏、异常JSON与会话错误；`inspect`统一校验实现并重新绑定前版候选。界面以最后一次选择为准，慢响应不再恢复旧任务；可以移除误选资料及其规则，不必清空重来。详见 [修复与迁移](docs/v0.2.3-修复记录.md)。

本次只扩充显式数量词表，不宣称识别所有汉字数字、隐含单位或语义关系；来源是否支持结论仍需逐段核对。

## 打开方式
解压整个项目；Codex打开项目根。Skills在 `.agents/skills/`，不要单独取走。Obsidian可选，打开 `公文结果知识库/` 即可。

```bash
# 仅首次且经明确许可：准备项目Python依赖，不安装字体/Node/Codex
python project.py bootstrap
python project.py doctor
python project.py check
python easy.py serve
```

日常可用 `启动工作台.bat` 或 `启动工作台.command`；脚本尚需在实际Windows/macOS环境验收。只用本地表单需Python3.11+，Word导出需要原工程依赖及获准中文字体。完整回归另外需要Node22+、Git、固定测试依赖、Noto Sans CJK SC及POSIX环境；不自动下载字体。

## 回归与交付检查
```bash
python project.py test
python project.py test-ui
python project.py test-ui --live
python project.py verify-release
```

前一项是程序、真实HTTP与DOCX检查；界面测试使用实际Chromium＋明确模拟接口；`--live`才尝试真实本机页面链路。依赖由维护人员显式准备。受环境策略阻断时必须报告失败，不修改策略。实际结果见 [验证记录](docs/v0.2.3-验证报告.md)。

## 模型和材料边界
从工作台复制任务指令，先 `python easy.py inspect <任务编号>`，只读选中引文和固定公开检查卡。局部改稿用 `python easy.py inspect <任务编号> --version <版本>` 获取经过验证的前版，不直接打开sources、task.json或候选目录。

知识库不自带真实单位政策或领导偏好。10个专业Skills和1个回归Skill保留，日常用户不用记名称或填写JSON。旧 `knowledge/outcome/cluster` 工程入口兼容保留，不将收费、复购或商业订单套到基层入口。

## 不宣称已完成的事
哈希、一致性检查和测试通过不证明事实真实、许可真实、语义正确或审批完成。结果始终是“候选稿待人工检查”，Word/WPS逐页核对、正常审阅签发仍由真实人员完成。实际Codex起草、各平台运行、办公软件和真实基层新手体验须独立验收。

不读扫描件、PDF、Excel、复杂Word；不办理正式红头、联合行文、行政决定，不提供任意Word原生修订。选集接口不是文件系统权限隔离。本项目没有自动上架、联网安装或上传业务资料。

## License

See [MIT License](LICENSE) for the new project wrapper. Preserved components retain their own LICENSE and THIRD_PARTY_NOTICES. No fonts are redistributed.
