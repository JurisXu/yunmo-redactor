# -*- coding: utf-8 -*-
"""云墨卷宗卫士项目版。

完整继承原版 RedactGUI，仅增加“项目批量合同脱敏”入口。
经典版 ``app/classic/classic_gui.py`` 不做修改。
"""
import importlib
import sys
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk

ROOT_DIR = Path(__file__).resolve().parents[1]
LEGACY_DIR = ROOT_DIR / "app" / "classic"
if str(LEGACY_DIR) not in sys.path:
    sys.path.insert(0, str(LEGACY_DIR))
legacy = importlib.import_module("classic_gui")
from batch_contract_window import BatchContractWindow


class ProjectEditionGUI(legacy.RedactGUI):
    def __init__(self):
        super().__init__()
        self.root.title("云墨卷宗卫士 · 项目版")
        self.root.geometry("960x700")
        self.root.minsize(800, 650)
        self._batch_window = None
        self._add_project_entry()
        self.root.protocol('WM_DELETE_WINDOW', self._close_project_edition)

    def _close_project_edition(self):
        if self._batch_window and self._batch_window.busy:
            messagebox.showinfo('任务处理中', '批量识别或脱敏完成后即可退出。', parent=self.root)
            return
        self.root.destroy()

    def _add_project_entry(self):
        # 状态栏是根窗口最后一个 ttk.Frame；将项目入口放在它之前。
        status_frame = None
        for child in reversed(self.root.winfo_children()):
            if isinstance(child, ttk.Frame):
                status_frame = child
                break

        card = legacy.RoundedCard(self.root, radius=14)
        pack_options = {"fill": "x", "padx": 14, "pady": (0, 6)}
        if status_frame is not None:
            pack_options["before"] = status_frame
        card.pack(**pack_options)
        content = card.content
        content.columnconfigure(0, weight=1)

        text = ttk.Frame(content, style="Card.TFrame")
        text.grid(row=0, column=0, sticky="ew", padx=(4, 12), pady=6)
        ttk.Label(text, text="项目批量合同脱敏", style="Card.TLabel",
                  font=(legacy.FONT, 12, "bold")).pack(anchor="w")
        ttk.Label(text, text="多份合同共用实体映射，先确认再统一脱敏",
                  style="CardMuted.TLabel", font=(legacy.FONT, 10)).pack(anchor="w", pady=(2, 0))

        icon = legacy._make_icon("\uE8A5", "#FFFFFF")
        self._icons["project_batch"] = icon
        ttk.Button(content, text=" 批量合同脱敏", command=self.open_batch_contracts,
                   style="Accent.TButton", image=icon, compound="left",
                   padding=(18, 10)).grid(row=0, column=1, sticky="e", padx=4, pady=4)

    def open_batch_contracts(self):
        if self._batch_window is None:
            self._batch_window = BatchContractWindow(self.root)
        self._batch_window.show()


if __name__ == "__main__":
    ProjectEditionGUI().run()
