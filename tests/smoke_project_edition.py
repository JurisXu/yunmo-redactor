# -*- coding: utf-8 -*-
# 全部名称、项目、联系方式和编号均为程序构造的虚构测试数据，不对应真实案件或个人。
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
sys.path.insert(1, str(ROOT))

from project_gui import ProjectEditionGUI

app = ProjectEditionGUI()
app.open_batch_contracts()
app.root.update_idletasks()
assert app._batch_window is not None
assert len(app._batch_window.stage_labels) == 6
assert len(app._batch_window.entity_tree["columns"]) == 6
assert len(app._batch_window.footer_buttons) == 4
app.root.after(250, app.root.destroy)
app.run()
print("PROJECT_EDITION_GUI_OK")
