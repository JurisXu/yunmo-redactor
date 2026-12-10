# 贡献指南

感谢关注云墨脱敏。问题反馈、功能建议和代码改进都欢迎。

## 反馈问题

请使用 [Issue 模板](https://github.com/JurisXu/yunmo-redactor/issues/new/choose)，写明版本、Windows 版本、操作步骤和现象。

**请勿上传真实文书、实体映射、截图或含个人路径的日志。** 需要样本时，请自行制作虚构内容。

## 提交代码

1. Fork 仓库，从 `main` 新建分支，例如 `fix/docx-footnote`、`feat/entity-merge`。
2. 按 [开发文档](docs/development.md) 准备环境，修改时附上可复现的合成测试。
3. 本地通过测试：`python -B -m unittest discover -s tests -p "test_*.py"`。
4. 面向用户的变更写入 [CHANGELOG.md](CHANGELOG.md) 的“未发布”部分。
5. 提交信息使用 [Conventional Commits](https://www.conventionalcommits.org/zh-hans/v1.0.0/) 格式，例如 `fix(docx): 保留脚注中未匹配文字的格式`。
6. 发起 Pull Request，按模板说明验证范围。改动 DOCX 回写时，请说明在 Word / WPS 中核对版式的结果。

## 设计原则

- 脱敏全部在本机完成，不增加任何上传路径。
- 实体必须人工确认，任何入口都不得自动确认。
- 原件只读，结果另存；界面和文档不夸大识别效果，“检查通过”不等于完全去身份。
