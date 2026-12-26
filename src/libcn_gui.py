# -*- coding: utf-8 -*-
"""
LibCN 库译 —— customtkinter 浅色界面（以 Steam 为主，同时支持 Epic）

运行：python src/libcn_gui.py
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

# 守护模式入口放在最前面：不加载 Tk / customtkinter，后台进程保持很低的资源占用
if '--guard-daemon' in sys.argv or '--guard-once' in sys.argv:
    import libcn_guard
    sys.exit(libcn_guard.cli())

# 更新助手入口：同样不加载界面，等旧程序退出后替换文件并重启
if '--apply-update' in sys.argv:
    import libcn_update
    sys.exit(libcn_update.apply_update_cli())

import threading
import time
import tkinter as tk
import webbrowser
from tkinter import ttk, messagebox, filedialog

import customtkinter as ctk

import libcn_core as core
import libcn_guard
import libcn_update as upd
import steam_store

APP_TITLE = 'LibCN 库译'
APP_SUBTITLE = '把 Steam / Epic 游戏库里的英文名换成中文'
AUTHOR = '可乐'
AUTHOR_QQ = '22256514'
REPO_URL = 'https://github.com/kelecc/LibCN'
STORE_LABELS = {'epic': 'Epic', 'steam': 'Steam'}

ctk.set_appearance_mode('light')

# ============================================================ 浅色配色（白卡片 + 蓝色主色）
FONT = 'Microsoft YaHei UI'
C = {
    'bg': '#f4f6fa',          # 窗口底色（很浅的灰，让白卡片有层次）
    'surface': '#ffffff',     # 卡片背景
    'surface2': '#f1f3f5',    # 浅灰控件底色
    'border': '#e6e9ef',      # 卡片/控件边框
    'text': '#212529',        # 主文字
    'text2': '#6c757d',       # 次要文字
    'text3': '#adb5bd',       # 占位/弱化文字
    'accent': '#4dabf7',      # 主色
    'accent2': '#339af0',     # 主色悬停
    'success': '#40c057',
    'warning': '#fab005',
    'danger': '#fa5252',
    'num_zh': '#2f9e44',      # 已汉化数字
    'num_mixed': '#e8590c',   # 中英混写数字
    'num_en': '#e03131',      # 纯英文数字
    'tag_zh': '#ebfbee',      # 已汉化行底色
    'tag_mixed': '#fff9db',   # 混写行底色
    'tag_en': '#fff5f5',      # 英文行底色
    'sel': '#d0ebff',         # 选中行
    'ghost_hover': '#e9ecef', # 次要按钮悬停
}

STATUS_LABEL = {'zh': '已汉化', 'mixed': '中英混写', 'en': '纯英文'}
KIND_LABEL = core.KIND_LABEL

# 两套界面尺寸：窗口较大用 normal，窗口较小时自动切到 compact，
# 这样即使不最大化，底部按钮和工具栏也不会被挤出窗口。
LAYOUTS = {
    'normal': {
        'pad_x': 48,
        'header_pad': (48, 24, 48, 14),
        'stats_pad': (48, 0, 48, 22),
        'toolbar_pad': (48, 0, 48, 14),
        'table_pad': (48, 0, 48, 16),
        'edit_frame_pad': (48, 0, 48, 16),
        'edit_card_pad': (28, 18),
        'bottom_pad': (48, 0, 48, 22),
        'stat_card_pad': (24, 14),
        'title_font': 28, 'subtitle_font': 13, 'stat_num_font': 40,
        'stat_label_font': 11, 'base_font': 11,
        'button_font': 11, 'primary_font': 12,
        'ghost_height': 36, 'primary_height': 38,
        'row_height': 40, 'head_font': 11, 'head_pad': (0, 10),
        'search_width': 260, 'combo_width': 124, 'prog_len': 220,
        'col_status': 110, 'col_kind': 100,
    },
    'compact': {
        'pad_x': 28,
        'header_pad': (28, 16, 28, 8),
        'stats_pad': (28, 0, 28, 12),
        'toolbar_pad': (28, 0, 28, 10),
        'table_pad': (28, 0, 28, 10),
        'edit_frame_pad': (28, 0, 28, 10),
        'edit_card_pad': (18, 12),
        'bottom_pad': (28, 0, 28, 14),
        'stat_card_pad': (14, 9),
        'title_font': 20, 'subtitle_font': 10, 'stat_num_font': 26,
        'stat_label_font': 9, 'base_font': 10,
        'button_font': 10, 'primary_font': 10,
        'ghost_height': 30, 'primary_height': 32,
        'row_height': 32, 'head_font': 10, 'head_pad': (0, 6),
        'search_width': 170, 'combo_width': 102, 'prog_len': 140,
        'col_status': 84, 'col_kind': 72,
    },
}


class App:
    def __init__(self, root):
        self.root = root
        self.root.title(APP_TITLE)
        self.root.configure(fg_color=C['bg'])

        self.rows = []
        self.filtered = []
        self.sort_key = 'status'
        self.sort_desc = False
        self.busy = False
        self.mode = 'normal'
        self._wrap_width = 0
        self._ghost_btns = []
        self._primary_btns = []
        self._stat_nums = []
        self._stat_labels = []
        self._syncing_names = False
        self._checking_update = False
        self._updating = False
        self._keep_msg = None
        self.store = 'steam'   # 当前平台：默认 Steam，可切换到 epic

        self._init_fonts()
        self._init_geometry()
        self._style()
        self._build()
        self._apply_mode(self.mode)
        self.root.bind('<Configure>', self._on_resize)
        self.refresh()
        # 保持开机自启项 / 后台守护进程与设置一致
        try:
            libcn_guard.ensure_running()
        except Exception:
            pass
        # 启动后处理上次自动更新的结果，并清理临时文件
        self.root.after(1500, self._after_startup_update)
        # 启动 3 秒后在后台自动检查更新 / 同步在线词表（不阻塞界面）
        self.root.after(3000, self._auto_online)
        self.root.bind('<F5>', lambda _e: self.refresh())

    # ============================================================ 字体
    def _init_fonts(self):
        self.fonts = {
            'title': ctk.CTkFont(family=FONT, size=28, weight='bold'),
            'subtitle': ctk.CTkFont(family=FONT, size=13),
            'stat_num': ctk.CTkFont(family=FONT, size=40, weight='bold'),
            'stat_label': ctk.CTkFont(family=FONT, size=11),
            'base': ctk.CTkFont(family=FONT, size=11),
            'button': ctk.CTkFont(family=FONT, size=11),
            'primary': ctk.CTkFont(family=FONT, size=12, weight='bold'),
        }

    @staticmethod
    def _h(size):
        """按字号估算标签高度，避免大号文字被裁掉"""
        return int(size * 1.45) + 6

    # ============================================================ 窗口尺寸自适应
    def _scale(self):
        """customtkinter 会开启高 DPI 感知，窗口尺寸需按缩放比例换算回逻辑像素"""
        try:
            return self.root._get_window_scaling() or 1.0
        except Exception:
            return 1.0

    def _init_geometry(self):
        """按屏幕大小选一个合适的初始窗口，并允许缩小到最小尺寸"""
        scale = self._scale()
        sw = self.root.winfo_screenwidth() / scale
        sh = self.root.winfo_screenheight() / scale
        # 小屏幕（如 1366x768）自动缩小初始窗口，避免一开始就超出屏幕
        w = min(1400, max(860, sw - 120))
        h = min(900, max(560, sh - 120))
        x = max(0, (sw - w) // 2)
        y = max(0, (sh - h) // 3)
        self.root.geometry(f'{int(w)}x{int(h)}+{int(x)}+{int(y)}')
        self.root.minsize(860, 560)
        self.mode = self._pick_mode(w, h)

    @staticmethod
    def _pick_mode(width, height):
        if width >= 1200 and height >= 720:
            return 'normal'
        return 'compact'

    def _on_resize(self, event):
        if event.widget is not self.root:
            return
        scale = self._scale()
        mode = self._pick_mode(event.width / scale, event.height / scale)
        if mode != self.mode:
            self.mode = mode
            self._apply_mode(mode)
        # 原名标签过长时自动换行，避免把编辑区撑宽
        pad_x = LAYOUTS[self.mode]['pad_x']
        wrap = max(200, event.width - 2 * pad_x - 220)
        if wrap != self._wrap_width:
            self._wrap_width = wrap
            self.lbl_origin.configure(wraplength=wrap)

    def _apply_mode(self, mode):
        cfg = LAYOUTS[mode]
        f = self.fonts

        # 字体大小（CTkFont 改字号后，引用它的控件会自动跟着变）
        f['title'].configure(size=cfg['title_font'])
        f['subtitle'].configure(size=cfg['subtitle_font'])
        f['stat_num'].configure(size=cfg['stat_num_font'])
        f['stat_label'].configure(size=cfg['stat_label_font'])
        f['base'].configure(size=cfg['base_font'])
        f['button'].configure(size=cfg['button_font'])
        f['primary'].configure(size=cfg['primary_font'])

        # 标签高度跟着字号变
        self.lbl_title.configure(height=self._h(cfg['title_font']))
        self.lbl_sub.configure(height=self._h(cfg['subtitle_font']))
        self.msg.configure(height=self._h(cfg['base_font']))
        for lbl in self._stat_nums:
            lbl.configure(height=self._h(cfg['stat_num_font']))
        for lbl in self._stat_labels:
            lbl.configure(height=self._h(cfg['stat_label_font']))

        # 各区域外边距
        for frame, key in ((self.header, 'header_pad'),
                           (self.stats, 'stats_pad'),
                           (self.toolbar, 'toolbar_pad'),
                           (self.table_frame, 'table_pad'),
                           (self.edit_frame, 'edit_frame_pad'),
                           (self.bottom, 'bottom_pad')):
            left, top, right, bottom = cfg[key]
            frame.pack_configure(padx=(left, right), pady=(top, bottom))
        self.footer.pack_configure(
            padx=(cfg['pad_x'], cfg['pad_x']),
            pady=(0, 10 if mode == 'normal' else 6))

        # 卡片内边距
        cx, cy = cfg['edit_card_pad']
        self.edit_inner.pack_configure(padx=cx, pady=cy)
        sx, sy = cfg['stat_card_pad']
        for num in self._stat_nums:
            num.grid_configure(padx=sx, pady=(max(4, sy - 2), 0))
        for lbl in self._stat_labels:
            lbl.grid_configure(padx=sx, pady=(0, sy))

        # 控件尺寸
        self.search_entry.configure(width=cfg['search_width'],
                                    height=cfg['ghost_height'])
        self.cb_status.configure(width=cfg['combo_width'],
                                 height=cfg['ghost_height'])
        self.cb_kind.configure(width=cfg['combo_width'],
                               height=cfg['ghost_height'])
        self.prog.configure(width=cfg['prog_len'])
        for b in self._ghost_btns:
            b.configure(height=cfg['ghost_height'])
        for b in self._primary_btns:
            b.configure(height=cfg['primary_height'])

        # 表格：行高 + 字号 + 列宽
        st = self.style
        st.configure('LibCN.Treeview', rowheight=cfg['row_height'],
                     font=(FONT, cfg['base_font']))
        st.configure('LibCN.Treeview.Heading',
                     font=(FONT, cfg['head_font'], 'bold'),
                     padding=cfg['head_pad'])
        self.tree.column('status', width=cfg['col_status'])
        self.tree.column('kind', width=cfg['col_kind'])
        self.lbl_origin.configure(font=(FONT, cfg['base_font']))

        # 窗口尺寸变化时，原名标签的可用宽度也跟着变
        if self._wrap_width == 0:
            self._wrap_width = max(
                200, self.root.winfo_width() - 2 * cfg['pad_x'] - 220)
        self.lbl_origin.configure(wraplength=self._wrap_width)

    # ============================================================ 表格样式（ttk Treeview）
    def _style(self):
        st = ttk.Style()
        self.style = st
        try:
            st.theme_use('clam')
        except Exception:
            pass

        st.configure('LibCN.Treeview',
                     background=C['surface'],
                     fieldbackground=C['surface'],
                     foreground=C['text'],
                     rowheight=40, borderwidth=0, relief='flat')
        st.map('LibCN.Treeview',
               background=[('selected', C['sel'])],
               foreground=[('selected', C['text'])])
        st.configure('LibCN.Treeview.Heading',
                     background=C['surface2'],
                     foreground=C['text2'],
                     font=(FONT, 11, 'bold'),
                     relief='flat', borderwidth=0, padding=(0, 10))
        st.map('LibCN.Treeview.Heading',
               background=[('active', C['border'])])

    # ============================================================ 按钮工厂
    def _ghost_btn(self, parent, text, command, register=True):
        b = ctk.CTkButton(
            parent, text=text, command=command,
            fg_color='transparent', hover_color=C['ghost_hover'],
            text_color=C['text2'], border_width=1,
            border_color=C['border'], border_spacing=6,
            corner_radius=10, height=36, width=100,
            font=self.fonts['button'])
        if register:
            self._ghost_btns.append(b)
        return b

    def _primary_btn(self, parent, text, command, register=True):
        b = ctk.CTkButton(
            parent, text=text, command=command,
            fg_color=C['accent'], hover_color=C['accent2'],
            text_color='#ffffff', border_width=0,
            corner_radius=10, height=38, width=110,
            font=self.fonts['primary'])
        if register:
            self._primary_btns.append(b)
        return b

    # ============================================================ 布局
    def _build(self):
        # ---------- 顶部标题区 ----------
        self.header = ctk.CTkFrame(self.root, fg_color='transparent')
        self.header.pack(fill='x')
        self.header.columnconfigure(0, weight=1)

        # 左侧：标题 + 副标题
        head_left = ctk.CTkFrame(self.header, fg_color='transparent')
        head_left.grid(row=0, column=0, sticky='w')
        self.lbl_title = ctk.CTkLabel(
            head_left, text=APP_TITLE, font=self.fonts['title'],
            text_color=C['text'], anchor='w')
        self.lbl_title.pack(anchor='w')
        self.lbl_sub = ctk.CTkLabel(
            head_left, text=APP_SUBTITLE,
            font=self.fonts['subtitle'], text_color=C['text2'], anchor='w')
        self.lbl_sub.pack(anchor='w', pady=(2, 0))

        # 右侧：平台切换 + 版本号 + 同步词表 / 检查更新
        head_right = ctk.CTkFrame(self.header, fg_color='transparent')
        head_right.grid(row=0, column=1, sticky='ne')
        self.store_var = tk.StringVar(value='Steam')
        self.store_switch = ctk.CTkSegmentedButton(
            head_right, values=['Steam', 'Epic'], variable=self.store_var,
            command=self.on_store_change, width=136, height=30,
            corner_radius=10, border_width=2,
            fg_color=C['border'], selected_color=C['accent'],
            selected_hover_color=C['accent2'],
            unselected_color=C['surface'],
            unselected_hover_color=C['ghost_hover'],
            text_color=C['text'], font=self.fonts['button'])
        self.store_switch.pack(side='left', padx=(0, 10))
        self.lbl_ver = ctk.CTkLabel(
            head_right, text='v' + upd.APP_VERSION,
            font=self.fonts['subtitle'], text_color=C['text3'])
        self.lbl_ver.pack(side='left', padx=(0, 4))
        self._ghost_btn(head_right, '同步词表',
                        self.on_sync_names).pack(side='left')
        self._ghost_btn(head_right, '检查更新',
                        self.on_check_update).pack(side='left', padx=(8, 0))
        self._ghost_btn(head_right, '设置',
                        self.open_settings).pack(side='left', padx=(8, 0))

        # ---------- 统计卡片 ----------
        self.stats = ctk.CTkFrame(self.root, fg_color='transparent')
        self.stats.pack(fill='x')

        self.stat_cards = {}
        stat_items = [
            ('total', '库内条目', C['text']),
            ('zh', '已汉化', C['num_zh']),
            ('mixed', '中英混写', C['num_mixed']),
            ('en', '纯英文', C['num_en']),
        ]
        for i, (key, label, color) in enumerate(stat_items):
            # 四张卡片等宽排列，窗口缩小时一起收窄
            self.stats.columnconfigure(i, weight=1, uniform='stat')
            card = ctk.CTkFrame(
                self.stats, fg_color=C['surface'], corner_radius=14,
                border_width=1, border_color=C['border'])
            card.grid(row=0, column=i, sticky='nsew',
                      padx=(0, 16 if i < len(stat_items) - 1 else 0))

            v = tk.StringVar(value='-')
            self.stat_cards[key] = v
            num = ctk.CTkLabel(card, textvariable=v,
                               font=self.fonts['stat_num'],
                               text_color=color, anchor='w')
            num.grid(row=0, column=0, sticky='w')
            lbl = ctk.CTkLabel(card, text=label,
                               font=self.fonts['stat_label'],
                               text_color=C['text2'], anchor='w')
            lbl.grid(row=1, column=0, sticky='w')
            self._stat_nums.append(num)
            self._stat_labels.append(lbl)

        # ---------- 工具栏 ----------
        self.toolbar = ctk.CTkFrame(self.root, fg_color='transparent')
        self.toolbar.pack(fill='x')

        # 搜索框不用 textvariable：CTkEntry 在绑定变量时不会显示占位提示，
        # 改为按键松开时直接读取输入框内容过滤
        self.search_entry = ctk.CTkEntry(
            self.toolbar,
            placeholder_text='搜索游戏名 / 中文名',
            placeholder_text_color=C['text3'],
            fg_color=C['surface'], border_color=C['border'],
            border_width=1, corner_radius=10, width=260, height=36,
            text_color=C['text'], font=self.fonts['base'])
        self.search_entry.grid(row=0, column=0, sticky='we', padx=(0, 12))
        self.search_entry.bind('<KeyRelease>',
                               lambda _e: self.apply_filter())

        # 筛选下拉框
        ttk.Style()  # 保持 ttk 可用（表格）
        lbl_status = ctk.CTkLabel(self.toolbar, text='状态',
                                  font=self.fonts['base'],
                                  text_color=C['text2'])
        lbl_status.grid(row=0, column=1, sticky='w', padx=(0, 8))
        self.flt = tk.StringVar(value='全部')
        self.cb_status = ctk.CTkOptionMenu(
            self.toolbar, variable=self.flt,
            values=['全部', '未汉化', '纯英文', '中英混写', '已汉化'],
            width=124, height=36, corner_radius=10,
            fg_color=C['surface2'],
            button_color=C['surface2'], button_hover_color=C['border'],
            text_color=C['text'], dropdown_fg_color=C['surface'],
            dropdown_hover_color=C['sel'], dropdown_text_color=C['text'],
            font=self.fonts['base'], dropdown_font=self.fonts['base'],
            command=lambda _v: self.apply_filter())
        self.cb_status.grid(row=0, column=2, sticky='w', padx=(0, 14))

        lbl_kind = ctk.CTkLabel(self.toolbar, text='类型',
                                font=self.fonts['base'],
                                text_color=C['text2'])
        lbl_kind.grid(row=0, column=3, sticky='w', padx=(0, 8))
        self.kf = tk.StringVar(value='全部类型')
        self.cb_kind = ctk.CTkOptionMenu(
            self.toolbar, variable=self.kf,
            values=['全部类型', '游戏', 'DLC', '附加内容', '引擎'],
            width=124, height=36, corner_radius=10,
            fg_color=C['surface2'],
            button_color=C['surface2'], button_hover_color=C['border'],
            text_color=C['text'], dropdown_fg_color=C['surface'],
            dropdown_hover_color=C['sel'], dropdown_text_color=C['text'],
            font=self.fonts['base'], dropdown_font=self.fonts['base'],
            command=lambda _v: self.apply_filter())
        self.cb_kind.grid(row=0, column=4, sticky='w', padx=(0, 14))

        self.count = ctk.CTkLabel(self.toolbar, text='',
                                  font=self.fonts['base'],
                                  text_color=C['text2'])
        self.count.grid(row=0, column=5, sticky='w', padx=(0, 12))

        # 右侧按钮
        btn_export = self._ghost_btn(self.toolbar, '导出清单',
                                     self.export_list)
        btn_export.grid(row=0, column=6, padx=(0, 8))
        btn_refresh = self._ghost_btn(self.toolbar, '刷新数据', self.refresh)
        btn_refresh.grid(row=0, column=7)

        self.toolbar.columnconfigure(0, weight=1)

        # ---------- 表格区 ----------
        self.table_frame = ctk.CTkFrame(
            self.root, fg_color=C['surface'], corner_radius=14,
            border_width=1, border_color=C['border'])
        self.table_frame.pack(fill='both', expand=True)

        cols = ('status', 'kind', 'title', 'zh')
        # height 设小一点，让表格只占“请求高度”，剩余空间由 expand 填满，
        # 窗口变矮时先压缩表格，不会把下面的按钮挤出去。
        self.tree = ttk.Treeview(self.table_frame, columns=cols,
                                 show='headings', selectmode='browse',
                                 height=2, style='LibCN.Treeview')
        for c, text, w, anchor, stretch, minw in (
                ('status', '状态', 110, 'center', False, 60),
                ('kind', '类型', 100, 'center', False, 60),
                ('title', '当前名称', 480, 'w', True, 120),
                ('zh', '中文名', 380, 'w', True, 120)):
            self.tree.heading(c, text=text,
                              command=lambda cc=c: self.sort_by(cc))
            self.tree.column(c, width=w, anchor=anchor, minwidth=minw,
                             stretch=stretch)
        self.tree.tag_configure('zh', background=C['tag_zh'])
        self.tree.tag_configure('mixed', background=C['tag_mixed'])
        self.tree.tag_configure('en', background=C['tag_en'])

        vs = ctk.CTkScrollbar(
            self.table_frame, orientation='vertical',
            command=self.tree.yview, width=14,
            fg_color='transparent', button_color='#ced4da',
            button_hover_color='#adb5bd')
        self.tree.configure(yscrollcommand=vs.set)
        self.tree.pack(side='left', fill='both', expand=True,
                       padx=(12, 4), pady=12)
        vs.pack(side='right', fill='y', padx=(0, 8), pady=12)

        self.tree.bind('<Double-1>', lambda e: self.edit_selected())
        self.tree.bind('<Return>', lambda e: self.edit_selected())
        self.tree.bind('<<TreeviewSelect>>', lambda e: self.on_select())

        # ---------- 编辑区 ----------
        self.edit_frame = ctk.CTkFrame(self.root, fg_color='transparent')
        self.edit_frame.pack(fill='x')

        self.edit_card = ctk.CTkFrame(
            self.edit_frame, fg_color=C['surface'], corner_radius=14,
            border_width=1, border_color=C['border'])
        self.edit_card.pack(fill='x')
        self.edit_inner = ctk.CTkFrame(self.edit_card, fg_color='transparent')
        self.edit_inner.pack(fill='x', padx=28, pady=18)

        # 原名行
        self.edit_inner.columnconfigure(1, weight=1)
        lbl_origin_tag = ctk.CTkLabel(self.edit_inner, text='原名',
                                      font=self.fonts['base'],
                                      text_color=C['text2'])
        lbl_origin_tag.grid(row=0, column=0, sticky='nw')
        # 原名可能很长，用 tk.Label 让它按宽度自动换行、自动增高
        self.lbl_origin = tk.Label(
            self.edit_inner, text='（在上方选中一条）', anchor='w',
            justify='left', bg=C['surface'], fg=C['text'],
            font=(FONT, 11))
        self.lbl_origin.grid(row=0, column=1, columnspan=3, sticky='w',
                             padx=(12, 0))

        # 中文名行
        lbl_zh = ctk.CTkLabel(self.edit_inner, text='中文名',
                              font=self.fonts['base'],
                              text_color=C['text2'])
        lbl_zh.grid(row=1, column=0, sticky='w', pady=(10, 0))
        self.zh = tk.StringVar()
        self.ent = ctk.CTkEntry(
            self.edit_inner, textvariable=self.zh,
            fg_color=C['surface'], border_color=C['border'],
            border_width=1, corner_radius=10, height=36,
            text_color=C['text'], font=self.fonts['base'])
        self.ent.grid(row=1, column=1, sticky='we', padx=(12, 12),
                      pady=(10, 0))
        self.ent.bind('<Return>', lambda e: self.save_one())

        btn_save = self._primary_btn(self.edit_inner, '保存', self.save_one)
        btn_save.grid(row=1, column=2, pady=(10, 0), padx=(0, 10))
        btn_revert = self._ghost_btn(self.edit_inner, '恢复原名',
                                     self.revert_one)
        btn_revert.grid(row=1, column=3, pady=(10, 0))

        # ---------- 底栏 ----------
        self.bottom = ctk.CTkFrame(self.root, fg_color='transparent')
        self.bottom.pack(fill='x')

        self.msg = ctk.CTkLabel(self.bottom, text='就绪',
                                font=self.fonts['base'],
                                text_color=C['text2'], anchor='w')
        self.prog = ctk.CTkProgressBar(
            self.bottom, mode='determinate', width=220, height=8,
            corner_radius=4, fg_color=C['surface2'],
            progress_color=C['accent'])
        self.prog.set(0)

        # 先 pack 右侧按钮，保证窗口缩小时优先保留按钮，状态文字可被压缩
        self.btn_apply = self._primary_btn(
            self.bottom, '一键汉化并重启 ' + STORE_LABELS[self.store],
            self.apply_all)
        self.btn_apply.pack(side='right')
        self._ghost_btn(
            self.bottom, '仅写入（不启动）',
            lambda: self.apply_all(launch=False)).pack(side='right',
                                                       padx=(0, 10))
        self._ghost_btn(self.bottom, '还原备份',
                        self.restore).pack(side='right', padx=(0, 10))
        self.prog.pack(side='right', padx=(0, 16))
        self.msg.pack(side='left', fill='x', expand=True)

        # ---------- 页脚：作者与仓库 ----------
        self.footer = ctk.CTkFrame(self.root, fg_color='transparent')
        self.footer.pack(fill='x')
        self.lbl_footer = ctk.CTkLabel(
            self.footer,
            text=f'作者：{AUTHOR}   |   QQ：{AUTHOR_QQ}   |   仓库：{REPO_URL}',
            font=self.fonts['subtitle'], text_color=C['text3'], anchor='w')
        self.lbl_footer.pack(anchor='w')
        self.lbl_footer.bind('<Button-1>',
                             lambda _e: webbrowser.open(REPO_URL))
        self.lbl_footer.configure(cursor='hand2')

    # ============================================================ 数据
    def say(self, text):
        self.msg.configure(text=text)

    def on_store_change(self, value):
        """切换 Steam / Epic 平台"""
        store = 'steam' if value == 'Steam' else 'epic'
        if store == self.store:
            return
        if self.busy:
            self.store_var.set(STORE_LABELS[self.store])
            return
        self.store = store
        self.btn_apply.configure(
            text='一键汉化并重启 ' + STORE_LABELS[store])
        self.tree.selection_remove(self.tree.selection())
        self.lbl_origin.configure(text='（在上方选中一条）')
        self.zh.set('')
        self.refresh()

    def refresh(self):
        if self.busy:
            return
        store = self.store
        self.say(f'正在读取 {STORE_LABELS[store]} 游戏库…')

        def work():
            try:
                if store == 'steam':
                    rows = steam_store.read_all()
                else:
                    rows = core.read_all()
                lookup = core.Lookup(store)
                self.root.after(
                    0, lambda: self._after_read(rows, lookup, store))
            except Exception as e:
                self.root.after(
                    0, lambda e=e: self.say('读取失败：%s' % e))

        threading.Thread(target=work, daemon=True).start()

    def _after_read(self, rows, lookup, store):
        if store != self.store:
            return
        self.rows = []
        for r in rows:
            t = r['title']
            source = r.get('source') or t
            key = r.get('key')
            zh = (lookup.zh(source, appid=key)
                  or lookup.zh(t, appid=key))
            if not zh and core.has_cn(t):
                # 官方中文标题（无法反查英文键）直接显示当前中文名
                zh = t
            self.rows.append({
                'key': r.get('key', ''),
                'title': t,
                'source': source,
                'status': core.status_of(t),
                'zh': zh or '',
                'kind': r.get('kind', 'game'),
                'installed': r.get('installed'),
            })
        self.lookup = lookup
        self.apply_filter()
        n = {'total': len(self.rows)}
        for k in ('zh', 'mixed', 'en'):
            n[k] = sum(1 for r in self.rows if r['status'] == k)
        for k, v in self.stat_cards.items():
            v.set(str(n[k]))
        msg, self._keep_msg = self._keep_msg, None
        if msg:
            self.say(msg)
        elif store == 'steam' and not self.rows:
            self.say('未检测到 Steam 安装或游戏库缓存')
        elif store == 'steam':
            inst = sum(1 for r in self.rows if r.get('installed'))
            self.say(f'读取完成：Steam 共 {len(self.rows)} 个游戏'
                     f'（已安装 {inst}，未安装/家庭库 {len(self.rows) - inst}）')
        else:
            self.say('读取完成')

    def apply_filter(self):
        q = self.search_entry.get().strip().lower()
        f = self.flt.get()
        kf = self.kf.get()
        kind_map = {'游戏': 'game', 'DLC': 'dlc',
                    '附加内容': 'extra', '引擎': 'engine'}
        out = []
        for r in self.rows:
            if f == '未汉化' and r['status'] == 'zh':
                continue
            if f == '纯英文' and r['status'] != 'en':
                continue
            if f == '中英混写' and r['status'] != 'mixed':
                continue
            if f == '已汉化' and r['status'] != 'zh':
                continue
            if kf != '全部类型' and r['kind'] != kind_map.get(kf):
                continue
            if q and q not in f"{r['title']} {r['zh']}".lower():
                continue
            out.append(r)

        order = {'en': 0, 'mixed': 1, 'zh': 2}
        k, rev = self.sort_key, self.sort_desc
        if k == 'status':
            out.sort(key=lambda r: (order[r['status']], r['title'].lower()),
                     reverse=rev)
        elif k == 'title':
            out.sort(key=lambda r: r['title'].lower(), reverse=rev)
        elif k == 'kind':
            out.sort(key=lambda r: (r['kind'], r['title'].lower()), reverse=rev)
        else:
            out.sort(key=lambda r: (r['zh'] or '').lower(), reverse=rev)

        self.filtered = out
        self.tree.delete(*self.tree.get_children())
        for i, r in enumerate(out):
            self.tree.insert('', 'end', iid=str(i), values=(
                STATUS_LABEL[r['status']],
                KIND_LABEL.get(r['kind'], '游戏'),
                r['title'], r['zh'] or ''), tags=(r['status'],))
        self.count.configure(text=f'显示 {len(out)} / {len(self.rows)}')

    def sort_by(self, col):
        if self.sort_key == col:
            self.sort_desc = not self.sort_desc
        else:
            self.sort_key, self.sort_desc = col, False
        self.apply_filter()

    def on_select(self):
        sel = self.tree.selection()
        if not sel:
            self.lbl_origin.configure(text='（在上方选中一条）')
            self.zh.set('')
            return
        r = self.filtered[int(sel[0])]
        suffix = ''
        if self.store == 'steam':
            suffix = '（已安装）' if r.get('installed') else '（未安装 / 家庭库）'
        self.lbl_origin.configure(text=r['title'] + suffix)
        self.zh.set(r['zh'] or r['title'])

    # ============================================================ 编辑
    def edit_selected(self):
        self.on_select()
        self.ent.focus_set()
        self.ent.select_range(0, 'end')

    def save_one(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo('提示', '先在上方选中一条')
            return
        r = self.filtered[int(sel[0])]
        val = self.zh.get().strip()
        if not val:
            messagebox.showwarning('提示', '中文名不能为空')
            return
        if val == r['title']:
            messagebox.showwarning('提示', '中文名和原名相同，无需保存')
            return
        source = r.get('source') or r['title']
        ut = core.load_user_table()
        ut[source] = val
        core.save_user_table(ut)
        r['zh'] = val
        self.say(f'已保存：{source}  →  {val}')
        self.apply_filter()

    def revert_one(self):
        sel = self.tree.selection()
        if not sel:
            return
        r = self.filtered[int(sel[0])]
        source = r.get('source') or r['title']
        ut = core.load_user_table()
        if source not in ut:
            messagebox.showinfo('提示', '这一条没有手动改过')
            return
        del ut[source]
        core.save_user_table(ut)
        zh = core.Lookup(self.store).zh(source, appid=r.get('key'))
        if not zh and core.has_cn(r['title']):
            zh = r['title']
        r['zh'] = zh
        self.say(f'已恢复：{source}')
        self.apply_filter()

    # ============================================================ 应用
    def apply_all(self, launch=True):
        if self.busy:
            return
        store = self.store
        label = STORE_LABELS[store]
        if store == 'steam':
            running, close_fn = steam_store.steam_running, steam_store.close_steam
        else:
            running, close_fn = core.epic_running, core.close_epic
        if running():
            if not messagebox.askyesno(
                    '需要关闭 ' + label,
                    f'写入前必须完全退出 {label}。\n\n现在自动关闭并继续？'):
                return
            self.say(f'正在关闭 {label}…')
            self.root.update_idletasks()
            close_fn()

        self.busy = True
        self.prog.set(0)
        self.say('正在写入…')

        def work():
            try:
                lookup = core.Lookup(store)

                def prog(i, t):
                    self.root.after(
                        0, lambda i=i, t=t: self.prog.set(i / t))

                if store == 'steam':
                    n, missed, bk = steam_store.apply_to_manifests(
                        lookup=lookup, progress=prog)
                else:
                    n, missed, bk = core.apply_to_cache(
                        lookup=lookup, progress=prog)
                self.root.after(
                    0, lambda: self._after_apply(n, missed, bk, launch, store))
            except Exception as ex:
                self.root.after(0, lambda ex=ex: self._fail(str(ex)))

        threading.Thread(target=work, daemon=True).start()

    def _after_apply(self, n, missed, bk, launch, store):
        self.busy = False
        self.prog.set(1.0)
        if store == 'steam' and not bk:
            messagebox.showinfo('提示', '未检测到 Steam 安装或没有已安装游戏')
            return
        if launch:
            if store == 'steam':
                steam_store.launch_steam()
            else:
                core.launch_epic()
        self.refresh()
        msg = f'已写入 {n} 项。\n\n备份位置：{bk}'
        if missed:
            msg += f'\n\n仍有 {len(missed)} 项未汉化：\n'
            msg += '\n'.join(missed[:12])
            if len(missed) > 12:
                msg += f'\n… 另有 {len(missed) - 12} 项'
        messagebox.showinfo('完成', msg)

    def _fail(self, err):
        self.busy = False
        self.say('失败：' + err)
        messagebox.showerror('失败', err)

    # ============================================================ 还原
    def restore(self):
        store = self.store
        label = STORE_LABELS[store]
        if store == 'steam':
            bks = steam_store.list_backups()
            running = steam_store.steam_running
        else:
            bks = core.list_backups()
            running = core.epic_running
        if not bks:
            messagebox.showinfo('提示', f'还没有 {label} 的备份')
            return
        names = [os.path.basename(b) for b in bks[:10]]

        dlg = ctk.CTkToplevel(self.root)
        dlg.title(f'还原备份 - {label}')
        dlg.transient(self.root)
        dlg.configure(fg_color=C['bg'])
        dlg.resizable(False, False)
        w, h = 420, 380
        x = self.root.winfo_rootx() + (self.root.winfo_width() - w) // 2
        y = self.root.winfo_rooty() + (self.root.winfo_height() - h) // 2
        dlg.geometry(f'{w}x{h}+{max(0, x)}+{max(0, y)}')

        ctk.CTkLabel(dlg, text='选择要还原的备份（按时间倒序）',
                     font=self.fonts['base'], text_color=C['text'],
                     anchor='w').pack(anchor='w', padx=28, pady=(24, 12))

        sf = ctk.CTkScrollableFrame(
            dlg, fg_color=C['surface'], corner_radius=12,
            border_width=1, border_color=C['border'])
        sf.pack(fill='both', expand=True, padx=28)
        pick = tk.StringVar(value=names[0])
        for nm in names:
            ctk.CTkRadioButton(
                sf, text=nm, variable=pick, value=nm,
                font=ctk.CTkFont(family='Consolas', size=13),
                text_color=C['text'], fg_color=C['accent'],
                hover_color=C['accent2']).pack(anchor='w', padx=10, pady=6)

        def ok():
            nm = pick.get()
            if running():
                messagebox.showwarning(
                    '提示', f'请先完全退出 {label}', parent=dlg)
                return
            if store == 'steam':
                ok_, msg = steam_store.restore_backup(bks[names.index(nm)])
            else:
                ok_, msg = core.restore_backup(bks[names.index(nm)])
            dlg.destroy()
            messagebox.showinfo('还原', msg)
            self.refresh()

        bt = ctk.CTkFrame(dlg, fg_color='transparent')
        bt.pack(fill='x', padx=28, pady=(16, 22))
        self._ghost_btn(bt, '取消', dlg.destroy, register=False).pack(
            side='right')
        self._primary_btn(bt, '还原', ok, register=False).pack(
            side='right', padx=(0, 12))

        dlg.update_idletasks()
        dlg.grab_set()

    # ============================================================ 导出
    def export_list(self):
        todo = [r for r in self.rows if r['status'] != 'zh']
        if not todo:
            messagebox.showinfo('提示', '全部已汉化，没有可导出的条目')
            return
        path = filedialog.asksaveasfilename(
            title='导出未汉化清单', defaultextension='.txt',
            initialfile='未汉化清单.txt',
            filetypes=[('文本文件', '*.txt'), ('所有文件', '*.*')])
        if not path:
            return
        with open(path, 'w', encoding='utf-8') as fp:
            fp.write('# 填上中文名后贴进 src/libcn_names_cn.py\n\n')
            for r in todo:
                fp.write(f'    "{r["title"]}": "",\n')
        self.say(f'已导出 {len(todo)} 项')
        messagebox.showinfo('完成', f'已导出 {len(todo)} 项')

    # ============================================================ 在线：词表同步 / 更新检查
    def _after_startup_update(self):
        """启动后处理上次自动更新的结果，并清理更新临时文件"""
        res = upd.consume_update_result()
        if res:
            if res.get('ok'):
                messagebox.showinfo('更新完成', res.get('message') or '已更新到新版本')
            else:
                messagebox.showwarning(
                    '更新未完成',
                    '自动更新没有成功：\n%s\n\n可以点击右上角「检查更新」重试，或前往 GitHub 下载。'
                    % (res.get('message') or '未知错误'))
        threading.Thread(target=upd.cleanup_after_update, daemon=True).start()

    def _auto_online(self):
        """启动后台线程：同步词表 + 检查新版本（静默进行，失败不打扰）"""
        threading.Thread(target=self._auto_online_work, daemon=True).start()

    def _auto_online_work(self):
        # 1) 在线词表（24 小时内只查一次）
        try:
            if upd.names_check_due():
                res = upd.sync_names(force=False)
                if res.get('status') == 'updated':
                    self.root.after(
                        0, lambda r=res: self._after_names_sync(r, auto=True))
        except Exception:
            pass
        # 2) 新版本检查：每次启动都主动检查一次
        try:
            rel = upd.check_latest_release()
            upd.mark_release_checked()
            if upd.is_newer(rel.get('tag', '')):
                self.root.after(
                    0, lambda r=rel: self._show_update_dialog(r))
        except Exception:
            pass

    def open_settings(self):
        """设置：自动守护（常驻守护 / 计划任务轻量巡检 / Steam 启动后校验）"""
        s = libcn_guard.load_settings()
        dlg = ctk.CTkToplevel(self.root)
        dlg.title('设置')
        dlg.transient(self.root)
        dlg.configure(fg_color=C['bg'])
        dlg.resizable(False, False)
        w = 620

        v_guard = tk.BooleanVar(value=s.get('guard_enabled', False))
        v_verify = tk.BooleanVar(value=s.get('steam_post_verify', False))
        v_manual = tk.BooleanVar(value=s.get('steam_verify_manual', False))
        v_e_verify = tk.BooleanVar(value=s.get('epic_post_verify', False))
        v_e_manual = tk.BooleanVar(value=s.get('epic_verify_manual', False))
        v_task = tk.BooleanVar(value=s.get('task_mode', False))
        def make_check(text, var, command=None, indent=28,
                       border_color=None):
            cb = ctk.CTkCheckBox(
                dlg, text=text, variable=var, onvalue=True, offvalue=False,
                command=command,
                font=self.fonts['button'], text_color=C['text'],
                text_color_disabled=C['text3'],
                fg_color=C['accent'], hover_color=C['accent2'],
                border_color=border_color or C['text3'],
                checkmark_color='#ffffff',
                corner_radius=6)
            cb.pack(anchor='w', padx=indent, pady=(0, 6))
            return cb

        head_font = ctk.CTkFont(family=FONT, size=16, weight='bold')
        ctk.CTkLabel(dlg, text='设置', font=head_font,
                     text_color=C['text'], anchor='w').pack(
            anchor='w', padx=28, pady=(22, 4))
        ctk.CTkLabel(
            dlg, text='自动守护会在后台检查，并修复被 Steam / Epic 同步回英文的名字。'
                      '两种守护方式二选一：常驻后台守护，或计划任务轻量巡检。',
            font=self.fonts['base'], text_color=C['text2'],
            anchor='w', wraplength=w - 56, justify='left').pack(
            anchor='w', padx=28, pady=(0, 16))

        def add_check(text, desc, var, command=None):
            cb = ctk.CTkCheckBox(
                dlg, text=text, variable=var, onvalue=True, offvalue=False,
                command=command,
                font=self.fonts['button'], text_color=C['text'],
                text_color_disabled=C['text3'],
                fg_color=C['accent'], hover_color=C['accent2'],
                border_color=C['text3'], checkmark_color='#ffffff',
                corner_radius=6)
            cb.pack(anchor='w', padx=28, pady=(0, 6))
            lbl = ctk.CTkLabel(
                dlg, text=desc, font=self.fonts['base'],
                text_color=C['text2'], anchor='w',
                wraplength=w - 90, justify='left')
            lbl.pack(anchor='w', padx=(52, 28), pady=(0, 12))
            return cb, lbl

        add_check('开启自动守护（开机自启动）',
                  '开启后写入开机启动项；关闭后移除启动项和计划任务，行为与之前版本一致。',
                  v_guard)

        def refresh_verify_state():
            # 计划任务轻量巡检不常驻，不支持启动后校验；主开关未勾选时二级开关不可用
            allow_verify = not v_task.get()
            if not allow_verify:
                v_verify.set(False)
                v_e_verify.set(False)
            cb_verify.configure(
                state='normal' if allow_verify else 'disabled',
                border_color=C['text3'] if allow_verify else C['border'])
            lbl_verify.configure(text_color=C['text2'] if allow_verify else C['text3'])
            allow_manual = allow_verify and v_verify.get()
            if not allow_manual:
                v_manual.set(False)
            cb_manual.configure(
                state='normal' if allow_manual else 'disabled',
                border_color=C['text3'] if allow_manual else C['border'])
            lbl_manual.configure(text_color=C['text2'] if allow_manual else C['text3'])
            cb_e_verify.configure(
                state='normal' if allow_verify else 'disabled',
                border_color=C['text3'] if allow_verify else C['border'])
            lbl_e_verify.configure(text_color=C['text2'] if allow_verify else C['text3'])
            allow_e_manual = allow_verify and v_e_verify.get()
            if not allow_e_manual:
                v_e_manual.set(False)
            cb_e_manual.configure(
                state='normal' if allow_e_manual else 'disabled',
                border_color=C['text3'] if allow_e_manual else C['border'])
            lbl_e_manual.configure(text_color=C['text2'] if allow_e_manual else C['text3'])

        def on_task_change():
            refresh_verify_state()

        def on_verify_change():
            refresh_verify_state()

        cb_verify = make_check('Steam 启动后校验并自动二次修复', v_verify,
                               command=on_verify_change)
        lbl_verify = ctk.CTkLabel(
            dlg, text='仅常驻守护模式可用：Steam 启动后若发现名字被同步改回且没在玩游戏，'
                      '会自动关闭、修复再启动；默认只对 LibCN 启动的 Steam 生效，'
                      '玩游戏时绝不重启。开启计划任务巡检时此项自动禁用。',
            font=self.fonts['base'], text_color=C['text2'], anchor='w',
            wraplength=w - 90, justify='left')
        lbl_verify.pack(anchor='w', padx=(52, 28), pady=(0, 8))

        cb_manual = make_check('手动启动 Steam 时也自动二次修复', v_manual,
                               indent=52)
        lbl_manual = ctk.CTkLabel(
            dlg, text='二级开关，默认关闭：手动打开 Steam 时发现名字被改回，只记日志、'
                      '等退出后修复；勾选后在没玩游戏时也会自动关闭 → 修复 → 重启。',
            font=self.fonts['base'], text_color=C['text2'], anchor='w',
            wraplength=w - 122, justify='left')
        lbl_manual.pack(anchor='w', padx=(76, 28), pady=(0, 10))

        cb_e_verify = make_check('Epic 启动后校验并自动二次修复', v_e_verify,
                                 command=on_verify_change)
        lbl_e_verify = ctk.CTkLabel(
            dlg, text='仅常驻守护模式可用：Epic 启动后若发现名字被同步改回且没在玩游戏，'
                      '会自动关闭、修复再启动；默认只对 LibCN 启动的 Epic 生效，'
                      '玩游戏时绝不重启。开启计划任务巡检时此项自动禁用。',
            font=self.fonts['base'], text_color=C['text2'], anchor='w',
            wraplength=w - 90, justify='left')
        lbl_e_verify.pack(anchor='w', padx=(52, 28), pady=(0, 8))

        cb_e_manual = make_check('手动启动 Epic 时也自动二次修复', v_e_manual,
                                 indent=52)
        lbl_e_manual = ctk.CTkLabel(
            dlg, text='二级开关，默认关闭：手动打开 Epic 时发现名字被改回，只记日志、'
                      '等退出后修复；勾选后在没玩游戏时也会自动关闭 → 修复 → 重启。',
            font=self.fonts['base'], text_color=C['text2'], anchor='w',
            wraplength=w - 122, justify='left')
        lbl_e_manual.pack(anchor='w', padx=(76, 28), pady=(0, 10))

        add_check('使用计划任务轻量巡检',
                  '注册 Windows 计划任务，登录时 + 每 10 分钟静默检查一次，只在平台未运行时修复；'
                  '每次 1 秒内结束，不常驻后台进程（任务管理器里看不到 LibCN），资源占用几乎为 0。'
                  '此模式不支持「Steam / Epic 启动后校验」，勾选后会自动取消并禁用上面的勾选。'
                  '取消此项则改用常驻守护：后台有一个 LibCN 进程（内存约 20–30MB），平台退出后立即修复。',
                  v_task, command=on_task_change)

        refresh_verify_state()

        ctk.CTkLabel(
            dlg, text='守护进程只做轻量轮询，不加载界面库；修复前会自动备份，'
                      '手动译名优先级不变。',
            font=self.fonts['base'], text_color=C['text3'],
            anchor='w', wraplength=w - 56, justify='left').pack(
            anchor='w', padx=28, pady=(4, 0))

        bt = ctk.CTkFrame(dlg, fg_color='transparent')
        bt.pack(fill='x', padx=28, pady=(18, 20))

        def save():
            new = {
                'guard_enabled': v_guard.get(),
                'steam_post_verify': v_verify.get(),
                'steam_verify_manual': v_manual.get(),
                'epic_post_verify': v_e_verify.get(),
                'epic_verify_manual': v_e_manual.get(),
                'task_mode': v_task.get(),
            }
            ok, msg = libcn_guard.apply_settings(new)
            if not ok:
                messagebox.showerror('设置', msg, parent=dlg)
                return
            dlg.destroy()
            self.say(msg)
            messagebox.showinfo('设置', msg)

        self._ghost_btn(bt, '取消', dlg.destroy, register=False).pack(
            side='right')
        self._primary_btn(bt, '保存', save, register=False).pack(
            side='right', padx=(0, 10))

        # 按内容实际高度定窗口大小（CTk 的 geometry 用的是逻辑像素，这里换算一次缩放比例）
        dlg.update_idletasks()
        try:
            scale = float(ctk.ScalingTracker.get_window_scaling(dlg)) or 1.0
        except Exception:
            scale = 1.0
        h = max(470, int(round(dlg.winfo_reqheight() / scale)) + 6)
        x = self.root.winfo_rootx() + (self.root.winfo_width() - w) // 2
        y = self.root.winfo_rooty() + (self.root.winfo_height() - h) // 2
        dlg.geometry(f'{w}x{h}+{max(0, x)}+{max(0, y)}')
        dlg.grab_set()

    def on_sync_names(self):
        """手动强制同步在线词表"""
        if self._syncing_names:
            return
        self._syncing_names = True
        self.say('正在同步在线词表…')

        def work():
            res = upd.sync_names(force=True)
            self.root.after(0, lambda: self._after_names_sync(res, False))

        threading.Thread(target=work, daemon=True).start()

    def _after_names_sync(self, res, auto):
        self._syncing_names = False
        st = res.get('status')
        msg = res.get('message') or ''
        if st == 'updated':
            # 同步成功：重新读库，让新译名立刻显示在表格里
            self._keep_msg = msg
            self.refresh()
            if not auto:
                messagebox.showinfo('同步词表', msg)
        elif st == 'latest':
            self.say(msg)
            if not auto:
                messagebox.showinfo('同步词表', msg)
        elif st == 'error':
            self.say(msg or '词表同步失败')
            if not auto:
                messagebox.showwarning('同步词表', msg or '词表同步失败')

    def on_check_update(self):
        """手动检查 GitHub Release 是否有新版本"""
        if self._checking_update:
            return
        self._checking_update = True
        self.say('正在检查更新…')

        def work():
            try:
                rel = upd.check_latest_release()
                upd.mark_release_checked()
                self.root.after(0, lambda: self._after_check_update(rel, ''))
            except Exception as e:
                self.root.after(
                    0, lambda e=e: self._after_check_update(None, str(e)))

        threading.Thread(target=work, daemon=True).start()

    def _after_check_update(self, rel, err):
        self._checking_update = False
        if err or not rel:
            self.say('检查更新失败')
            messagebox.showwarning('检查更新', '检查更新失败：\n' + (err or '未知错误'))
            return
        tag = rel.get('tag', '')
        if upd.is_newer(tag):
            self.say('发现新版本 ' + tag)
            self._show_update_dialog(rel)
        else:
            msg = '当前已是最新版本（v%s）' % upd.APP_VERSION
            self.say(msg)
            messagebox.showinfo('检查更新', msg)

    def _show_update_dialog(self, rel):
        """发现新版本弹窗：显示更新说明 + 立即更新（自动下载替换重启）/ 前往下载"""
        tag = rel.get('tag', '')
        dlg = ctk.CTkToplevel(self.root)
        dlg.title('发现新版本')
        dlg.transient(self.root)
        dlg.configure(fg_color=C['bg'])
        dlg.resizable(False, False)
        w, h = 500, 430
        x = self.root.winfo_rootx() + (self.root.winfo_width() - w) // 2
        y = self.root.winfo_rooty() + (self.root.winfo_height() - h) // 2
        dlg.geometry(f'{w}x{h}+{max(0, x)}+{max(0, y)}')

        head_font = ctk.CTkFont(family=FONT, size=16, weight='bold')
        ctk.CTkLabel(dlg, text='发现新版本 ' + tag, font=head_font,
                     text_color=C['text'], anchor='w').pack(
            anchor='w', padx=28, pady=(24, 4))
        ctk.CTkLabel(dlg,
                     text='当前版本 v%s   →   最新版本 %s'
                          % (upd.APP_VERSION, tag),
                     font=self.fonts['base'], text_color=C['text2'],
                     anchor='w').pack(anchor='w', padx=28)

        body = (rel.get('body') or '').strip() or '（该版本没有填写更新说明）'
        tb = ctk.CTkTextbox(dlg, fg_color=C['surface'], border_width=1,
                            border_color=C['border'], corner_radius=10,
                            text_color=C['text'], font=self.fonts['base'],
                            wrap='word')
        tb.pack(fill='both', expand=True, padx=28, pady=(14, 0))
        tb.insert('1.0', body)
        tb.configure(state='disabled')

        lbl_status = ctk.CTkLabel(dlg, text='', font=self.fonts['base'],
                                  text_color=C['text2'], anchor='w')
        lbl_status.pack(anchor='w', padx=28, pady=(8, 0))

        def set_status(text):
            if dlg.winfo_exists():
                lbl_status.configure(text=text)

        def open_page():
            url = rel.get('html_url') or ''
            if url:
                webbrowser.open(url)
            dlg.destroy()

        bt = ctk.CTkFrame(dlg, fg_color='transparent')
        bt.pack(fill='x', padx=28, pady=(14, 20))

        def fail_update(msg):
            self._updating = False
            if dlg.winfo_exists():
                btn_update.configure(state='normal')
                btn_later.configure(state='normal')
                btn_page.configure(state='normal')
                set_status('更新失败：' + msg)
            messagebox.showwarning(
                '自动更新失败', msg + '\n\n可以点击「前往下载」手动更新。')

        def start_update():
            """点击「立即更新」：后台下载 -> 解压 -> 启动更新助手 -> 主程序退出"""
            if self._updating:
                return
            if not getattr(sys, 'frozen', False):
                messagebox.showinfo(
                    '自动更新', '当前是源码运行方式，不支持自动更新，请点击「前往下载」手动更新。')
                return
            if self.busy:
                messagebox.showinfo('自动更新', '请等待当前操作完成后再更新。')
                return
            target = upd.install_dir()
            if not upd.install_dir_writable(target):
                messagebox.showwarning(
                    '自动更新', '程序所在目录没有写入权限，请点击「前往下载」手动更新。')
                return
            asset = upd.find_update_asset(rel)
            if not asset:
                messagebox.showwarning(
                    '自动更新', '该版本没有提供 zip 更新包，请点击「前往下载」。')
                return
            self._updating = True
            btn_update.configure(state='disabled')
            btn_later.configure(state='disabled')
            btn_page.configure(state='disabled')
            set_status('正在准备下载更新包…')

            progress_state = {'pct': -1, 'ts': 0.0}

            def on_progress(done, total):
                # 下载进度刷新太快会卡界面，按百分比/时间节流
                now = time.time()
                pct = int(done * 100 / total) if total else -1
                if pct > 100:
                    pct = 100
                if pct == progress_state['pct'] and now - progress_state['ts'] < 0.5:
                    return
                progress_state['pct'] = pct
                progress_state['ts'] = now
                if pct >= 0:
                    text = '正在下载更新包… %d%%' % pct
                else:
                    text = '正在下载更新包… %.1f MB' % (done / 1024 / 1024)
                self.root.after(0, lambda t=text: set_status(t))

            def work():
                try:
                    zip_path = upd.download_update(asset, on_progress, rel.get('tag', ''))
                    self.root.after(0, lambda: set_status('正在解压更新包…'))
                    staging = upd.extract_update(zip_path)
                    self.root.after(0, lambda: set_status('更新准备完成，正在重启…'))
                    upd.start_update(staging, target, rel.get('tag', ''))
                    self.root.after(0, lambda: self._close_for_update(dlg))
                except Exception as e:
                    msg = str(e) or '未知错误'
                    self.root.after(0, lambda m=msg: fail_update(m))

            threading.Thread(target=work, daemon=True).start()

        def on_close():
            # 正在下载/更新时不允许直接关窗，避免更新到一半界面消失
            if self._updating:
                return
            dlg.destroy()

        btn_update = self._primary_btn(bt, '立即更新', start_update, register=False)
        btn_update.pack(side='right')
        btn_page = self._ghost_btn(bt, '前往下载', open_page, register=False)
        btn_page.pack(side='right', padx=(0, 10))
        btn_later = self._ghost_btn(bt, '稍后再说', on_close, register=False)
        btn_later.pack(side='right', padx=(0, 10))

        dlg.protocol('WM_DELETE_WINDOW', on_close)
        dlg.update_idletasks()
        dlg.grab_set()

    def _close_for_update(self, dlg):
        """更新助手已启动：关闭弹窗并退出当前程序，让助手替换文件后重启"""
        try:
            if dlg.winfo_exists():
                dlg.destroy()
        except Exception:
            pass
        self.say('正在更新，程序即将重启…')
        self.root.after(300, self.root.destroy)


def main():
    root = ctk.CTk()
    try:
        root.iconbitmap(default='')
    except Exception:
        pass
    App(root)
    root.mainloop()


if __name__ == '__main__':
    main()
