# v0.2.3 回归入口

```bash
python project.py check
python project.py verify-release
python project.py test
python project.py test-ui
```

程序回归运行在按固定清单构建的合成副本中；旧业务库不被复制或扫描。旧928项程序测试全部保留，本轮新增56项，目标合计984项。界面保留原26项，新增12项，目标合计38项；使用真实Chromium和明确模拟的fetch，不是浏览器到API端到端。数量以实际summary/JUnit为准，不以本文预设判定成功。任何失败、错误、跳过或未完成都不能标为全通过。

可用`python project.py test-ui --live`另行尝试真实浏览器访问本机；被管理策略阻断时不得改策略或冒充通过。目标软件、Codex登录与模型内容质量、新手用户体验另行验收。

旧测试文件保持字节不变。新增边界测试在`tests/test_stability_repairs.py`，界面在`tests/browser_stability_acceptance.py`。发布件重新解压运行同样命令，证据另行保存，重复运行不增加独立用例数量。
