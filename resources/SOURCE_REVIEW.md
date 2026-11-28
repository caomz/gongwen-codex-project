# 从 official-doc-writer 附件吸收什么

## 来源
以本轮上传的`official-doc-writer.zip`实际字节为依据；不是用历史聊天中的总结替代源文件。
- SKILL.md：字体缺失不得静默替代、先预览再确认、按要素收集的思路。
- scripts/smart_prompts.py：用AST读取10文种的开头、结尾、结构字典，保留原文，作为可选参考；未执行上传脚本。
- scripts/dialog_manager.py：提取共同要素，改为只追问缺失阻断项，保留现有三步页面。
- references/GBT_9704-2012_党政机关公文格式.md：抽取一般格式条款和边界，未将转写全文宣称为权威原件。
- fonts/：读取内部family和文件指纹，不分发字体。

## 不移植
不运行旧install_fonts.py，不自动安装或修改系统注册表；不移植旧两套生成器；不恢复默认今天、自动补结尾、混用签发人与机关署名等行为；不把十文种参考变成十文种已验收能力。

## 修正与独立实现
原文种字符串和模板保持原源语义；单独新增guard字段约束使用。一般每面22行/28字仍保留“一般/可调整”；底边35mm为A4高297减顶边37减版心225的推算，不伪称附件脚本原值。
本项目的资源登记、字形检查、离线包封装是独立新增实现，不归因于原附件。

## 外部核对（2026-11-26）
- Microsoft Typography Font redistribution FAQ：区分使用、文档嵌入与再分发。https://learn.microsoft.com/en-us/typography/fonts/font-faq
- fontTools官方ttLib/name文档：读取内部family与字符映射。https://fonttools.readthedocs.io/en/stable/ttLib/ttFont.html
- pip Secure installs：hash-checking、binary-only和全依赖锁定。https://pip.pypa.io/en/stable/topics/secure-installs/
这些网页用于资源机制核对，不等于为附件中的每个字体做过法律授权审查。
