# 更新日志

本项目所有面向用户的变更记录在此。格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，版本号遵循 [语义化版本](https://semver.org/lang/zh-CN/)。

## [2.2.1] - 2026-12-10

### 变更

- 以 PolyForm Noncommercial License 1.0.0 许可发布源码（源码可见、禁止商用）。
- 仓库结构整理：入口改为 `yunmo_redactor.pyw` / `yunmo_redactor_classic.pyw`；脱敏引擎与经典版界面移至 `app/classic/`；Windows 脚本移入 `scripts/windows/`；文档统一放在 `docs/`。
- Mac 试用包改由 GitHub Releases 提供，不再存放在源码仓库中。
- 新增 GitHub Actions 持续集成（Linux / Windows）、Issue 与 PR 模板、贡献指南和安全说明。

### 修复

- 经典版安装可选 NER 组件出错时，错误提示本身会再次报错（`NameError`），现在能正确显示原因。

## [2.2.0] - 2026-11-04

- 单文件 DOCX 脱敏、检查和还原统一覆盖包内 Word 文字，修复页眉等位置遗漏；保留未匹配文字的样式。
- 伪名超出原有姓名／公司池后使用递增编号，继续复用已有映射；还原采用单次替换，避免恢复后的姓名再次被替换。
- 增加自然人甲方、乙方等角色识别候选，以及人工新增实体、补充别名入口；不自动确认。
- 零实体文件与未自动清理的文档载体需在导出前人工确认，后台入口默认不能跳过。
- 项目操作增加跨进程锁与过期状态检查，避免旧窗口覆盖其他窗口的新记录。
- 增加以上场景的合成回归和 GUI 状态检查。未完成独立 EXE、清洁机器与 Word/WPS 全版式验收。

### 补充 · 2026-11-22

- 提供 macOS 试用包（需 Python 3.12，未签名、未公证），保留单文件脱敏、项目批量复核、检查及导出。

[2.2.1]: https://github.com/JurisXu/yunmo-redactor/releases/tag/v2.2.1
