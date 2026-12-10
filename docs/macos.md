# 云墨脱敏 Mac 试用版

1. 在 Mac 上从 [最新版本](https://github.com/JurisXu/yunmo-redactor/releases/latest) 下载 **YunmoRedactor-2.2.0-macOS.zip**，用 Finder 双击解压。将 **云墨脱敏.app** 拖到「应用程序」。同包的 **使用说明.html** 可双击离线查看。
2. 双击应用，选择 **准备环境**。如果提示缺少 Python，请按提示安装带 Tk 的 Python 3.12，再打开应用。首次安装组件时保持联网。
3. 先用虚构的 DOCX 或 TXT 试用。在主窗口点击 **批量合同脱敏**，新建项目，依次导入文件、识别实体、核对并确认、执行脱敏、检查和导出。项目选在非云同步的本机目录。

![批量工作窗口示意](images/workspace.svg)

主窗口单文件模式也可读取有文字层的 PDF。扫描件请先做 OCR。对外发送前，请人工检查文件名、图片、印章、附件和文档属性，只发送本批次复核后的成果。详细范围见[隐私说明](privacy.md)。

此版未经 Apple 签名或公证，macOS 可能阻止打开。Windows 开发机上已从交付包运行 32 项合成回归及 Tk 界面测试，并验证 TXT 到 DOCX 的脱敏流程。Apple 芯片与 Intel Mac 上的安装、首次启动和 Finder 操作仍待实机验收。

下载包 SHA-256（与 Release 页 `SHA256.txt` 一致）：`94df1be22125c7e4735ff498e17c43e08e9b2144a1f2d0269ae5c015b51ea3ef`。
