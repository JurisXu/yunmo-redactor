"""云墨脱敏经典版（单文件脱敏与映射还原）的无控制台入口。"""
import importlib
import os
import sys
from pathlib import Path

# pythonw 下 stdout/stderr 为 None，重定向以免 print 导致闪退
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w")

ROOT_DIR = Path(__file__).resolve().parent
ICON = ROOT_DIR / "app" / "assets" / "yunmo-redactor.ico"
sys.path.insert(0, str(ROOT_DIR / "app" / "classic"))
module = importlib.import_module("classic_gui")
app = module.RedactGUI()
try:
    if ICON.exists():
        app.root.iconbitmap(default=str(ICON))
except Exception:
    pass
app.run()
