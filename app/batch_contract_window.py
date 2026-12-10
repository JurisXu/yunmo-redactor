# -*- coding: utf-8 -*-
"""项目批量合同脱敏工作区。

作为原版 GUI 的新增窗口使用；不改变原版单文件/目录脱敏功能。
"""
from __future__ import annotations

import os
import queue
import threading
import tkinter as tk
from functools import wraps
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk

from project_redaction import ProjectWorkspace, TYPE_LABELS

FONT = "Microsoft YaHei UI"
NAVY = "#10263F"
NAVY_2 = "#173A59"
TEAL = "#0F9DB5"
TEAL_DARK = "#087A8E"
MIST = "#EAF5F7"
BG = "#F3F6F8"
CARD = "#FFFFFF"
INK = "#152230"
MUTED = "#647482"
LINE = "#D9E2E8"
SUCCESS = "#217A55"
WARNING = "#A66418"
DANGER = "#B54747"


def _show_operation_error(method):
    @wraps(method)
    def guarded(self, *args, **kwargs):
        try:
            return method(self, *args, **kwargs)
        except Exception as exc:
            messagebox.showerror('操作未完成', str(exc), parent=self.win)
    return guarded


class BatchContractWindow:
    def __init__(self, parent):
        self.parent = parent
        self.win = tk.Toplevel(parent)
        self.win.title("项目批量合同脱敏 · 云墨卷宗卫士")
        icon_path = Path(__file__).resolve().parents[1] / "assets" / "yunmo-redactor.ico"
        try:
            if icon_path.exists():
                self.win.iconbitmap(default=str(icon_path))
        except Exception:
            pass
        self.win.geometry("1180x740")
        self.win.minsize(1000, 650)
        self.win.configure(bg=BG)
        self.win.protocol("WM_DELETE_WINDOW", self.hide)
        self.ws = None
        self.entity_rows = {}
        self.issue_count = 0
        self.busy = False
        self._events = queue.Queue()
        self._button_states = []
        self.search_var = tk.StringVar()
        self.project_var = tk.StringVar(value="尚未打开项目")
        self.path_var = tk.StringVar(value="新建项目后导入同一交易下的合同、补充协议和附件")
        self.status_var = tk.StringVar(value="准备就绪")
        self.metric_vars = {k: tk.StringVar(value="0") for k in ("文件", "实体", "待确认", "风险")}
        self._configure_style()
        self.win.after(50, self._drain_events)
        self._build()
        self.win.update_idletasks()
        sw, sh = self.win.winfo_screenwidth(), self.win.winfo_screenheight()
        self.win.geometry(f"1180x740+{max(0, (sw - 1180) // 2)}+{max(0, (sh - 740) // 2)}")
        self.win.bind("<Control-f>", lambda _e: self.search_entry.focus_set())
        self.win.bind("<F5>", lambda _e: self.refresh())
        self.win.bind("<Escape>", lambda _e: self.hide())

    def _drain_events(self):
        for _ in range(100):
            try:
                callback = self._events.get_nowait()
            except queue.Empty:
                break
            callback()
        self.win.after(50, self._drain_events)

    def _configure_style(self):
        s = ttk.Style(self.win)
        s.configure("Batch.TFrame", background=BG)
        s.configure("BatchCard.TFrame", background=CARD)
        s.configure("Batch.TLabel", background=BG, foreground=INK, font=(FONT, 10))
        s.configure("BatchMuted.TLabel", background=BG, foreground=MUTED, font=(FONT, 9))
        s.configure("BatchCard.TLabel", background=CARD, foreground=INK, font=(FONT, 10))
        s.configure("BatchCardMuted.TLabel", background=CARD, foreground=MUTED, font=(FONT, 9))
        s.configure("BatchPrimary.TButton", background=TEAL, foreground="white", borderwidth=0,
                    padding=(16, 9), font=(FONT, 10, "bold"))
        s.map("BatchPrimary.TButton", background=[("active", TEAL_DARK), ("disabled", "#A8BDC2")])
        s.configure("BatchSecondary.TButton", background=CARD, foreground=INK, bordercolor=LINE,
                    padding=(12, 8), font=(FONT, 9))
        s.map("BatchSecondary.TButton", background=[("active", MIST), ("disabled", "#EEF1F3")])
        s.configure("BatchCompact.TButton", background=CARD, foreground=INK, bordercolor=LINE,
                    padding=(8, 6), font=(FONT, 9))
        s.map("BatchCompact.TButton", background=[("active", MIST), ("disabled", "#EEF1F3")])
        s.configure("Batch.Treeview", background=CARD, fieldbackground=CARD, foreground=INK,
                    rowheight=31, borderwidth=0, font=(FONT, 9))
        s.configure("Batch.Treeview.Heading", background="#EAF0F3", foreground="#3E5364",
                    padding=(7, 8), borderwidth=0, font=(FONT, 9, "bold"))
        s.map("Batch.Treeview", background=[("selected", "#D9EEF2")], foreground=[("selected", INK)])
        s.configure("Batch.TNotebook", background=CARD, borderwidth=0)
        s.configure("Batch.TNotebook.Tab", background="#EAF0F3", foreground=MUTED, padding=(12, 8))
        s.map("Batch.TNotebook.Tab", background=[("selected", CARD)], foreground=[("selected", TEAL_DARK)])

    def _build(self):
        self._build_header()
        self._build_project_bar()
        self._build_progress()
        self._build_metrics()
        self._build_footer()
        self._build_workspace()

    def _build_header(self):
        header = tk.Frame(self.win, bg=NAVY, height=68)
        header.pack(fill="x")
        header.pack_propagate(False)
        title = tk.Frame(header, bg=NAVY)
        title.pack(side="left", padx=22, pady=10)
        tk.Label(title, text="项目批量合同脱敏", bg=NAVY, fg="white",
                 font=(FONT, 16, "bold")).pack(anchor="w")
        tk.Label(title, text="同一项目共用实体映射，新增文件沿用既有编号", bg=NAVY,
                 fg="#9FD9E2", font=(FONT, 9)).pack(anchor="w", pady=(2, 0))
        tk.Button(header, text="关闭", command=self.hide, bg=NAVY, fg="#D9E5ED",
                  activebackground=NAVY_2, activeforeground="white", relief="flat",
                  bd=0, padx=16, pady=8, font=(FONT, 9), cursor="hand2").pack(side="right", padx=18)

    def _build_project_bar(self):
        bar = tk.Frame(self.win, bg=CARD, highlightbackground=LINE, highlightthickness=1)
        bar.pack(fill="x", padx=16, pady=(14, 8))
        info = tk.Frame(bar, bg=CARD)
        info.pack(side="left", fill="x", expand=True, padx=16, pady=10)
        tk.Label(info, textvariable=self.project_var, bg=CARD, fg=INK,
                 font=(FONT, 11, "bold")).pack(anchor="w")
        tk.Label(info, textvariable=self.path_var, bg=CARD, fg=MUTED,
                 font=(FONT, 9)).pack(anchor="w", pady=(2, 0))
        buttons = ttk.Frame(bar, style="BatchCard.TFrame")
        buttons.pack(side="right", padx=12)
        ttk.Button(buttons, text="打开项目", command=self.open_project,
                   style="BatchSecondary.TButton").pack(side="left", padx=4)
        ttk.Button(buttons, text="新建项目", command=self.new_project,
                   style="BatchPrimary.TButton").pack(side="left", padx=4)

    def _build_progress(self):
        row = tk.Frame(self.win, bg=BG)
        row.pack(fill="x", padx=16, pady=(0, 8))
        self.stage_labels = {}
        for i, stage in enumerate(("导入", "识别", "确认", "脱敏", "检查", "导出"), 1):
            cell = tk.Frame(row, bg="#E7EDF1")
            cell.pack(side="left", fill="x", expand=True, padx=(0 if i == 1 else 3, 0))
            label = tk.Label(cell, text=f"{i:02d}  {stage}", bg="#E7EDF1", fg=MUTED,
                             font=(FONT, 9, "bold"), pady=7)
            label.pack(fill="x")
            self.stage_labels[stage] = label

    def _build_metrics(self):
        row = tk.Frame(self.win, bg=BG)
        row.pack(fill="x", padx=16, pady=(0, 8))
        colors = {"文件": INK, "实体": TEAL_DARK, "待确认": WARNING, "风险": DANGER}
        for name in ("文件", "实体", "待确认", "风险"):
            card = tk.Frame(row, bg=CARD, highlightbackground=LINE, highlightthickness=1)
            card.pack(side="left", fill="x", expand=True, padx=(0, 6))
            tk.Label(card, text=name, bg=CARD, fg=MUTED, font=(FONT, 8)).pack(anchor="w", padx=12, pady=(7, 0))
            tk.Label(card, textvariable=self.metric_vars[name], bg=CARD, fg=colors[name],
                     font=(FONT, 15, "bold")).pack(anchor="w", padx=12, pady=(0, 7))

    def _build_workspace(self):
        pane = ttk.Panedwindow(self.win, orient="horizontal")
        pane.pack(fill="both", expand=True, padx=16, pady=(0, 8))
        left = ttk.Frame(pane, style="BatchCard.TFrame", width=210)
        center = ttk.Frame(pane, style="BatchCard.TFrame")
        right = ttk.Frame(pane, style="BatchCard.TFrame", width=320)
        pane.add(left, weight=0)
        pane.add(center, weight=1)
        pane.add(right, weight=0)
        self.workspace_pane = pane
        self.win.after_idle(self._set_workspace_sashes)
        self._build_files(left)
        self._build_entities(center)
        self._build_review(right)

    def _set_workspace_sashes(self):
        try:
            width = max(self.workspace_pane.winfo_width(), 1000)
            self.workspace_pane.sashpos(0, 205)
            self.workspace_pane.sashpos(1, width - 325)
        except tk.TclError:
            pass

    def _section_header(self, parent, title, action_text=None, action=None):
        row = ttk.Frame(parent, style="BatchCard.TFrame")
        row.pack(fill="x", padx=12, pady=(11, 7))
        ttk.Label(row, text=title, style="BatchCard.TLabel",
                  font=(FONT, 10, "bold")).pack(side="left")
        if action_text:
            ttk.Button(row, text=action_text, command=action,
                       style="BatchSecondary.TButton").pack(side="right")
        return row

    def _build_files(self, parent):
        self._section_header(parent, "项目文件", "导入文件", self.import_files)
        self.file_tree = ttk.Treeview(parent, columns=("status",), show="tree headings",
                                      style="Batch.Treeview", selectmode="extended")
        self.file_tree.heading("#0", text="文件")
        self.file_tree.heading("status", text="状态")
        self.file_tree.column("#0", width=165, minwidth=110)
        self.file_tree.column("status", width=70, anchor="center")
        self.file_tree.pack(fill="both", expand=True, padx=8, pady=(0, 8))

    def _build_entities(self, parent):
        head = self._section_header(parent, "实体映射")
        self.search_entry = ttk.Entry(head, textvariable=self.search_var, width=23)
        self.search_entry.pack(side="right", padx=(8, 0))
        ttk.Label(head, text="搜索", style="BatchCardMuted.TLabel").pack(side="right")
        self.search_entry.bind("<KeyRelease>", lambda _e: self.refresh_entities())
        tools = ttk.Frame(parent, style="BatchCard.TFrame")
        tools.pack(fill="x", padx=8, pady=(0, 7))
        tool_buttons = []
        for text, cmd in (("确认选中", self.confirm_selected), ("全部确认", self.confirm_all),
                          ("合并", self.merge_selected), ("修改", self.edit_selected)):
            tool_buttons.append(ttk.Button(tools, text=text, command=cmd, style='BatchCompact.TButton'))
        more_menu = tk.Menu(tools, tearoff=False, font=(FONT, 9))
        more_menu.add_command(label="新增实体", command=self.add_entity)
        more_menu.add_command(label="补充别名", command=self.add_alias)
        more_menu.add_separator()
        more_menu.add_command(label="拆分别名", command=self.split_alias)
        more_menu.add_separator()
        more_menu.add_command(label="锁定 / 解锁", command=self.toggle_lock)
        more_menu.add_command(label="忽略实体", command=self.ignore_selected)
        tool_buttons.append(ttk.Menubutton(tools, text='更多', menu=more_menu, style='BatchCompact.TButton'))
        def arrange(event):
            columns = 3 if event.width < 480 else 5
            for index, button in enumerate(tool_buttons):
                button.grid(row=index // columns, column=index % columns, sticky='w', padx=(0, 4), pady=2)
        tools.bind('<Configure>', arrange)
        columns = ("original", "replacement", "role", "count", "files", "status")
        labels = {"original": "原始实体", "replacement": "脱敏名称", "role": "类型 / 角色",
                  "count": "次数", "files": "文件", "status": "状态"}
        widths = {"original": 165, "replacement": 105, "role": 120,
                  "count": 45, "files": 45, "status": 65}
        body = ttk.Frame(parent, style='BatchCard.TFrame')
        body.pack(fill='both', expand=True, padx=8, pady=(0, 8))
        body.rowconfigure(0, weight=1)
        body.columnconfigure(0, weight=1)
        self.entity_tree = ttk.Treeview(body, columns=columns, show="headings",
                                        style="Batch.Treeview", selectmode="extended")
        for col in columns:
            self.entity_tree.heading(col, text=labels[col])
            self.entity_tree.column(col, width=widths[col], minwidth=40,
                                    anchor="center" if col in {"count", "files", "status"} else "w")
        self.entity_tree.grid(row=0, column=0, sticky='nsew')
        xbar = ttk.Scrollbar(body, orient='horizontal', command=self.entity_tree.xview)
        ybar = ttk.Scrollbar(body, orient='vertical', command=self.entity_tree.yview)
        xbar.grid(row=1, column=0, sticky='ew')
        ybar.grid(row=0, column=1, sticky='ns')
        self.entity_tree.configure(xscrollcommand=xbar.set, yscrollcommand=ybar.set)
        self.entity_tree.bind("<<TreeviewSelect>>", self.show_entity)
        self.entity_tree.bind("<Double-1>", lambda _e: self.edit_selected())

    def _build_review(self, parent):
        self._section_header(parent, "复核详情")
        self.tabs = ttk.Notebook(parent, style="Batch.TNotebook")
        self.tabs.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        self.context_text = self._text_tab("出现位置")
        self.preview_text = self._text_tab("替换预览")
        self.risk_text = self._text_tab("风险提示")

    def _text_tab(self, title):
        frame = ttk.Frame(self.tabs, style="BatchCard.TFrame")
        self.tabs.add(frame, text=title)
        text = tk.Text(frame, wrap="word", bg=CARD, fg=INK, relief="flat", bd=0,
                       width=34, height=12, padx=11, pady=11,
                       font=(FONT, 9), spacing3=5, cursor="arrow")
        bar = ttk.Scrollbar(frame, command=text.yview)
        text.configure(yscrollcommand=bar.set, state="disabled")
        text.pack(side="left", fill="both", expand=True)
        bar.pack(side="right", fill="y")
        return text

    def _build_footer(self):
        footer = tk.Frame(self.win, bg=CARD, highlightbackground=LINE, highlightthickness=1)
        footer.pack(fill="x", side="bottom", padx=16, pady=(0, 14))
        tk.Label(footer, text="原件只读 · 映射表与对外文件分开保存", bg=CARD,
                 fg=MUTED, font=(FONT, 9)).pack(side="left", padx=14, pady=12)
        self.footer_buttons = []
        actions = tk.Frame(footer, bg=CARD)
        actions.pack(side="right", padx=10, pady=7)
        for text, cmd, primary in (("识别实体", self.recognize, False),
                                   ("执行脱敏", self.redact, True),
                                   ("检查", self.check, False),
                                   ("导出", self.export, False)):
            button = ttk.Button(actions, text=text, command=cmd,
                                style="BatchPrimary.TButton" if primary else "BatchSecondary.TButton")
            button.pack(side="left", padx=3)
            self.footer_buttons.append(button)
        tk.Label(footer, textvariable=self.status_var, bg=CARD, fg=TEAL_DARK,
                 font=(FONT, 9, "bold")).pack(side="right", padx=12)

    @staticmethod
    def _set_text(widget, value):
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        widget.insert("1.0", value)
        widget.configure(state="disabled")

    def _require_project(self):
        if self.busy:
            self.status_var.set('正在处理，请稍候…')
            return False
        if self.ws:
            return True
        messagebox.showinfo("项目批量脱敏", "请先新建或打开项目。", parent=self.win)
        return False

    def new_project(self):
        if self.busy:
            return
        folder = filedialog.askdirectory(title="选择项目目录", parent=self.win)
        if not folder:
            return
        name = simpledialog.askstring("新建项目", "项目名称", initialvalue=Path(folder).name,
                                      parent=self.win)
        if name is None:
            return
        reversible = messagebox.askyesno(
            "保存实体映射",
            "是否保存独立实体映射表？\n\n保存时，映射表位于私密目录，不与对外文件混放。",
            parent=self.win)
        try:
            self.ws = ProjectWorkspace.create(folder, name, reversible)
            self.status_var.set("项目已创建")
            self.refresh()
        except Exception as exc:
            messagebox.showerror("创建失败", str(exc), parent=self.win)

    def open_project(self):
        if self.busy:
            return
        folder = filedialog.askdirectory(title="打开项目", parent=self.win)
        if not folder:
            return
        try:
            self.ws = ProjectWorkspace.open(folder)
            self.status_var.set("项目已打开")
            self.refresh()
        except Exception as exc:
            messagebox.showerror("打开失败", str(exc), parent=self.win)

    def import_files(self):
        if not self._require_project():
            return
        paths = filedialog.askopenfilenames(
            title="导入合同文件",
            filetypes=[("Word / 文本", "*.docx *.txt"), ("Word 文档", "*.docx"), ("文本", "*.txt")],
            parent=self.win)
        if not paths:
            return
        try:
            added = self.ws.import_files(paths)
            self.status_var.set(f"已导入 {len(added)} 份文件")
            self.refresh()
        except Exception as exc:
            messagebox.showerror("导入失败", str(exc), parent=self.win)

    def _run_background(self, status, task, done):
        if self.busy:
            return
        self.busy = True
        self.status_var.set(status)
        def freeze(parent):
            for widget in parent.winfo_children():
                if isinstance(widget, (ttk.Button, ttk.Menubutton)):
                    self._button_states.append((widget, str(widget.cget('state'))))
                    widget.configure(state='disabled')
                freeze(widget)
        freeze(self.win)

        def finish(result=None, error=None):
            self.busy = False
            for button, state in self._button_states:
                button.configure(state=state)
            self._button_states.clear()
            if error:
                self.status_var.set("操作失败")
                messagebox.showerror("操作失败", str(error), parent=self.win)
            else:
                done(result)
            self.refresh()

        def worker():
            try:
                result = task()
                self._events.put(lambda: finish(result=result))
            except Exception as exc:
                self._events.put(lambda err=exc: finish(error=err))

        threading.Thread(target=worker, daemon=True).start()

    def recognize(self):
        if not self._require_project():
            return
        selected = {self.file_tree.item(row, "tags")[0] for row in self.file_tree.selection()
                    if self.file_tree.item(row, "tags")}
        self._run_background("正在识别…", lambda: self.ws.recognize(selected or None),
                             lambda result: self.status_var.set(f"已识别 {len(result)} 个实体" if result
                                 else '未发现实体；请核对全文，可在“更多 → 新增实体”补充遗漏。'))

    @_show_operation_error
    def add_entity(self):
        if not self._require_project():
            return
        value = simpledialog.askstring('新增实体', '输入原文中的完整名称（姓名、公司或其他敏感文字）', parent=self.win)
        if not value:
            return
        label = simpledialog.askstring('实体类型', '输入类型：姓名、公司名称、项目名称、身份证号、手机号、银行账号、邮箱、统一社会信用代码、详细地址',
                                       initialvalue='姓名', parent=self.win)
        if label is None:
            return
        kind = next((key for key, name in TYPE_LABELS.items() if name == label.strip()), None)
        if kind is None:
            raise ValueError('请使用提示中的实体类型。')
        self.ws.add_entity(value, kind)
        self.status_var.set('已新增实体，请核对出现位置和脱敏名称后确认。')
        self.refresh()

    @_show_operation_error
    def add_alias(self):
        if not self._require_project():
            return
        ids = self.selected_entities()
        if len(ids) != 1:
            raise ValueError('请选择一个需要补充别名的实体。')
        value = simpledialog.askstring('补充别名', '输入原文中属于同一主体的别名或简称', parent=self.win)
        if not value:
            return
        self.ws.add_alias(ids[0], value)
        self.status_var.set('已补充别名，该实体需要重新确认并重新脱敏。')
        self.refresh()

    def selected_entities(self):
        return [self.entity_rows[row] for row in self.entity_tree.selection()
                if row in self.entity_rows]

    @_show_operation_error
    def confirm_selected(self):
        if not self._require_project():
            return
        ids = self.selected_entities()
        for entity_id in ids:
            self.ws.update_entity(entity_id, status="confirmed")
        self.status_var.set(f"已确认 {len(ids)} 个实体")
        self.refresh()

    @_show_operation_error
    def confirm_all(self):
        if not self._require_project():
            return
        count = self.ws.confirm_all()
        self.status_var.set(f"已确认 {count} 个实体")
        self.refresh()

    @_show_operation_error
    def edit_selected(self):
        if not self._require_project():
            return
        ids = self.selected_entities()
        if len(ids) != 1:
            messagebox.showinfo("修改实体", "请选择一个实体。", parent=self.win)
            return
        entity = self.ws.entities[ids[0]]
        if entity.locked:
            messagebox.showwarning("实体已锁定", "请先解锁后再修改。", parent=self.win)
            return
        value = simpledialog.askstring("修改脱敏名称", f"{entity.canonical} →",
                                       initialvalue=entity.replacement, parent=self.win)
        if value and value.strip():
            self.ws.update_entity(entity.id, replacement=value.strip(), status="confirmed")
            self.status_var.set("脱敏名称已更新")
            self.refresh()

    def merge_selected(self):
        if not self._require_project():
            return
        ids = self.selected_entities()
        if len(ids) < 2:
            messagebox.showinfo("合并实体", "请选择至少两个实体，第一个作为主实体。", parent=self.win)
            return
        target = self.ws.entities[ids[0]]
        if messagebox.askyesno("合并实体", f"合并到“{target.canonical}”？", parent=self.win):
            try:
                self.ws.merge_entities(ids[0], ids[1:])
                self.status_var.set("实体已合并")
                self.refresh()
            except Exception as exc:
                messagebox.showerror("合并失败", str(exc), parent=self.win)

    def split_alias(self):
        if not self._require_project():
            return
        ids = self.selected_entities()
        if len(ids) != 1:
            messagebox.showinfo("拆分别名", "请选择一个包含别名的实体。", parent=self.win)
            return
        entity = self.ws.entities[ids[0]]
        if not entity.aliases:
            messagebox.showinfo("拆分别名", "当前实体没有可拆分的别名。", parent=self.win)
            return
        alias = simpledialog.askstring("拆分别名", "输入要拆分的别名",
                                       initialvalue=entity.aliases[0], parent=self.win)
        if not alias:
            return
        try:
            self.ws.split_alias(entity.id, alias.strip())
            self.status_var.set("别名已拆分")
            self.refresh()
        except Exception as exc:
            messagebox.showerror("拆分失败", str(exc), parent=self.win)

    @_show_operation_error
    def toggle_lock(self):
        if not self._require_project():
            return
        for entity_id in self.selected_entities():
            entity = self.ws.entities[entity_id]
            self.ws.update_entity(entity_id, locked=not entity.locked)
        self.status_var.set("锁定状态已更新")
        self.refresh()

    @_show_operation_error
    def ignore_selected(self):
        if not self._require_project():
            return
        ids = self.selected_entities()
        if not ids:
            return
        if messagebox.askyesno("忽略实体", f"忽略选中的 {len(ids)} 个实体？", parent=self.win):
            for entity_id in ids:
                self.ws.update_entity(entity_id, status="ignored")
            self.status_var.set("实体已忽略")
            self.refresh()

    def redact(self):
        if not self._require_project():
            return
        pending = self.ws.summary()["pending"]
        if pending:
            messagebox.showwarning("仍有待确认实体", f"请先处理 {pending} 个待确认实体。", parent=self.win)
            return
        if not messagebox.askyesno("执行脱敏", "生成新的脱敏文件，原文件不会被覆盖。", parent=self.win):
            return
        self._run_background("正在脱敏…", self.ws.redact_files,
                             lambda result: self.status_var.set(f"已生成 {len(result)} 份脱敏文件"))

    def check(self):
        if not self._require_project():
            return
        try:
            issues = self.ws.check_project()
            self.issue_count = len(issues)
            if issues:
                lines = [f"{i + 1}. {item['kind']}\n{item.get('file', '项目')} · {item.get('value', '')}"
                         for i, item in enumerate(issues)]
                self._set_text(self.risk_text, "\n\n".join(lines))
                self.status_var.set(f"发现 {len(issues)} 项待复核")
            else:
                warnings = self.ws.export_warnings()
                notes = ['文字检查未发现已知残留、映射冲突或关键交易事实误改。', '仍须人工核对全文，检查结果不代表文件已完全去身份。']
                if warnings['no_entities']:
                    notes.append(f"{warnings['no_entities']} 份文件未发现需要脱敏的实体，请补充遗漏或确认无需脱敏。")
                if warnings['privacy']:
                    notes.append('未自动清理：' + '、'.join(warnings['privacy']) + '。对外发送前须另行检查。')
                self._set_text(self.risk_text, '\n\n'.join(notes))
                self.status_var.set('文字检查完成，导出前请复核未覆盖内容。')
            self.tabs.select(self.risk_text.master)
            self.refresh()
        except Exception as exc:
            messagebox.showerror("检查失败", str(exc), parent=self.win)

    def export(self):
        if not self._require_project():
            return
        try:
            warnings = self.ws.export_warnings()
            if warnings['no_entities'] and not messagebox.askyesno('确认无需脱敏',
                    f"{warnings['no_entities']} 份文件未发现需要脱敏的实体。\n\n请检查全文；有遗漏请取消并新增实体。确认这些文件无需进一步文字脱敏后，才继续导出。", parent=self.win):
                return
            if warnings['privacy'] and not messagebox.askyesno('复核文字以外的内容',
                    '以下内容未自动清理：' + '、'.join(warnings['privacy']) + '。\n\n请先独立检查，不应直接对外发送未经复核的文件。已完成检查并仍要导出？', parent=self.win):
                return
            manifest = self.ws.export_manifest(acknowledge_privacy=True, acknowledge_no_entities=True)
            self.status_var.set("导出清单已生成")
            self.refresh()
            if messagebox.askyesno("导出完成", "是否打开对外文件目录？", parent=self.win):
                os.startfile(str(manifest.parent))
        except Exception as exc:
            messagebox.showerror("导出失败", str(exc), parent=self.win)

    def refresh(self):
        if not self.ws:
            return
        self.project_var.set(self.ws.data.get("name", self.ws.root.name))
        mode = "可逆" if self.ws.data.get("reversible") else "不可逆"
        path_text = str(self.ws.root)
        if len(path_text) > 72:
            path_text = path_text[:32] + "…" + path_text[-36:]
        self.path_var.set(f"{path_text}  ·  {mode}模式")
        for row in self.file_tree.get_children():
            self.file_tree.delete(row)
        for record in self.ws.data.get("files", []):
            self.file_tree.insert("", "end", text=record["name"],
                                  values=(record.get("status", "待识别"),), tags=(record["id"],))
        self.refresh_entities()
        summary = self.ws.summary()
        self.metric_vars["文件"].set(str(summary["files"]))
        self.metric_vars["实体"].set(str(summary["entities"]))
        self.metric_vars["待确认"].set(str(summary["pending"]))
        self.metric_vars["风险"].set(str(self.issue_count))
        for name, label in self.stage_labels.items():
            active = name == summary["stage"]
            label.configure(bg=TEAL if active else "#E7EDF1",
                            fg="white" if active else MUTED)

    def refresh_entities(self):
        for row in self.entity_tree.get_children():
            self.entity_tree.delete(row)
        self.entity_rows.clear()
        if not self.ws:
            return
        query = self.search_var.get().strip().lower()
        for entity in self.ws.entities.values():
            searchable = " ".join([entity.canonical, entity.replacement, entity.role,
                                   *entity.aliases, *entity.files]).lower()
            if query and query not in searchable:
                continue
            status = {"pending": "待确认", "confirmed": "已确认", "ignored": "已忽略"}.get(
                entity.status, entity.status)
            role = TYPE_LABELS.get(entity.type, entity.type)
            if entity.role:
                role += f" / {entity.role}"
            if entity.locked:
                status = "已锁定"
            row = self.entity_tree.insert("", "end", values=(entity.canonical, entity.replacement,
                                                               role, entity.count, len(entity.files), status))
            self.entity_rows[row] = entity.id

    def show_entity(self, _event=None):
        ids = self.selected_entities()
        if len(ids) != 1 or not self.ws:
            return
        entity = self.ws.entities[ids[0]]
        lines = [f"{entity.canonical}  →  {entity.replacement}",
                 f"类型：{TYPE_LABELS.get(entity.type, entity.type)}",
                 f"角色：{entity.role or '未标注'}",
                 f"别名：{'、'.join(entity.aliases) or '无'}", ""]
        for occurrence in entity.occurrences:
            lines.extend([f"{occurrence.file_name}  × {occurrence.count}", occurrence.context, ""])
        self._set_text(self.context_text, "\n".join(lines))
        previews = []
        for occurrence in entity.occurrences:
            after = occurrence.context
            for source in [entity.canonical, *entity.aliases]:
                after = after.replace(source, entity.replacement)
            previews.append(f"{occurrence.file_name}\n原文  {occurrence.context}\n结果  {after}")
        self._set_text(self.preview_text, "\n\n".join(previews) or "暂无预览")

    def show(self):
        self.win.deiconify()
        self.win.lift()
        self.win.focus_force()

    def hide(self):
        self.win.withdraw()
