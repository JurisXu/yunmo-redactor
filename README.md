<div align="center">

<img src="docs/images/app-icon.png" width="96" alt="云墨脱敏图标">

# 云墨脱敏 · Yunmo Redactor

**给律师用的本机文书脱敏助手：姓名、公司、联系方式替换为代称，多份合同共用同一套编号。**

[![最新版本](https://img.shields.io/github/v/release/JurisXu/yunmo-redactor?label=%E6%9C%80%E6%96%B0%E7%89%88%E6%9C%AC)](https://github.com/JurisXu/yunmo-redactor/releases/latest)
[![CI](https://github.com/JurisXu/yunmo-redactor/actions/workflows/ci.yml/badge.svg)](https://github.com/JurisXu/yunmo-redactor/actions/workflows/ci.yml)
![平台](https://img.shields.io/badge/Windows%20%7C%20macOS-Python%203.12-0078D6)
[![许可](https://img.shields.io/badge/license-AGPL--3.0-blue)](LICENSE)

### [⬇ 下载最新版本（v2.2.1）](https://github.com/JurisXu/yunmo-redactor/releases/latest)

[使用指南](docs/user-guide.md) · [Mac 版说明](docs/macos.md) · [更新日志](CHANGELOG.md) · [问题反馈](https://github.com/JurisXu/yunmo-redactor/issues) · [English](README.en.md)

</div>

![操作流程](docs/images/workflow.svg)

## 功能

- **批量合同脱敏**：同一项目内的合同、补充协议共用一套实体映射，同一主体在所有文件里代称一致。
- **先确认、后替换**：自动识别姓名、公司、手机号、身份证号、银行账号、统一社会信用代码、地址等候选实体，逐项人工确认；支持新增、补充别名、合并、忽略。
- **保留关键交易事实**：金额、比例、日期、利率默认不替换。
- **Word 版式保留**：DOCX 正文、表格、页眉页脚、文本框、脚注尾注、批注中的文字都会处理，未匹配内容的格式不变。
- **导出前检查**：核对残留敏感词、源文件变化和映射一致性；对外批次单独导出，不带真实文件名和路径。
- **本机处理**：项目批量流程不联网、不上传文件；原件只读，结果另存。

支持 **DOCX、TXT**；单文件模式可读取有文字层的 PDF。扫描件请先 OCR，可配合 [云墨文书识别](https://github.com/JurisXu/yunmo-ocr) 使用。

## 安装

> 目前需要 Python 3.12 运行环境，还没有免安装的 EXE。

**Windows**

1. 安装 [Python 3.12（64 位）](https://www.python.org/downloads/windows/)，安装时勾选 **Add python.exe to PATH**。
2. 打开 [最新版本](https://github.com/JurisXu/yunmo-redactor/releases/latest)，下载 **Source code (zip)**，右键“全部解压”。
3. 双击 `scripts\windows\install-dependencies.bat`（首次需联网，约 1 分钟）。
4. 双击 `scripts\windows\run.bat` 启动，在主窗口下方点 **批量合同脱敏**。

**macOS**：在 [最新版本](https://github.com/JurisXu/yunmo-redactor/releases/latest) 下载 `YunmoRedactor-2.2.0-macOS.zip`，按 [Mac 版说明](docs/macos.md) 操作。

## 使用流程

**导入 → 识别 → 确认 → 脱敏 → 检查 → 导出**。每一步点哪里、漏识别怎么补，见 [使用指南](docs/user-guide.md)。第一次请用虚构材料试用。

## 使用须知

- 自动识别可能遗漏。“检查通过”不等于已完全去身份，对外发送前必须人工复核。
- 程序不处理图片、印章、嵌入附件、文档属性、外链地址等非文字信息，需另行检查。
- 对外只发送 `exports` 中本次导出的批次，不要发送整个项目文件夹；`.redaction-project` 内含真实名称和映射，必须留在本机。

详见 [隐私与处理范围](docs/privacy.md)。

## 开发者

源码结构、测试和后台命令见 [开发文档](docs/development.md)；参与贡献请先读 [贡献指南](CONTRIBUTING.md)。

```text
app/                  项目版：批量窗口、项目工作区、DOCX 文字处理
app/classic/          经典版：脱敏引擎（redact.py）与单文件界面，项目版复用其引擎
tests/                单元与回归测试（仅使用虚构数据）
tools/local_runner.py 后台命令入口（只返回状态与数量）
scripts/windows/      源码运行与依赖安装脚本
docs/                 使用、隐私、Mac、开发文档
```

## 许可

本项目以 [GNU AGPL-3.0](LICENSE) 许可发布。你可以自由使用、修改和分发；分发修改版本（包括通过网络向他人提供服务）时，须以同一许可公开相应源码。第三方组件见 [第三方声明](THIRD_PARTY_NOTICES.md)。
