# 开发文档

本文面向从源码运行、修改和测试的开发者。普通用户请看 [使用指南](user-guide.md)。

## 环境

Windows x64 或 macOS，Python 3.12（最低 3.11）。界面使用 Python 自带的 Tkinter。

```powershell
git clone https://github.com/JurisXu/yunmo-redactor.git
cd yunmo-redactor
python -m pip install -r requirements-lock.txt
python yunmo_redactor.pyw            # 项目版（默认）
python yunmo_redactor_classic.pyw    # 经典版：单文件脱敏与映射还原
```

Windows 下也可以双击 `scripts/windows/` 中的 `install-dependencies.bat`、`run.bat`、`run-classic.bat`。

## 项目结构

```text
yunmo_redactor.pyw          项目版入口
yunmo_redactor_classic.pyw  经典版入口
app/
  project_gui.py            项目版主窗口（继承经典版界面，增加批量入口）
  batch_contract_window.py  批量合同窗口：导入 → 识别 → 确认 → 脱敏 → 检查 → 导出
  project_redaction.py      项目工作区：实体映射、状态、锁、导出批次
  docx_text.py              DOCX 包级文字读取与替换（保留未匹配格式）
  classic/
    redact.py               脱敏引擎：规则识别、伪名映射、残留检查、还原
    classic_gui.py          经典版单文件界面
    make_dict.py            词典生成工具
    config.yaml             公开默认配置
tools/local_runner.py       后台命令入口
tests/                      单元、回归与界面冒烟测试（仅虚构数据）
```

## 测试

```powershell
python -B -m unittest discover -s tests -p "test_*.py" -v   # CI 在 Linux 与 Windows 上运行
python -B tests/smoke_gui_states.py                         # 需要桌面环境
python -B tests/smoke_project_edition.py                    # 需要桌面环境
```

## 约定

- **不提交真实资料。** 测试只用程序构造的虚构数据；`.gitignore` 已排除文档、映射、项目目录等数据，不要用 `git add -f` 绕过。
- **不自动确认实体。** 任何入口（含后台命令）都不得绕过人工确认。
- **DOCX 回写须核验版式。** 修改 `docx_text.py` 或引擎替换逻辑时，检查文字覆盖与未匹配 run 的格式，不以“能提取文字”代替版式核验。
- **最小必要修改。** 不增加无必要依赖，不更换 UI 框架；修复先复现，再跑针对性测试与受影响回归。
- 面向用户的变更记入 [CHANGELOG.md](../CHANGELOG.md)，提交规范见 [CONTRIBUTING.md](../CONTRIBUTING.md)。

## 本地后台调用

以下是命令结构；路径均为占位示例，需替换为实际本机路径。

```powershell
python -B tools/local_runner.py create --project "D:\LocalRedaction\demo"
python -B tools/local_runner.py import --project "D:\LocalRedaction\demo" --input "D:\LocalInput\synthetic.txt"
python -B tools/local_runner.py recognize --project "D:\LocalRedaction\demo"
```

随后在本地界面核对并确认实体，再运行 `redact`、`check`、`export`。后台只返回状态和数量，不返回正文、名称、映射或详细错误。不提供自动确认实体的命令；导出涉及未覆盖内容或零实体文件时，需返回本地界面人工处理。

后台入口的进程内网络阻断不等于系统级隔离。不要把原文、映射或详细错误作为公开 Issue 附件；仅使用合成材料复现。
