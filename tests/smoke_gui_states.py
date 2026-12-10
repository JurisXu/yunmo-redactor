# 全部名称、项目、联系方式和编号均为程序构造的虚构测试数据，不对应真实案件或个人。
"""Real Tk concurrency guard and completion dispatch smoke test."""
import sys
import threading
import time
import tkinter as tk
import tempfile
from unittest.mock import patch
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'app'))
from project_gui import ProjectEditionGUI

app = ProjectEditionGUI(); app.open_batch_contracts(); window = app._batch_window
gate = threading.Event(); completed = []
window._run_background('测试后台任务', lambda: gate.wait(2), lambda result: completed.append(result))
assert window.busy
assert all(str(b.cget('state')) == 'disabled' for b in window.footer_buttons)
window.new_project(); window.open_project(); assert window.ws is None
gate.set(); deadline = time.monotonic() + 3
while not completed and time.monotonic() < deadline:
    app.root.update(); time.sleep(.02)
assert completed and not window.busy
assert all(str(b.cget('state')) == 'normal' for b in window.footer_buttons)

# Exercise the added manual correction controls in a real Tk window with
# synthetic input and deterministic dialog answers.
from project_redaction import ProjectWorkspace
with tempfile.TemporaryDirectory() as temporary:
    root = Path(temporary)
    source = root / 'synthetic.txt'
    source.write_text('合成主体签署，简称合成别名。', encoding='utf-8')
    window.ws = ProjectWorkspace.create(root / 'project', '合成界面测试')
    window.ws.import_files([source]); window.ws.recognize(); window.refresh()
    with patch('batch_contract_window.simpledialog.askstring', side_effect=['合成主体', '姓名']):
        window.add_entity()
    entity = window.ws._find_entity('合成主体')
    assert entity is not None and entity.status == 'pending'
    row = next(row for row, eid in window.entity_rows.items() if eid == entity.id)
    window.entity_tree.selection_set(row)
    with patch('batch_contract_window.simpledialog.askstring', return_value='合成别名'):
        window.add_alias()
    assert entity.aliases == ['合成别名'] and entity.status == 'pending'
    other = ProjectWorkspace.open(window.ws.root); other.confirm_all()
    with patch('batch_contract_window.messagebox.showerror') as error:
        window.confirm_all()
        assert error.call_count == 1
    assert ProjectWorkspace.open(window.ws.root)._find_entity('合成主体').status == 'confirmed'
app.root.destroy()
print('REDACTION_GUI_STATES_OK')
