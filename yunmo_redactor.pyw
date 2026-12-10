"""云墨脱敏（项目版）的无控制台入口：双击或 pythonw 运行。"""
import importlib
import os
import sys
import tempfile
import traceback
from pathlib import Path

sys.dont_write_bytecode = True

if sys.stdout is None:
    sys.stdout = open(os.devnull, "w")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w")

ROOT_DIR = Path(__file__).resolve().parent
APP_DIR = ROOT_DIR / "app"
CLASSIC_DIR = APP_DIR / "classic"
ICON = APP_DIR / "assets" / "yunmo-redactor.ico"
sys.path.insert(0, str(APP_DIR))
sys.path.insert(1, str(CLASSIC_DIR))
try:
    app = importlib.import_module("project_gui")
    window = app.ProjectEditionGUI()
    if ICON.exists():
        try:
            window.root.iconbitmap(default=str(ICON))
        except Exception:
            pass
    window.run()
except Exception as exc:
    log_path = Path(tempfile.gettempdir()) / "yunmo-redaction-startup.log"
    log_path.write_text(traceback.format_exc(), encoding="utf-8")
    from tkinter import messagebox
    messagebox.showerror("云墨脱敏启动失败", f"{exc}\n\n诊断日志：{log_path}")
