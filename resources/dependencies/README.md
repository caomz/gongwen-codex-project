# 软件依赖资源

本目录内置固定版本和离线校验/安装工具，不附带下载未成功的wheel，不复制当前site-packages伪装成跨平台安装包。
`requirements-tested.txt`记录当前验收环境的传递依赖版本；根目录requirements保持原接口。

维护人员在获准联网、操作系统/CPU/Python与部署机匹配的机器上，用 `python project.py resources deps-plan --wheelhouse <新目录>` 查看下载命令。命令仅打印，不联网。
准备好完整wheel目录后，用 `deps-seal --wheelhouse <目录> --ack-reviewed` 建立只包含已检查wheel的离线清单。原始目录不改写；新建资源清单目录，不覆盖。使用 `deps-verify` 检查哈希、平台、依赖闭包和版本，再 `deps-install --ack-install` 明确安装到项目新的`.venv`。
依赖需按来源和许可证审阅。哈希证明与清单一致，不证明发布者可信或代码安全。没有完整兼容包就停止，不回退联网、不源码编译、不执行未知安装脚本。Python、Node、Git、Codex、浏览器、Word/WPS和字体不属于Python wheel包。


v0.4.1新增：检查wheel主版本、所有压缩成员CRC、RECORD完整清单/唯一性/长度/强哈希。支持主版本1；较新次版本明确记录警告。旧式RECORD.jws/RECORD.p7s按规范作为遗留例外读取，但不认证签名。检查失败先于环境创建。暂存内容逐文件绑定首次核验版本，防止中途换成另一套自洽包。安装回执保存在`.local-resources/last-deps-install.json`。旧封装需重新审阅封装，禁止直接篡改锁文件迁移。

技术依据（核对2026-11-26）：PyPA Wheel distribution format；pip Secure installs。技术检查不能替代来源和许可证审阅。本版仍不附带真实业务wheel，合成小包的离线安装测试不代表跨平台业务依赖验收。
