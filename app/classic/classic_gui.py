# -*- coding: utf-8 -*-
"""GUI wrapper for 本地法律文书脱敏工具 — tkinter 可视化界面.
Imports from redact.py without modifying it.  Run: python yunmo_redactor_classic.pyw
"""
import io
import os
import sys
import time
import threading
import subprocess
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from pathlib import Path
from types import SimpleNamespace
from datetime import datetime

# ── Ensure we can import redact from the same directory ──────────────
TOOL_DIR = Path(__file__).resolve().parent
if str(TOOL_DIR) not in sys.path:
    sys.path.insert(0, str(TOOL_DIR))
os.chdir(str(TOOL_DIR))

from redact import __version__, load_config, PseudonymMap, _process_one, self_test

# ═══════════════════════════════════════════════════════════════════════
# 云霭晨光主题 — 浅色底 + 雾青→柔紫渐变 + 深色日志对比焦点
# ═══════════════════════════════════════════════════════════════════════
PAPER_BG = "#F5F9FA"       # 雾青白底
CARD_BG = "#FFFFFF"        # 卡片白
ACCENT = "#0F9DB5"         # 主色: 沉稳雾青(唯一彩色)
ACCENT_DEEP = "#0B7F94"    # 主色加深(小字号文字/焦点, 对比度≥4.5:1)
ACCENT_LIGHT = "#7FD4DE"   # 主色提亮(深色底上使用)
ACCENT_HOVER = "#0C899F"   # 主色悬停
ACCENT_PRESSED = "#0A7285" # 主色按下
INK = "#1E293B"            # 深蓝灰主文字
INK_2 = "#64748B"          # 次级文字
LINE = "#E2E8F0"           # 浅灰边框
LINE_2 = "#CBD5E1"         # 按钮描边
HOVER = "#EDF4F5"          # 按钮悬停(冷灰)
PRESSED = "#E1EAEC"        # 按钮按下(冷灰)
TROUGH = "#E3E9ED"         # 进度条/滚动条槽色(冷灰)
NIGHT_1 = "#0F172A"        # 日志区深空蓝
NIGHT_2 = "#1B2537"
LOG_INFO = "#D4D4D4"       # 日志常规
LOG_OK = "#3ECF8E"         # 日志成功(翠绿)
LOG_WARN = "#FBBF24"       # 日志警告(琥珀)
LOG_ERROR = "#F87171"      # 日志错误(红)
FONT = "Microsoft YaHei"
FONT_TITLE = "Microsoft YaHei"  # 标题用雅黑(现代感)


# ╔══════════════════════════════════════════════════════════════════════╗
# ║            图标渲染 — Segoe MDL2 Assets 单色图标                      ║
# ║  用 Pillow 从系统字体渲染为透明底 PhotoImage, 颜色随文字走,           ║
# ║  替代 emoji(彩色表情风格不可控, 是塑料感主要来源)。                   ║
# ╚══════════════════════════════════════════════════════════════════════╝
_ICON_FONT = r"C:\Windows\Fonts\segmdl2.ttf"


def _make_icon(char, color=INK, size=20):
    """渲染单色图标为透明底 PhotoImage; 失败时返回 None(按钮退化为纯文字)。"""
    try:
        from PIL import Image, ImageDraw, ImageFont, ImageTk
        font = ImageFont.truetype(_ICON_FONT, size)
        img = Image.new("RGBA", (size + 4, size + 4), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        draw.text((2, 1), char, font=font, fill=color + "FF")
        img = img.resize((size, size), Image.LANCZOS)
        return ImageTk.PhotoImage(img)
    except Exception:
        return None


# ╔══════════════════════════════════════════════════════════════════════╗
# ║            圆角卡片 — Pillow 渲染圆角+微阴影位图作背景               ║
# ║  RoundedCard 是"现代设计感"核心: 悬浮白卡+圆角+底部微阴影,           ║
# ║  内容控件放入 .content(白底布局区), 位图按实际尺寸动态渲染,          ║
# ║  窗口缩放 120ms 防抖重绘; 渲染失败自动降级为纯白卡(功能不受影响)。  ║
# ╚══════════════════════════════════════════════════════════════════════╝
def _render_rounded_card(w, h, radius=14):
    """渲染圆角白卡位图(含底部微阴影), 尺寸比卡片四周外扩 6px。"""
    from PIL import Image, ImageDraw, ImageTk
    W, H = w + 6, h + 6
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    # 微阴影: 深墨蓝 9% 透明度, 相对卡片右移 1px 下移 3px
    d.rounded_rectangle([3, 5, W - 2, H - 3], radius, fill=(15, 23, 42, 22))
    # 白卡 + 1px 细边框
    d.rounded_rectangle([2, 2, W - 3, H - 3], radius, fill="#FFFFFF",
                        outline=LINE, width=1)
    return ImageTk.PhotoImage(img)


class RoundedCard(tk.Frame):
    """圆角白卡容器: 内容控件放入 .content, 标题用 title() 创建(占 grid 第 0 行)。"""

    def __init__(self, parent, radius=14):
        super().__init__(parent, bg=PAPER_BG)
        self._radius = radius
        self._size = None
        self._bg = None
        self._after = None
        # content 用 grid 正常布局(贡献请求尺寸); padx/pady 留出四角半径,
        # 使圆角外的透明位图区域露出页面底色
        self.content = tk.Frame(self, bg=CARD_BG, highlightthickness=0)
        self.content.grid(row=0, column=0, sticky="nsew",
                          padx=radius, pady=radius)
        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(0, weight=1)
        self.bind("<Configure>", self._on_configure)

    def title(self, text, columns=4):
        lbl = tk.Label(self.content, text=f"● {text}", bg=CARD_BG,
                       fg=ACCENT_DEEP, font=(FONT, 11, "bold"), anchor="w")
        lbl.grid(row=0, column=0, columnspan=columns, sticky="w", pady=(0, 6))
        return lbl

    def _on_configure(self, e):
        if e.width < 60 or e.height < 40:
            return
        if self._size == (e.width, e.height):
            return
        self._size = (e.width, e.height)
        if self._after is not None:
            self.after_cancel(self._after)
        self._after = self.after(120, self._redraw)

    def _redraw(self):
        self._after = None
        w, h = self._size
        try:
            img = _render_rounded_card(w, h, self._radius)
        except Exception:
            return  # 渲染失败: 退化为纯白卡(无圆角阴影, 功能不受影响)
        if self._bg is not None:
            self._bg.configure(image=img)
            self._bg.image = img
        else:
            self._bg = tk.Label(self, image=img, bg=PAPER_BG, bd=0,
                                highlightthickness=0)
            self._bg.place(x=-3, y=-1, width=w + 6, height=h + 6)
            self._bg.image = img
            self._bg.lower()  # 置于底层: 不遮挡内容控件交互


# ╔══════════════════════════════════════════════════════════════════════╗
# ║                    ThreadSafeStringIO                                ║
# ╚══════════════════════════════════════════════════════════════════════╝

class ThreadSafeStringIO(io.StringIO):
    """StringIO that forwards complete lines to the GUI main thread via after_idle.
    This captures all print() output from redact.py without modifying it."""
    def __init__(self, root, callback):
        super().__init__()
        self.root = root
        self.callback = callback          # callback(level, message)
        self._buf = ""

    def write(self, s):
        super().write(s)
        self._buf += s
        while "\n" in self._buf:
            line, self._buf = self._buf.split("\n", 1)
            if line.strip():
                self.root.after_idle(lambda m=line: self.callback("info", m))

    def flush(self):
        if self._buf.strip():
            self.root.after_idle(lambda m=self._buf: self.callback("info", m))
            self._buf = ""


# ╔══════════════════════════════════════════════════════════════════════╗
# ║                    RedactGUI — Main Application                      ║
# ╚══════════════════════════════════════════════════════════════════════╝

class RedactGUI:
    def __init__(self):
        # 拖拽支持: 已安装 tkinterdnd2 则用其根窗口, 否则降级为普通 Tk
        try:
            from tkinterdnd2 import TkinterDnD, DND_FILES
            self.root = TkinterDnD.Tk()
            self._dnd_available = True
            self._dnd_files = DND_FILES
        except ImportError:
            self.root = tk.Tk()
            self._dnd_available = False
        self.root.title(f"云墨卷宗卫士 v{__version__}")
        self.root.configure(bg=PAPER_BG)
        self.root.geometry("960x620")   # 高度较旧版缩小约0.5厘米(减留白)
        self.root.minsize(760, 540)
        # Center on screen
        self.root.update_idletasks()
        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        w, h = 960, 620
        self.root.geometry(f"{w}x{h}+{(sw - w) // 2}+{(sh - h) // 2}")

        # ── 鎏金宣纸主题 (clam 基底, 可定制边框/指示器颜色) ──────────
        style = ttk.Style()
        style.theme_use("clam")
        style.configure(".", background=PAPER_BG, foreground=INK,
                        font=(FONT, 11))
        style.configure("TFrame", background=PAPER_BG)
        style.configure("TLabel", background=PAPER_BG, foreground=INK)
        style.configure("Muted.TLabel", foreground=INK_2)
        style.configure("Title.TLabel", background=PAPER_BG, foreground=INK,
                        font=(FONT_TITLE, 18, "bold"))
        style.configure("Sub.TLabel", background=PAPER_BG, foreground=INK_2,
                        font=(FONT, 11))
        style.configure("TLabelframe", background=PAPER_BG, bordercolor=LINE,
                        relief="solid", borderwidth=1)
        style.configure("TLabelframe.Label", background=PAPER_BG,
                        foreground=ACCENT_DEEP, font=(FONT, 10, "bold"))
        style.configure("TEntry", fieldbackground=CARD_BG, foreground=INK,
                        bordercolor=LINE, lightcolor=LINE, darkcolor=LINE,
                        insertcolor=INK, padding=(6, 5))
        style.map("TEntry", bordercolor=[("focus", ACCENT_DEEP)],
                  lightcolor=[("focus", ACCENT_DEEP)], darkcolor=[("focus", ACCENT_DEEP)])
        style.configure("TButton", background=CARD_BG, foreground=INK,
                        bordercolor=LINE, lightcolor=LINE, darkcolor=LINE,
                        font=(FONT, 11))
        style.map("TButton",
                  background=[("active", HOVER), ("pressed", PRESSED)],
                  bordercolor=[("active", ACCENT_DEEP), ("focus", ACCENT_DEEP)],
                  lightcolor=[("focus", ACCENT_DEEP)],
                  darkcolor=[("focus", ACCENT_DEEP)])
        style.configure("TCheckbutton", background=PAPER_BG, foreground=INK)
        style.map("TCheckbutton", background=[("active", PAPER_BG)],
                  indicatorcolor=[("selected", ACCENT_DEEP), ("!selected", LINE_2)])
        style.configure("TRadiobutton", background=PAPER_BG, foreground=INK)
        style.map("TRadiobutton", background=[("active", PAPER_BG)],
                  indicatorcolor=[("selected", ACCENT_DEEP), ("!selected", LINE_2)])
        style.configure("Accent.TButton", background=ACCENT, foreground="#FFFFFF",
                        font=(FONT, 13, "bold"), bordercolor=ACCENT,
                        borderwidth=0)
        style.map("Accent.TButton",
                  background=[("active", ACCENT_HOVER), ("pressed", ACCENT_PRESSED)],
                  bordercolor=[("active", ACCENT_DEEP), ("focus", ACCENT_DEEP),
                               ("disabled", "#B8C4CE")])
        style.configure("TProgressbar", background=ACCENT, troughcolor=TROUGH,
                        bordercolor=LINE, lightcolor=ACCENT, darkcolor=ACCENT)
        style.configure("Vertical.TScrollbar", background=TROUGH,
                        troughcolor=PAPER_BG, bordercolor=LINE,
                        lightcolor=TROUGH, darkcolor=LINE_2)
        style.configure("Horizontal.TSeparator", background=LINE)
        # 白卡片(输入文件/脱敏选项/高级选项)
        style.configure("Card.TLabelframe", background=CARD_BG, bordercolor=LINE,
                        relief="solid", borderwidth=1)
        style.configure("Card.TLabelframe.Label", background=CARD_BG,
                        foreground=ACCENT_DEEP, font=(FONT, 11, "bold"))
        style.configure("Card.TFrame", background=CARD_BG)
        style.configure("Card.TLabel", background=CARD_BG, foreground=INK)
        style.configure("CardMuted.TLabel", background=CARD_BG, foreground=INK_2)
        style.configure("CardAccent.TLabel", background=CARD_BG, foreground=ACCENT_DEEP,
                        font=(FONT, 10, "bold"))
        style.configure("Card.TCheckbutton", background=CARD_BG, foreground=INK)
        style.map("Card.TCheckbutton", background=[("active", CARD_BG)],
                  indicatorcolor=[("selected", ACCENT_DEEP), ("!selected", LINE_2)])
        style.configure("Card.TRadiobutton", background=CARD_BG, foreground=INK)
        style.map("Card.TRadiobutton", background=[("active", CARD_BG)],
                  indicatorcolor=[("selected", ACCENT_DEEP), ("!selected", LINE_2)])
        # 深夜蓝墨卡片(日志区)
        style.configure("Night.TLabelframe", background=NIGHT_1,
                        bordercolor=NIGHT_2, relief="solid", borderwidth=1)
        style.configure("Night.TLabelframe.Label", background=NIGHT_1,
                        foreground=ACCENT_LIGHT, font=(FONT, 10, "bold"))

        # Variables
        self.input_var = tk.StringVar()
        self.out_var = tk.StringVar()
        self.map_var = tk.StringVar()
        self.dict_var = tk.StringVar()
        self.mode_var = tk.StringVar(value="pseudonym")
        self.addr_var = tk.BooleanVar(value=True)  # 默认勾选全部脱敏选项
        self.amount_var = tk.BooleanVar(value=True)
        self.check_var = tk.BooleanVar(value=True)
        self.report_var = tk.BooleanVar(value=True)
        self.ner_var = tk.BooleanVar(value=False)  # NER智能识别默认关(提速, 需时勾选)
        self.status_var = tk.StringVar()
        self.out_summary_var = tk.StringVar()
        # 选项变化时刷新状态栏摘要(处理中UI已禁用, 不会误覆盖"脱敏中…")
        for var in (self.mode_var, self.amount_var, self.addr_var,
                    self.check_var, self.report_var):
            var.trace_add("write", lambda *a: self._refresh_status_summary())
        self.out_var.trace_add("write", lambda *a: self._update_out_summary())
        self._refresh_status_summary()
        self.processing = False          # guard: prevent double-click
        self._ner_available = self._detect_ner()

        self._show_splash()
        self._build_ui()
        self._log(f"云墨卷宗卫士 v{__version__} 就绪", "ok")
        self._log(f"NER引擎: {'✅ 已启用' if self._ner_available else '⚠️ 未安装（点击下方按钮安装）'}", "ok" if self._ner_available else "warn")

    # ── Splash ────────────────────────────────────────────────────────
    def _show_splash(self):
        """启动闪屏: 品牌印章+产品名, 1.4s 后自动关闭。"""
        try:
            sp = tk.Toplevel(self.root)
            sp.overrideredirect(True)
            sp.configure(bg=NIGHT_1)
            sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
            w, h = 400, 200
            sp.geometry(f"{w}x{h}+{(sw - w) // 2}+{(sh - h) // 2}")
            logo = tk.Canvas(sp, width=72, height=72, bg=NIGHT_1,
                             highlightthickness=0)
            logo.pack(pady=(22, 6))
            logo.create_oval(2, 2, 70, 70, outline=ACCENT_LIGHT, width=2)
            logo.create_oval(8, 8, 64, 64, outline=ACCENT, width=3)
            logo.create_text(36, 36, text="卷", fill="#FFFFFF",
                             font=(FONT, 26, "bold"))
            tk.Label(sp, text="云墨卷宗卫士", bg=NIGHT_1, fg="#FFFFFF",
                     font=(FONT_TITLE, 19, "bold")).pack()
            tk.Label(sp, text="全程本地 · 零外传 · 可断网作业", bg=NIGHT_1,
                     fg=ACCENT_LIGHT, font=(FONT, 10)).pack(pady=(4, 0))
            tk.Label(sp, text=f"v{__version__}", bg=NIGHT_1, fg=INK_2,
                     font=(FONT, 9)).pack(pady=(6, 0))
            sp.after(1400, sp.destroy)
            sp.lift()
        except Exception:
            pass  # 闪屏失败不影响主程序

    # ── About ─────────────────────────────────────────────────────────
    def show_about(self):
        """关于窗口: 品牌/版本/卖点/售卖信息。"""
        win = tk.Toplevel(self.root)
        win.title("关于 云墨卷宗卫士")
        win.geometry("440x400")
        win.resizable(False, False)
        win.transient(self.root)
        brand = tk.Frame(win, bg=NIGHT_1, height=44)
        brand.pack(fill="x")
        brand.pack_propagate(False)
        tk.Label(brand, text="关于", bg=NIGHT_1, fg="#FFFFFF",
                 font=(FONT, 12, "bold")).pack(side="left", padx=14)
        body = ttk.Frame(win, padding=24)
        body.pack(fill="both", expand=True)
        logo = tk.Canvas(body, width=64, height=64, bg=CARD_BG,
                         highlightthickness=0)
        logo.pack()
        logo.create_oval(2, 2, 62, 62, outline=ACCENT, width=3)
        logo.create_text(32, 32, text="卷", fill=ACCENT_DEEP,
                         font=(FONT, 24, "bold"))
        tk.Label(body, text="云墨卷宗卫士", font=(FONT, 17, "bold"),
                 fg=INK).pack(pady=(10, 2))
        tk.Label(body, text=f"v{__version__} · 本地法律文书脱敏工具",
                 font=(FONT, 10), fg=INK_2).pack()
        tk.Label(body, text="全程本地 · 零外传 · 可断网作业",
                 font=(FONT, 10), fg=ACCENT_DEEP).pack(pady=(0, 8))
        ttk.Separator(body, orient="horizontal").pack(fill="x", pady=6)
        for line in ("支持格式：docx / pdf / txt",
                     "伪名化 · 掩码 · 金额 · 地址 · 防漏复核",
                     "批量处理 · 脱敏报告 · 可逆还原",
                     "© 2026 云墨卷宗卫士 · 商务合作请私信"):
            tk.Label(body, text=line, font=(FONT, 10), fg=INK_2).pack(pady=1)

    # ── NER Detection ─────────────────────────────────────────────────
    @staticmethod
    def _detect_ner():
        from importlib.util import find_spec
        return find_spec("paddlenlp") is not None

    # ── UI Construction ───────────────────────────────────────────────
    def _build_ui(self):
        pad = {"padx": 14, "pady": 6}   # 大留白: 卡片呼吸感+阴影空间

        # ──── Frame 0: Brand 顶栏(深墨蓝) ──────────────────────────
        brand = tk.Frame(self.root, bg=NIGHT_1, height=54)
        brand.pack(fill="x")
        brand.pack_propagate(False)
        tk.Label(brand, text="云墨卷宗卫士", bg=NIGHT_1, fg="#FFFFFF",
                 font=(FONT_TITLE, 17, "bold")).pack(side="left", padx=18)
        tk.Label(brand, text="全程本地 · 零外传 · 可断网作业", bg=NIGHT_1,
                 fg=ACCENT_LIGHT, font=(FONT, 11)).pack(side="right", padx=12)
        tk.Label(brand, text="支持格式：.docx / .pdf / .txt（扫描件请先转文本）", bg=NIGHT_1,
                 fg=ACCENT_LIGHT, font=(FONT, 10)).pack(side="right", padx=(0, 18))

        ttk.Separator(self.root, orient="horizontal").pack(fill="x", padx=12)

        # ──── Frame 1: File Selection (圆角卡片) ────────────────────
        file_card = RoundedCard(self.root)
        file_card.pack(fill="x", **pad)
        file_card.title("输入文件", columns=4)
        fc = file_card.content

        # Row 1: Input file/directory
        ttk.Label(fc, text="文件/文件夹:", width=14,
                  style="Card.TLabel").grid(row=1, column=0, sticky="w", pady=4)
        self.file_entry = ttk.Entry(fc, textvariable=self.input_var, width=55)
        self.file_entry.grid(row=1, column=1, sticky="ew", padx=(0, 4), pady=4)
        ttk.Button(fc, text="选文件", command=self._browse_file, width=7).grid(row=1, column=2, padx=2, pady=4)
        ttk.Button(fc, text="选文件夹", command=self._browse_dir, width=7).grid(row=1, column=3, pady=4)
        fc.columnconfigure(1, weight=1)

        # Hint
        ttk.Label(fc, text="💡 选文件=单文件脱敏  |  选文件夹=批量处理（共用同一伪名映射）",
                  font=(FONT, 11), foreground=INK_2).grid(row=2, column=0, columnspan=4, sticky="w", pady=(0, 4))

        # 拖拽支持: 文件/文件夹拖入输入框
        if self._dnd_available:
            self.file_entry.drop_target_register(self._dnd_files)
            self.file_entry.dnd_bind("<<Drop>>", self._on_drop)
            ttk.Label(fc, text="＋ 支持将文件直接拖入上方输入框",
                      font=(FONT, 11), foreground=ACCENT_DEEP).grid(row=3, column=1, sticky="w")
        else:
            ttk.Label(fc, text="⚠ 拖拽未启用 (pip install tkinterdnd2)",
                      font=(FONT, 11), foreground=ACCENT_DEEP).grid(row=3, column=1, sticky="w")

        # 输出路径(可选): 留空=输出到原文件旁
        ttk.Label(fc, text="输出路径:", width=14,
                  style="Card.TLabel").grid(row=4, column=0, sticky="w", pady=4)
        self.out_entry = ttk.Entry(fc, textvariable=self.out_var, width=55)
        self.out_entry.grid(row=4, column=1, sticky="ew", padx=(0, 4), pady=4)
        ttk.Button(fc, text="浏览…", command=self._browse_out, width=7).grid(row=4, column=2, padx=2, pady=4)
        ttk.Label(fc, text="留空=输出到原文件旁", font=(FONT, 11),
                  foreground=INK_2).grid(row=4, column=3, sticky="w", padx=2, pady=4)

        # ──── Frame 2: Options (圆角卡片) ───────────────────────────
        opt_card = RoundedCard(self.root)
        opt_card.pack(fill="x", **pad)
        opt_card.title("脱敏选项", columns=3)
        oc = opt_card.content

        # Mode radio
        ttk.Label(oc, text="脱敏模式:", width=10,
                  style="Card.TLabel").grid(row=1, column=0, sticky="w", pady=2)
        ttk.Radiobutton(oc, text="伪名化 (使用代称，须复核)", variable=self.mode_var,
                        value="pseudonym", style="Card.TRadiobutton").grid(row=1, column=1, sticky="w", padx=(0, 15))
        ttk.Radiobutton(oc, text="掩码 (部分字符隐藏)", variable=self.mode_var,
                        value="mask", style="Card.TRadiobutton").grid(row=1, column=2, sticky="w")

        # Checkboxes
        ttk.Separator(oc, orient="horizontal").grid(row=2, column=0, columnspan=3, sticky="ew", pady=6)
        ttk.Label(oc, text="增强选项:", width=10,
                  style="CardAccent.TLabel").grid(row=3, column=0, sticky="w", pady=2)
        tk.Checkbutton(oc, text="金额脱敏 (数字+大写金额X化)", variable=self.amount_var,
                       bg=CARD_BG, fg=INK, activebackground=CARD_BG, activeforeground=INK,
                       selectcolor=CARD_BG, font=(FONT, 11), highlightthickness=0,
                       anchor="w").grid(row=3, column=1, sticky="w", padx=(0, 15))
        tk.Checkbutton(oc, text="地址强模式 (正则地址识别，可能误报)", variable=self.addr_var,
                       bg=CARD_BG, fg=INK, activebackground=CARD_BG, activeforeground=INK,
                       selectcolor=CARD_BG, font=(FONT, 11), highlightthickness=0,
                       anchor="w").grid(row=3, column=2, sticky="w")

        ttk.Label(oc, text="安全选项:", width=10,
                  style="CardAccent.TLabel").grid(row=4, column=0, sticky="w", pady=2)
        tk.Checkbutton(oc, text="防漏复核 (扫描残留明文)", variable=self.check_var,
                       bg=CARD_BG, fg=INK, activebackground=CARD_BG, activeforeground=INK,
                       selectcolor=CARD_BG, font=(FONT, 11), highlightthickness=0,
                       anchor="w").grid(row=4, column=1, sticky="w", padx=(0, 15))
        tk.Checkbutton(oc, text="脱敏报告 (生成合规留痕报告)", variable=self.report_var,
                       bg=CARD_BG, fg=INK, activebackground=CARD_BG, activeforeground=INK,
                       selectcolor=CARD_BG, font=(FONT, 11), highlightthickness=0,
                       anchor="w").grid(row=4, column=2, sticky="w")

        # ──── Frame 3: Advanced Options (独立弹窗) ──────────────────
        self.adv_window = tk.Toplevel(self.root)
        self.adv_window.title("高级选项")
        self.adv_window.geometry("760x420")
        adv_brand = tk.Frame(self.adv_window, bg=NIGHT_1, height=40)
        adv_brand.pack(fill="x")
        adv_brand.pack_propagate(False)
        tk.Label(adv_brand, text="高级选项", bg=NIGHT_1, fg="#FFFFFF",
                 font=(FONT, 12, "bold")).pack(side="left", padx=14)
        self.adv_window.withdraw()   # 由「高级选项」按钮打开
        # 点 ✕ 关闭=隐藏而非销毁: 否则「指定脱敏名单」输入框被销毁,
        # 后续开始脱敏时读取它会报 invalid command name
        self.adv_window.protocol("WM_DELETE_WINDOW", self._hide_adv)

        self.adv_content = ttk.Frame(self.adv_window, padding=14)
        self.adv_content.pack(fill="both", expand=True)

        # Map file
        f0 = ttk.Frame(self.adv_content)
        f0.pack(fill="x", pady=2)
        ttk.Label(f0, text="伪名映射:", width=14).pack(side="left")
        ttk.Entry(f0, textvariable=self.map_var, width=45).pack(side="left", fill="x", expand=True, padx=(0, 4))
        ttk.Button(f0, text="浏览…", command=self._browse_map, width=6).pack(side="left")
        ttk.Label(f0, text="跨文件一致性映射 (.json)", font=(FONT, 10), foreground=INK_2).pack(side="left", padx=4)

        # Dict file
        f1 = ttk.Frame(self.adv_content)
        f1.pack(fill="x", pady=2)
        ttk.Label(f1, text="姓名词典:", width=14).pack(side="left")
        ttk.Entry(f1, textvariable=self.dict_var, width=45).pack(side="left", fill="x", expand=True, padx=(0, 4))
        ttk.Button(f1, text="浏览…", command=self._browse_dict, width=6).pack(side="left")
        ttk.Label(f1, text="正文姓名强制替换 (.txt)", font=(FONT, 10), foreground=INK_2).pack(side="left", padx=4)

        # 指定脱敏名单 (内联输入, 与姓名词典合并生效)
        f1b = ttk.Frame(self.adv_content)
        f1b.pack(fill="x", pady=2)
        ttk.Label(f1b, text="指定脱敏名单:", width=14).pack(side="left", anchor="n", pady=(4, 0))
        inner = ttk.Frame(f1b)
        inner.pack(side="left", fill="x", expand=True, padx=(0, 4))
        self.names_text = tk.Text(inner, height=3, font=(FONT, 11), bg=CARD_BG,
                                  fg=INK, insertbackground=INK, relief="solid",
                                  highlightthickness=1, highlightbackground=LINE,
                                  highlightcolor=ACCENT_DEEP, bd=0)
        self.names_text.pack(fill="both", expand=True)
        ttk.Label(f1b, text="人名/企业名每行一个\n与姓名词典合并生效", font=(FONT, 10),
                  foreground=INK_2).pack(side="left", padx=4)

        # NER status row (开关默认关闭, 勾选才启用智能识别)
        f2 = ttk.Frame(self.adv_content)
        f2.pack(fill="x", pady=4)
        if self._ner_available:
            tk.Checkbutton(f2, text="智能识别(NER) — 人名/公司/地址", variable=self.ner_var,
                           bg=PAPER_BG, fg=INK, activebackground=PAPER_BG,
                           activeforeground=INK, selectcolor=PAPER_BG,
                           font=(FONT, 11), highlightthickness=0,
                           anchor="w").pack(side="left")
            ttk.Label(f2, text="勾选后识别更全但耗时(首次加载模型约15秒)",
                      font=(FONT, 10), foreground=INK_2).pack(side="left", padx=8)
            self.install_ner_btn = None
        else:
            ttk.Label(f2, text="⚠️ NER未安装", width=45, foreground=ACCENT_DEEP).pack(side="left")
            self.install_ner_btn = ttk.Button(f2, text="一键安装NER引擎", command=self._install_ner)
            self.install_ner_btn.pack(side="left", padx=8)

        # ──── Frame 4: Action Buttons ───────────────────────────────
        action_frame = ttk.Frame(self.root)
        action_frame.pack(fill="x", **pad)

        # MDL2 单色图标(与文字同色, 替代 emoji; 渲染失败时自动退化为纯文字)
        self._icons = {
            "play_w": _make_icon("", "#FFFFFF"),  # 主按钮白图标
            "undo":   _make_icon(""),
            "folder": _make_icon(""),
            "doc":    _make_icon(""),
            "gear":   _make_icon(""),
            "repair": _make_icon(""),
            "help":   _make_icon(""),
            "list":   _make_icon(""),
            "info":   _make_icon(""),
        }

        # 第一行: 主操作(开始脱敏 + 还原 + 打开输出目录/文件)
        row1 = ttk.Frame(action_frame)
        row1.pack(fill="x", pady=(0, 4))
        self.start_btn = ttk.Button(row1, text=" 开始脱敏", command=self.start_redact,
                                    style="Accent.TButton",
                                    image=self._icons["play_w"], compound="left",
                                    padding=(20, 10))
        self.start_btn.pack(side="left", padx=(0, 10))
        ttk.Button(row1, text=" 还原脱敏", command=self.start_deredact,
                   image=self._icons["undo"], compound="left",
                   padding=(14, 9)).pack(side="left", padx=4)
        # 打开输出目录/文件: 不用固定 width(中文会按半角测宽而截字),
        # 仅用 padding 让按钮由文字自然撑宽, 保证文字完整显示
        ttk.Button(row1, text=" 打开输出目录", command=self._open_output_dir,
                   image=self._icons["folder"], compound="left",
                   padding=(14, 9)).pack(side="left", padx=4)
        ttk.Button(row1, text=" 打开脱敏文件", command=self._open_output_file,
                   image=self._icons["doc"], compound="left",
                   padding=(14, 9)).pack(side="left", padx=4)

        # 第二行: 工具按钮
        row2 = ttk.Frame(action_frame)
        row2.pack(fill="x")
        for text, icon, cmd in [
            (" 高级选项", self._icons["gear"], self._show_advanced),
            (" 自测", self._icons["repair"], self.run_self_test),
            (" 使用须知", self._icons["help"], self.show_help),
            (" 处理日志", self._icons["list"], self._show_log),
            (" 关于", self._icons["info"], self.show_about),
        ]:
            ttk.Button(row2, text=text, image=icon, compound="left",
                       command=cmd, padding=(12, 8)).pack(side="left", padx=3)

        # ──── Frame 5: Log Output (独立弹窗) ────────────────────────
        self.log_window = tk.Toplevel(self.root)
        self.log_window.title("处理日志")
        self.log_window.geometry("780x500")
        log_brand = tk.Frame(self.log_window, bg=NIGHT_1, height=40)
        log_brand.pack(fill="x")
        log_brand.pack_propagate(False)
        tk.Label(log_brand, text="处理日志", bg=NIGHT_1, fg="#FFFFFF",
                 font=(FONT, 12, "bold")).pack(side="left", padx=14)
        self.log_window.withdraw()   # 由「处理日志」按钮打开
        self.log_window.protocol("WM_DELETE_WINDOW", self._hide_log)

        log_card = ttk.Frame(self.log_window, padding=8)
        log_card.pack(fill="both", expand=True)
        self.log_text = tk.Text(log_card, wrap="word", state="disabled",
                                font=("Consolas", 11), bg=NIGHT_1, fg=LOG_INFO,
                                insertbackground="#FFFFFF", relief="flat", borderwidth=0)
        scrollbar = ttk.Scrollbar(log_card, orient="vertical", command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=scrollbar.set)

        self.log_text.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        # Color tags (翠绿成功/琥珀警告/红错误)
        self.log_text.tag_configure("info", foreground=LOG_INFO)
        self.log_text.tag_configure("ok", foreground=LOG_OK)
        self.log_text.tag_configure("warn", foreground=LOG_WARN)
        self.log_text.tag_configure("error", foreground=LOG_ERROR)
        self.log_text.tag_configure("stats", foreground=ACCENT_LIGHT)

        # ──── Status Bar ────────────────────────────────────────────
        status_frame = ttk.Frame(self.root)
        status_frame.pack(fill="x", side="bottom", padx=12, pady=(0, 4))
        ttk.Separator(status_frame, orient="horizontal").pack(fill="x")
        status_row = ttk.Frame(status_frame)
        status_row.pack(fill="x", pady=(6, 2))
        # 状态胶囊: 主色真圆点 + 文字
        self.status_dot = tk.Canvas(status_row, width=12, height=12,
                                    bg=PAPER_BG, highlightthickness=0)
        self.status_dot.create_oval(2, 2, 10, 10, fill=ACCENT, outline="")
        self.status_dot.pack(side="left", padx=(2, 8), pady=2)
        self.status_label = ttk.Label(status_row, textvariable=self.status_var,
                                      style="Muted.TLabel")
        self.status_label.pack(side="left", pady=2)
        self.out_dir_label = ttk.Label(status_row, textvariable=self.out_summary_var,
                                       style="Muted.TLabel")
        self.out_dir_label.pack(side="right", pady=2)
        # 进度条: 处理中显示在状态栏右侧(按钮行保持清爽)
        self.progress = ttk.Progressbar(status_row, mode="indeterminate", length=220)

    # ── Advanced Window ───────────────────────────────────────────────
    def _show_advanced(self):
        """打开高级选项弹窗(映射/词典/名单/NER)。"""
        self.adv_window.deiconify()
        self.adv_window.lift()
        self.adv_window.focus_force()

    def _hide_adv(self):
        """关闭高级选项弹窗(隐藏而非销毁, 保留已填内容)。"""
        self.adv_window.withdraw()

    # ── File Browsers ─────────────────────────────────────────────────
    def _on_drop(self, event):
        """拖拽文件到输入框: 取第一个文件填入路径, 文件夹同样支持。"""
        try:
            files = self.root.tk.splitlist(event.data)
        except Exception:
            files = [event.data]
        if files:
            self.input_var.set(files[0])
            self._log(f"已接收拖拽文件: {files[0]}", "ok")

    def _browse_file(self):
        path = filedialog.askopenfilename(
            title="选择要脱敏的文件",
            filetypes=[("支持的文件", "*.docx *.pdf *.txt"), ("Word文档", "*.docx"),
                       ("PDF文件", "*.pdf"), ("文本文件", "*.txt"), ("所有文件", "*.*")])
        if path:
            self.input_var.set(path)

    def _browse_dir(self):
        path = filedialog.askdirectory(title="选择要批量脱敏的文件夹")
        if path:
            self.input_var.set(path)

    def _browse_out(self):
        path = filedialog.askdirectory(title="选择输出目录(脱敏结果将保存到该目录)")
        if path:
            self.out_var.set(path)

    def _browse_map(self):
        path = filedialog.askopenfilename(title="选择伪名映射文件", filetypes=[("JSON", "*.json"), ("所有文件", "*.*")])
        if path:
            self.map_var.set(path)

    def _browse_dict(self):
        path = filedialog.askopenfilename(title="选择姓名词典", filetypes=[("文本文件", "*.txt"), ("所有文件", "*.*")])
        if path:
            self.dict_var.set(path)

    def _open_output_dir(self):
        """Open the directory containing the last output (or input file's directory)."""
        input_path = self.input_var.get()
        if input_path:
            p = Path(input_path)
            target = p if p.is_dir() else p.parent
            os.startfile(str(target))

    def _open_output_file(self):
        """用默认程序打开脱敏输出文件(与输出规则一致: 输出目录或原文件旁)。"""
        inp = self.input_var.get().strip()
        if not inp:
            messagebox.showinfo("打开脱敏文件", "请先选择要脱敏的文件。")
            return
        p = Path(inp)
        suffix = "-脱敏.docx" if p.suffix.lower() in (".docx", ".pdf") else "-脱敏.txt"
        out_dir = self.out_var.get().strip()
        if out_dir:
            cand = Path(out_dir) / (p.stem + suffix)
        else:
            cand = Path(str(p.with_suffix("")) + suffix)
        if cand.exists():
            os.startfile(str(cand))
        else:
            messagebox.showinfo("未找到脱敏文件",
                                f"未找到:\n{cand}\n\n请先完成脱敏，或确认「输出路径」设置。")

    def _show_log(self):
        """打开处理日志弹窗。"""
        self.log_window.deiconify()
        self.log_window.lift()
        self.log_window.focus_force()

    def _hide_log(self):
        """关闭处理日志弹窗(隐藏而非销毁, 保留内容)。"""
        self.log_window.withdraw()

    # ── NER Install ───────────────────────────────────────────────────
    def _install_ner(self):
        """Install PaddlePaddle + PaddleNLP in a background thread."""
        if self.processing:
            return
        self._log("正在安装 NER 引擎 (PaddlePaddle 2.6.2 + PaddleNLP)…", "warn")
        self._log("这可能需要几分钟，请耐心等待…", "info")
        if self.install_ner_btn:
            self.install_ner_btn.configure(state="disabled", text="安装中…")
        self.status_var.set("NER引擎安装中…")
        t = threading.Thread(target=self._worker_install_ner, daemon=True)
        t.start()

    def _worker_install_ner(self):
        try:
            r = subprocess.run(
                [sys.executable, "-m", "pip", "install", "paddlepaddle==2.6.2", "paddlenlp"],
                capture_output=True, text=True, timeout=600,
                cwd=str(TOOL_DIR))
            if r.returncode == 0:
                self.root.after_idle(lambda: self._log("✅ NER引擎安装成功！下次启动自动生效", "ok"))
                self._ner_available = True
                # Refresh NER UI
                self.root.after_idle(self._refresh_ner_ui)
            else:
                self.root.after_idle(lambda: self._log(f"❌ 安装失败:\n{r.stderr[-500:]}", "error"))
        except subprocess.TimeoutExpired:
            self.root.after_idle(lambda: self._log("❌ 安装超时，请检查网络后重试", "error"))
        except Exception as e:
            self.root.after_idle(lambda e=e: self._log(f"❌ 安装异常: {e}", "error"))
        finally:
            self.root.after_idle(self._on_ner_install_done)

    def _refresh_ner_ui(self):
        """Update NER status in advanced panel after install."""
        if self.install_ner_btn:
            self.install_ner_btn.destroy()
            self.install_ner_btn = None
        # Find the NER status label and update it
        for child in self.adv_content.winfo_children():
            if isinstance(child, ttk.Frame):
                for w in child.winfo_children():
                    if isinstance(w, ttk.Label) and "NER" in str(w.cget("text")):
                        w.configure(text="NER 已启用 (智能识别人名/公司/地址)",
                                    foreground=LOG_OK)
                        return

    def _on_ner_install_done(self):
        self.status_var.set("就绪")

    # ── Logging (main-thread-safe) ─────────────────────────────────────
    def _queue_log(self, level, msg):
        """Called from worker thread via root.after_idle. Thread-safe."""
        self._log(msg, level)

    def _log(self, msg, level="info"):
        """Insert a message into the log Text widget. Must be called from main thread."""
        timestamp = datetime.now().strftime("%H:%M:%S")
        self.log_text.configure(state="normal")
        # Different formatting per level
        if level == "ok":
            self.log_text.insert("end", f"[{timestamp}] ✅ {msg}\n", "ok")
        elif level == "warn":
            self.log_text.insert("end", f"[{timestamp}] ⚠️ {msg}\n", "warn")
        elif level == "error":
            self.log_text.insert("end", f"[{timestamp}] ❌ {msg}\n", "error")
        elif level == "stats":
            self.log_text.insert("end", f"[{timestamp}] 📊 {msg}\n", "stats")
        else:
            self.log_text.insert("end", f"[{timestamp}] {msg}\n", "info")
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    # ── UI State Management ───────────────────────────────────────────
    def _notify_error(self, title, msg):
        """错误弹窗+日志(经 after_idle 回主线程, 线程安全)。"""
        self.root.after_idle(lambda: self._log(f"处理出错: {msg}", "error"))
        self.root.after_idle(lambda: messagebox.showerror(title, msg))

    def _set_ui_enabled(self, enabled):
        """Gray out all input widgets during processing."""
        state = "normal" if enabled else "disabled"
        self.start_btn.configure(state=state)
        if enabled:
            self.progress.stop()
            self.progress.pack_forget()
        else:
            self.progress.pack(side="right", padx=8)
            self.progress.start(10)

    # ── Self-Test ─────────────────────────────────────────────────────
    def run_self_test(self):
        if self.processing:
            return
        self._set_ui_enabled(False)
        self._log("运行自测…", "info")
        self.status_var.set("自测中…")
        t = threading.Thread(target=self._worker_self_test, daemon=True)
        t.start()

    def _worker_self_test(self):
        buf = io.StringIO()
        old_stdout = sys.stdout
        old_stderr = sys.stderr
        sys.stdout = buf
        sys.stderr = buf
        exit_code = 1
        try:
            try:
                exit_code = self_test()
            except SystemExit as e:
                exit_code = e.code if e.code is not None else 1
        except Exception as e:
            buf.write(f"\n自测异常: {e}\n")
            exit_code = 1
        finally:
            sys.stdout = old_stdout
            sys.stderr = old_stderr
            output = buf.getvalue()

        if exit_code == 0:
            self.root.after_idle(lambda: self._log("✅ 自测全部通过！", "ok"))
        else:
            self.root.after_idle(lambda: self._log("❌ 自测有失败项", "error"))
        for line in output.split("\n"):
            stripped = line.strip()
            if not stripped:
                continue
            if "PASS" in stripped or "OK" in stripped or "通过" in stripped:
                self.root.after_idle(lambda m=stripped: self._log(m, "ok"))
            elif "FAIL" in stripped or "失败" in stripped or "Error" in stripped:
                self.root.after_idle(lambda m=stripped: self._log(m, "error"))
            else:
                self.root.after_idle(lambda m=stripped: self._log(m, "info"))
        self.root.after_idle(self._on_complete)

    # ── Help (使用须知) ───────────────────────────────────────────────
    def show_help(self):
        """使用须知窗口: 初次使用者指导 + 常见错误排查。"""
        win = tk.Toplevel(self.root)
        win.title("使用须知")
        win.geometry("740x620")
        help_brand = tk.Frame(win, bg=NIGHT_1, height=40)
        help_brand.pack(fill="x")
        help_brand.pack_propagate(False)
        tk.Label(help_brand, text="使用须知", bg=NIGHT_1, fg="#FFFFFF",
                 font=(FONT, 12, "bold")).pack(side="left", padx=14)
        win.minsize(600, 420)
        win.transient(self.root)

        frame = ttk.Frame(win)
        frame.pack(fill="both", expand=True, padx=16, pady=16)
        text = tk.Text(frame, wrap="word", font=("Microsoft YaHei", 11),
                       bg="#FFFFFF", fg="#1E293B", padx=20, pady=14)
        scroll = ttk.Scrollbar(frame, orient="vertical", command=text.yview)
        text.configure(yscrollcommand=scroll.set)
        text.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

        # 段落样式
        text.tag_configure("h1", font=("Microsoft YaHei", 14, "bold"),
                           foreground="#0F172A", spacing1=14, spacing3=6)
        text.tag_configure("h2", font=("Microsoft YaHei", 12, "bold"),
                           foreground=ACCENT_DEEP, spacing1=12, spacing3=3)
        text.tag_configure("body", spacing1=2, spacing3=2)
        text.tag_configure("err", foreground="#DC2626")
        text.tag_configure("tip", foreground=INK_2)
        text.tag_configure("ok", foreground=LOG_OK)

        content = [
            ("h1", "一、基本使用流程\n"),
            ("body", "1. 点击「选文件」（单个）或「选文件夹」（批量），也可将文件直接拖入窗口\n"),
            ("body", "2. 按需勾选模式与选项（伪名化 / 掩码、金额、地址等）\n"),
            ("body", "3. 点击「开始脱敏」→ 输出「原名-脱敏.docx」，原件不会被覆盖\n"),
            ("body", "4. 需要可逆还原时，勾选「伪名化」并指定「伪名映射」文件\n"),
            ("h1", "二、常见错误与解决\n"),
            ("err", "▸ 提示「文件实际是 Word 97-2003 (.doc) 格式」\n"),
            ("body", "  原因：旧版 .doc 文件只改了扩展名，并非真正的 .docx。\n"
                     "  解决：用 Word/WPS 打开后「另存为」真正的 .docx 再重试。\n"),
            ("err", "▸ 提示「文件不是有效的 docx」\n"),
            ("body", "  原因：文件损坏、非文档文件，或扩展名与真实格式不符。\n"
                     "  解决：确认文件来源，用 Word/WPS 重新保存后重试。\n"),
            ("err", "▸ 提示「文件不存在」\n"),
            ("body", "  原因：文件被移动/删除，或路径输入有误。解决：重新选择文件。\n"),
            ("err", "▸ 扫描件 PDF 脱敏后没有内容\n"),
            ("body", "  原因：扫描件是图片，工具无法直接读取文字。\n"
                     "  解决：先用 OCR 工具（/ocr）将扫描件转为文本再脱敏。\n"),
            ("err", "▸ 正文里的人名没有被替换\n"),
            ("body", "  原因：人名识别默认依赖「原告/被告」等标签，正文中的人名无标签。\n"
                     "  解决：在「高级选项 → 指定脱敏名单」直接输入姓名（每行一个），"
                     "或在「姓名词典」文件中列出，均可强制全文替换。\n"),
            ("err", "▸ 还原时报「映射文件为空或无有效映射」\n"),
            ("body", "  原因：未指定脱敏时使用的映射文件，或文件被移动。\n"
                     "  解决：在「高级选项 → 伪名映射」中选择脱敏时生成的 .json 文件。\n"),
            ("err", "▸ 掩码模式脱敏后无法还原\n"),
            ("body", "  原因：掩码（张** / 138****）已丢失信息，不可逆。\n"
                     "  解决：需要可逆还原时必须使用「伪名化」模式。\n"),
            ("err", "▸ 金额 / 地址 / 电话未被脱敏\n"),
            ("body", "  原因：对应增强选项未勾选。解决：勾选「金额脱敏 / 地址强模式」后重试"
                     "（地址强模式可能误报，正式文书建议人工复核）。\n"),
            ("err", "▸ NER 引擎未安装\n"),
            ("body", "  原因：NER 为可选增强功能。解决：在高级选项点击「一键安装」，"
                     "或继续使用正则模式（核心脱敏不受影响）。\n"),
            ("h1", "三、还原（反脱敏）说明\n"),
            ("body", "1. 仅「伪名化」产物可还原；掩码不可逆\n"),
            ("body", "2. 需指定脱敏时生成的伪名映射 .json\n"),
            ("body", "3. 点击「还原脱敏」→ 输出「原名-还原.docx」\n"),
            ("h1", "四、安全说明\n"),
            ("ok", "✓ 全程本地处理，零外传，可断网作业\n"),
            ("ok", "✓ 输出文件不覆盖原件，命名「原名-脱敏」/「原名-还原」\n"),
            ("tip", "⚠ 伪名映射文件含「原名↔伪名」对照，请妥善保管；\n"
                    "  外部传输脱敏文件前，建议先压缩加密。\n"),
        ]
        for tag, body in content:
            text.insert("end", body, tag)
        text.configure(state="disabled")

    # ── Deredaction (反脱敏还原) ──────────────────────────────────────
    def start_deredact(self):
        """反脱敏: 用映射文件将伪名还原为原名(仅伪名化产物可还原, 掩码不可逆)。"""
        if self.processing:
            return
        input_path = self.input_var.get().strip()
        if not input_path:
            messagebox.showwarning("缺少输入", "请先选择要还原的文件或文件夹。")
            return
        if not Path(input_path).exists():
            messagebox.showerror("路径不存在", f"找不到:\n{input_path}")
            return
        map_path = self.map_var.get().strip()
        if not map_path:
            messagebox.showwarning(
                "缺少映射文件",
                "还原需要脱敏时生成的伪名映射文件(.json)。\n"
                "请在「高级选项 → 伪名映射」中指定同一份映射文件后重试。")
            return

        self.processing = True
        self._set_ui_enabled(False)
        self.log_text.configure(state="normal")
        self.log_text.delete("1.0", "end")
        self.log_text.configure(state="disabled")
        self._log(f"开始还原: {input_path}", "info")
        self._log("─" * 50, "info")
        self.status_var.set("还原中…")
        self._start_time = time.time()

        t = threading.Thread(target=self._worker_deredact, daemon=True)
        t.start()

    def _worker_deredact(self):
        """反脱敏 worker: 构造 deredact 参数并复用 _process_one 的反脱敏分支。"""
        try:
            map_path = self.map_var.get().strip()
            args = SimpleNamespace(out=None, out_dir=self.out_var.get().strip() or None,
                                   map=map_path, deredact=True)

            old_stdout = sys.stdout
            old_stderr = sys.stderr
            capture = ThreadSafeStringIO(self.root, self._queue_log)
            sys.stdout = capture
            sys.stderr = capture

            try:
                input_path = Path(self.input_var.get().strip())
                if input_path.is_dir():
                    files = sorted(p for p in input_path.iterdir()
                                   if p.suffix.lower() in (".docx", ".pdf", ".txt"))
                    if not files:
                        self.root.after_idle(lambda: self._log(
                            f"目录内无 docx/pdf/txt 文件: {input_path}", "warn"))
                        return
                    for f in files:
                        try:
                            _process_one(str(f), args, None, None)
                        except Exception as e:
                            self._notify_error(f"还原出错 — {f.name}", str(e))
                else:
                    try:
                        _process_one(str(input_path), args, None, None)
                    except Exception as e:
                        self._notify_error("还原出错", str(e))

                capture.flush()
            except Exception as e:
                self.root.after_idle(lambda m=str(e): self._log(f"处理出错: {m}", "error"))
                import traceback
                tb = traceback.format_exc()
                for line in tb.split("\n"):
                    if line.strip():
                        self.root.after_idle(lambda m=line: self._log(m, "error"))
            finally:
                sys.stdout = old_stdout
                sys.stderr = old_stderr
        except Exception as e:
            self._notify_error("严重错误", str(e))
        finally:
            self.root.after_idle(self._on_complete)

    # ── Main Redaction ────────────────────────────────────────────────
    def start_redact(self):
        """Validate inputs, disable UI, launch worker thread."""
        if self.processing:
            return
        input_path = self.input_var.get().strip()
        if not input_path:
            messagebox.showwarning("缺少输入", "请先选择要脱敏的文件或文件夹。")
            return
        if not Path(input_path).exists():
            messagebox.showerror("路径不存在", f"找不到:\n{input_path}")
            return
        if (Path(input_path).is_dir() or Path(input_path).suffix.lower() == '.docx') and not messagebox.askyesno(
                '文字脱敏范围', '将处理可提取文字。图片、印章、嵌入附件、文档属性和外链地址不会自动清理。\n\n生成后请检查处理提示并独立复核这些内容，再对外发送。继续处理？', parent=self.root):
            return

        # 主线程读取「指定脱敏名单」(Text 组件不能跨线程访问;
        # 窗口若异常关闭则按未填写处理, 避免 invalid command name)
        try:
            self._inline_names = [ln.strip() for ln in
                                  self.names_text.get("1.0", "end").splitlines()
                                  if len(ln.strip()) >= 2]
        except tk.TclError:
            self._inline_names = []

        self.processing = True
        self._set_ui_enabled(False)
        self.log_text.configure(state="normal")
        self.log_text.delete("1.0", "end")
        self.log_text.configure(state="disabled")
        self._log(f"开始脱敏: {input_path}", "info")
        self._log("─" * 50, "info")
        self.status_var.set("脱敏中…")
        self._start_time = time.time()

        t = threading.Thread(target=self._worker, daemon=True)
        t.start()

    def _worker(self):
        """Main processing worker. Runs in background thread."""
        try:
            # 1. Load config
            cfg_path = str(TOOL_DIR / "config.yaml")
            cfg = load_config(cfg_path)
            cfg["mode"] = self.mode_var.get()
            cfg["enable_ner"] = self.ner_var.get()   # 界面开关覆盖配置文件(auto)
            if self.ner_var.get():
                self._log("NER智能识别已启用(首次加载模型约15秒)…", "info")
            if self.addr_var.get():
                cfg["enable_addr"] = True
            if self.amount_var.get():
                cfg["enable_amount"] = True

            # 2. Build PseudonymMap
            map_path = self.map_var.get().strip() or None
            pmap = PseudonymMap(map_path, cfg.get("custom_pseudonyms", {}))

            # 3. Build fake argparse Namespace
            dict_path = self.dict_var.get().strip() or None
            # 指定脱敏名单(内联): 主线程已缓存到 _inline_names, 与姓名词典文件合并后以 list 传入 redact_dict
            inline_names = list(getattr(self, "_inline_names", []) or [])
            if inline_names:
                names_list = list(inline_names)
                if dict_path and Path(dict_path).is_file():
                    names_list = ([ln.strip() for ln in Path(dict_path).read_text(encoding="utf-8").splitlines()
                                   if len(ln.strip()) >= 2] + inline_names)
                dict_path = names_list
            args = SimpleNamespace(
                out=None,
                out_dir=self.out_var.get().strip() or None,   # 指定输出目录(留空=原文件旁)
                check=self.check_var.get(),
                report=("_auto" if self.report_var.get() else None),
                dict=dict_path,
                # Unused by _process_one but kept for completeness
                mode=cfg["mode"], config=str(cfg_path),
                map=map_path, amount=self.amount_var.get(),
                addr=self.addr_var.get(), test=False,
            )

            # 4. Capture stdout
            old_stdout = sys.stdout
            old_stderr = sys.stderr
            capture = ThreadSafeStringIO(self.root, self._queue_log)
            sys.stdout = capture
            sys.stderr = capture

            try:
                input_path = Path(self.input_var.get().strip())
                if input_path.is_dir():
                    files = sorted(p for p in input_path.iterdir()
                                   if p.suffix.lower() in (".docx", ".pdf", ".txt"))
                    if not files:
                        self.root.after_idle(lambda: self._log(
                            f"目录内无 docx/pdf/txt 文件: {input_path}", "warn"))
                        return
                    self.root.after_idle(lambda: self._log(
                        f"批量模式: {len(files)} 个文件，共用同一伪名映射", "info"))
                    for i, f in enumerate(files):
                        self.root.after_idle(lambda cur=i+1, tot=len(files):
                                             self._update_progress_text(cur, tot))
                        try:
                            _process_one(str(f), args, cfg, pmap)
                        except Exception as e:
                            # 单文件失败: 弹窗(带文件名), 批量模式继续处理其余文件
                            self._notify_error(f"处理出错 — {f.name}", str(e))
                else:
                    try:
                        _process_one(str(input_path), args, cfg, pmap)
                    except Exception as e:
                        self._notify_error("处理出错", str(e))

                capture.flush()
            except Exception as e:
                self.root.after_idle(lambda m=str(e): self._log(f"处理出错: {m}", "error"))
                import traceback
                tb = traceback.format_exc()
                for line in tb.split("\n"):
                    if line.strip():
                        self.root.after_idle(lambda m=line: self._log(m, "error"))
            finally:
                sys.stdout = old_stdout
                sys.stderr = old_stderr
                if pmap.path:
                    pmap.save()
        except Exception as e:
            self._notify_error("严重错误", str(e))
        finally:
            self.root.after_idle(self._on_complete)

    def _update_progress_text(self, current, total):
        self.status_var.set(f"脱敏中… ({current}/{total})")

    # ── Status Summary ─────────────────────────────────────────────────
    def _refresh_status_summary(self):
        """状态栏摘要: 当前模式+已启用选项(处理中/完成提示期间不覆盖)。"""
        if getattr(self, "processing", False):
            return
        mode = "伪名化" if self.mode_var.get() == "pseudonym" else "掩码"
        opts = []
        if self.amount_var.get():
            opts.append("金额")
        if self.addr_var.get():
            opts.append("地址强")
        if self.check_var.get():
            opts.append("防漏")
        if self.report_var.get():
            opts.append("报告")
        self.status_var.set(f"{mode} · {'、'.join(opts) if opts else '基础规则'}")

    def _update_out_summary(self):
        v = self.out_var.get().strip()
        self.out_summary_var.set(f"输出到: {v}" if v else "")

    # ── Completion ────────────────────────────────────────────────────
    def _on_complete(self):
        """Re-enable UI. Runs on main thread."""
        self.processing = False
        self._set_ui_enabled(True)
        elapsed = time.time() - getattr(self, "_start_time", time.time())
        self._log("─" * 50, "info")
        self._log(f"处理完成，耗时 {elapsed:.1f} 秒", "ok")
        self.status_var.set(f"✅ 脱敏完成  |  耗时: {elapsed:.1f}秒")

    # ── Run ───────────────────────────────────────────────────────────
    def run(self):
        self.root.mainloop()


# ╔══════════════════════════════════════════════════════════════════════╗
# ║                    Entry Point                                      ║
# ╚══════════════════════════════════════════════════════════════════════╝

if __name__ == "__main__":
    app = RedactGUI()
    app.run()
