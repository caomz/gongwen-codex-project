# 字体：本包不含字体文件

原附件的5个字体文件没有放入本发布包，也没有嵌入样例DOCX。字体需要由用户通过自己的适用授权取得并安装。代码MIT声明不用于推断第三方字体的权利范围。

需求角色：标题/机关标志为小标宋；正文为仿宋；一级标题为黑体；二级标题/签发人姓名为楷体；页码为宋体。

```bash
python scripts/install_fonts.py --check
python scripts/install_fonts.py --dry-run
python scripts/doctor.py --strict
```

这些命令不安装、不下载、不复制或导出字体。`--install`明确返回错误并要求使用操作系统管理功能。

检测读取fontconfig已列出的family或字体文件内部family名，不把文件名当字体名，不调用会自动返回替代字体的fc-match作“已安装”证明。本版识别常见的仿宋/FangSong、仿宋_GB2312等名称，完整白名单见 `official_doc_writer/fonts.py`。

草稿模式缺失字体会发出 `FONT_MISSING`，仍在DOCX中写目标family，由阅读软件决定显示；这不是无提示替换。正式待验收模式缺失字体或使用未识别的自定义字体会阻断。自定义Noto等字体仅可用作明确标注的草稿预览，不能当作公文字体等价物。

`doctor --config your.json`可检查JSON中的字体配置。系统字库出现同名字体、未激活字体、缓存或应用差异时，仍需在实际Word/WPS中确认。样例报告的字体检测来自发布测试临时环境，不代表用户本机可用情况。
