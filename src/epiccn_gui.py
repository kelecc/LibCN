# -*- coding: utf-8 -*-
"""
Epic 库中文化工具 —— MarcoMovie 风格界面

运行：python src/epiccn_gui.py
"""
import os
import sys
import threading
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import epiccn_core as core

APP_TITLE = 'Epic 库中文化工具'

# ============================================================ MarcoMovie 风格配色
C = {
    'bg': '#ffffff',          # 纯白背景
    'surface': '#ffffff',     # 白色卡片
    'surface2': '#f8f9fa',    # 浅灰背景
    'border': '#e9ecef',      # 浅灰边框
    'text': '#212529',        # 深灰文字
    'text2': '#6c757d',       # 中灰文字
    'text3': '#adb5bd',       # 浅灰文字
    'accent': '#4dabf7',      # 蓝色主色
    'accent2': '#339af0',     # 深蓝
    'success': '#51cf66',     # 绿色
    'warning': '#ffd43b',     # 黄色
    'danger': '#ff6b6b',      # 红色
    'tag_zh': '#d3f9d8',      # 已汉化标签
    'tag_mixed': '#fff3bf',   # 混写标签
    'tag_en': '#ffe3e3',      # 英文标签
    'sel': '#e7f5ff',         # 选中
    'shadow': '#00000010',    # 阴影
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
        'stat_card_pad': (24, 16),
        'title_font': 28, 'subtitle_font': 13, 'stat_num_font': 40,
        'stat_label_font': 11, 'base_font': 11,
        'button_font': 11, 'primary_font': 12,
        'button_pad': (20, 9), 'primary_pad': (22, 9),
        'entry_pad': (10, 8), 'combo_pad': (10, 8),
        'row_height': 40, 'head_font': 11, 'head_pad': (0, 10),
        'search_width': 28, 'combo_width': 12, 'prog_len': 200,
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
        'stat_card_pad': (14, 10),
        'title_font': 20, 'subtitle_font': 10, 'stat_num_font': 26,
        'stat_label_font': 9, 'base_font': 10,
        'button_font': 10, 'primary_font': 10,
        'button_pad': (12, 5), 'primary_pad': (14, 5),
        'entry_pad': (8, 6), 'combo_pad': (6, 4),
        'row_height': 32, 'head_font': 10, 'head_pad': (0, 6),
        'search_width': 14, 'combo_width': 10, 'prog_len': 120,
        'col_status': 84, 'col_kind': 72,
    },
}


class App:
    def __init__(self, root):
        self.root = root
        self.root.title(APP_TITLE)
        self.root.configure(bg=C['bg'])

        self.rows = []
        self.filtered = []
        self.sort_key = 'status'
        self.sort_desc = False
        self.busy = False
        self.mode = 'normal'
        self._wrap_width = 0

        self._init_geometry()
        self._style()
        self._build()
        self._apply_mode(self.mode)
        self.root.bind('<Configure>', self._on_resize)
        self.refresh()

    # ============================================================ 窗口尺寸自适应
    def _init_geometry(self):
        """按屏幕大小选一个合适的初始窗口，并允许缩小到最小尺寸"""
        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        # 小屏幕（如 1366x768）自动缩小初始窗口，避免一开始就超出屏幕
        w = min(1400, max(860, sw - 120))
        h = min(900, max(560, sh - 120))
        x = max(0, (sw - w) // 2)
        y = max(0, (sh - h) // 3)
        self.root.geometry(f'{w}x{h}+{x}+{y}')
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
        mode = self._pick_mode(event.width, event.height)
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
        st = self.style

        # 字体大小
        st.configure('.', font=('Microsoft YaHei UI', cfg['base_font']))
        st.configure('Title.TLabel', font=(
            'Microsoft YaHei UI', cfg['title_font'], 'bold'))
        st.configure('Subtitle.TLabel', font=(
            'Microsoft YaHei UI', cfg['subtitle_font']))
        st.configure('StatNum.TLabel', font=(
            'Microsoft YaHei UI', cfg['stat_num_font'], 'bold'))
        st.configure('StatLabel.TLabel', font=(
            'Microsoft YaHei UI', cfg['stat_label_font']))
        st.configure('TButton', font=(
            'Microsoft YaHei UI', cfg['button_font']), padding=cfg['button_pad'])
        st.configure('Primary.TButton', font=(
            'Microsoft YaHei UI', cfg['primary_font'], 'bold'),
            padding=cfg['primary_pad'])
        st.configure('Treeview', rowheight=cfg['row_height'])
        st.configure('Treeview.Heading', font=(
            'Microsoft YaHei UI', cfg['head_font'], 'bold'),
            padding=cfg['head_pad'])
        st.configure('TEntry', padding=cfg['entry_pad'])
        st.configure('TCombobox', padding=cfg['combo_pad'])

        # 各区域留白
        self.header.configure(padding=cfg['header_pad'])
        self.stats.configure(padding=cfg['stats_pad'])
        self.toolbar.configure(padding=cfg['toolbar_pad'])
        self.table_frame.configure(padding=cfg['table_pad'])
        self.edit_frame.configure(padding=cfg['edit_frame_pad'])
        self.edit_card.configure(padding=cfg['edit_card_pad'])
        self.bottom.configure(padding=cfg['bottom_pad'])
        for card in self.stat_card_frames:
            card.configure(padding=cfg['stat_card_pad'])

        # 控件尺寸
        self.search_entry.configure(width=cfg['search_width'])
        self.cb_status.configure(width=cfg['combo_width'])
        self.cb_kind.configure(width=cfg['combo_width'])
        self.prog.configure(length=cfg['prog_len'])
        self.tree.column('status', width=cfg['col_status'])
        self.tree.column('kind', width=cfg['col_kind'])

        # 窗口尺寸变化时，原名标签的可用宽度也跟着变
        if self._wrap_width == 0:
            self._wrap_width = max(
                200, self.root.winfo_width() - 2 * cfg['pad_x'] - 220)
        self.lbl_origin.configure(wraplength=self._wrap_width)

    # ============================================================ 样式
    def _style(self):
        st = ttk.Style()
        self.style = st
        try:
            st.theme_use('clam')
        except Exception:
            pass

        # 全局
        st.configure('.', background=C['bg'], foreground=C['text'],
                     font=('Microsoft YaHei UI', 11), borderwidth=0)
        st.configure('TFrame', background=C['bg'])

        # 标签
        st.configure('TLabel', background=C['bg'], foreground=C['text'])
        st.configure('Sub.TLabel', background=C['bg'], foreground=C['text2'])
        st.configure('Dim.TLabel', background=C['bg'], foreground=C['text3'])
        st.configure('Title.TLabel', background=C['bg'], foreground=C['text'],
                     font=('Microsoft YaHei UI', 28, 'bold'))
        st.configure('Subtitle.TLabel', background=C['bg'],
                     foreground=C['text2'], font=('Microsoft YaHei UI', 13))
        st.configure('StatNum.TLabel', background=C['surface'],
                     foreground=C['text'], font=('Microsoft YaHei UI', 42, 'bold'))
        st.configure('StatLabel.TLabel', background=C['surface'],
                     foreground=C['text2'], font=('Microsoft YaHei UI', 11))

        # 按钮
        st.configure('TButton', background=C['surface2'], foreground=C['text'],
                     borderwidth=0, focusthickness=0, padding=(20, 10),
                     font=('Microsoft YaHei UI', 11))
        st.map('TButton', background=[('active', C['border'])])
        st.configure('Primary.TButton', background=C['accent'],
                     foreground='#ffffff', font=('Microsoft YaHei UI', 12, 'bold'))
        st.map('Primary.TButton', background=[('active', C['accent2'])])
        st.configure('Ghost.TButton', background=C['bg'], foreground=C['text2'])
        st.map('Ghost.TButton', background=[('active', C['surface2'])])

        # 表格
        st.configure('Treeview', background=C['surface'],
                     fieldbackground=C['surface'], foreground=C['text'],
                     rowheight=40, borderwidth=0)
        st.configure('Treeview.Heading', background=C['surface2'],
                     foreground=C['text2'],
                     font=('Microsoft YaHei UI', 11, 'bold'),
                     relief='flat', padding=(0, 12))
        st.map('Treeview.Heading', background=[('active', C['border'])])
        st.map('Treeview', background=[('selected', C['sel'])])

        # 输入框
        st.configure('TEntry', fieldbackground=C['surface'],
                     foreground=C['text'], borderwidth=1,
                     insertcolor=C['text'], padding=12)
        st.configure('TCombobox', fieldbackground=C['surface'],
                     foreground=C['text'], background=C['surface'],
                     borderwidth=1, padding=10)

        # 进度条
        st.configure('TProgressbar', background=C['accent'],
                     troughcolor=C['surface2'], borderwidth=0)

        # 滚动条
        st.configure('Vertical.TScrollbar', background=C['surface2'],
                     troughcolor=C['bg'], borderwidth=0, arrowsize=16)
        st.map('Vertical.TScrollbar', background=[('active', C['border'])])

    # ============================================================ 布局
    def _build(self):
        # ---------- 顶部标题区 ----------
        self.header = ttk.Frame(self.root)
        self.header.pack(fill='x')

        ttk.Label(self.header, text='Epic 库中文化工具',
                  style='Title.TLabel').pack(anchor='w')
        ttk.Label(self.header, text='把 Epic 游戏库里的英文名换成中文',
                  style='Subtitle.TLabel').pack(anchor='w', pady=(6, 0))

        # ---------- 统计卡片 ----------
        self.stats = ttk.Frame(self.root)
        self.stats.pack(fill='x')

        self.stat_cards = {}
        self.stat_card_frames = []
        stat_items = [
            ('total', '库内条目'),
            ('zh', '已汉化'),
            ('mixed', '中英混写'),
            ('en', '纯英文'),
        ]
        for i, (key, label) in enumerate(stat_items):
            # 四张卡片等宽排列，窗口缩小时一起收窄
            self.stats.columnconfigure(i, weight=1, uniform='stat')
            card = ttk.Frame(self.stats, style='TFrame')
            card.grid(row=0, column=i, sticky='nsew',
                      padx=(0, 16 if i < len(stat_items) - 1 else 0))
            self.stat_card_frames.append(card)

            v = tk.StringVar(value='-')
            self.stat_cards[key] = v
            ttk.Label(card, textvariable=v,
                      style='StatNum.TLabel').pack(anchor='w')
            ttk.Label(card, text=label,
                      style='StatLabel.TLabel').pack(anchor='w', pady=(6, 0))

        # ---------- 工具栏（用 grid 排列，搜索框和空白列可伸缩） ----------
        self.toolbar = ttk.Frame(self.root)
        self.toolbar.pack(fill='x')

        search_frame = ttk.Frame(self.toolbar)
        search_frame.grid(row=0, column=0, sticky='we', padx=(0, 12))

        ttk.Label(search_frame, text='🔍', style='Sub.TLabel').pack(side='left')
        self.q = tk.StringVar()
        self.q.trace_add('write', lambda *a: self.apply_filter())
        self.search_entry = ttk.Entry(search_frame, textvariable=self.q,
                                      width=28)
        self.search_entry.pack(side='left', fill='x', expand=True,
                               padx=(8, 0))

        # 筛选
        ttk.Label(self.toolbar, text='状态', style='Sub.TLabel').grid(
            row=0, column=1, sticky='w', padx=(0, 8))
        self.flt = tk.StringVar(value='全部')
        self.cb_status = ttk.Combobox(
            self.toolbar, textvariable=self.flt, width=12, state='readonly',
            values=['全部', '未汉化', '纯英文', '中英混写', '已汉化'])
        self.cb_status.grid(row=0, column=2, sticky='w', padx=(0, 14))
        self.cb_status.bind('<<ComboboxSelected>>',
                            lambda e: self.apply_filter())

        ttk.Label(self.toolbar, text='类型', style='Sub.TLabel').grid(
            row=0, column=3, sticky='w', padx=(0, 8))
        self.kf = tk.StringVar(value='全部类型')
        self.cb_kind = ttk.Combobox(
            self.toolbar, textvariable=self.kf, width=12, state='readonly',
            values=['全部类型', '游戏', 'DLC', '附加内容', '引擎'])
        self.cb_kind.grid(row=0, column=4, sticky='w', padx=(0, 14))
        self.cb_kind.bind('<<ComboboxSelected>>',
                          lambda e: self.apply_filter())

        self.count = ttk.Label(self.toolbar, text='', style='Sub.TLabel')
        self.count.grid(row=0, column=5, sticky='w', padx=(0, 12))

        # 右侧按钮
        ttk.Button(self.toolbar, text='导出清单', style='Ghost.TButton',
                   command=self.export_list).grid(row=0, column=6,
                                                  padx=(0, 8))
        ttk.Button(self.toolbar, text='刷新', style='Ghost.TButton',
                   command=self.refresh).grid(row=0, column=7)

        self.toolbar.columnconfigure(0, weight=3)
        self.toolbar.columnconfigure(5, weight=1)

        # ---------- 表格区 ----------
        self.table_frame = ttk.Frame(self.root)
        self.table_frame.pack(fill='both', expand=True)

        cols = ('status', 'kind', 'title', 'zh')
        # height 设小一点，让表格只占“请求高度”，剩余空间由 expand 填满，
        # 窗口变矮时先压缩表格，不会把下面的按钮挤出去。
        self.tree = ttk.Treeview(self.table_frame, columns=cols,
                                 show='headings', selectmode='browse',
                                 height=2)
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

        vs = ttk.Scrollbar(self.table_frame, orient='vertical',
                           command=self.tree.yview)
        self.tree.configure(yscrollcommand=vs.set)
        self.tree.pack(side='left', fill='both', expand=True)
        vs.pack(side='right', fill='y')

        self.tree.bind('<Double-1>', lambda e: self.edit_selected())
        self.tree.bind('<Return>', lambda e: self.edit_selected())
        self.tree.bind('<<TreeviewSelect>>', lambda e: self.on_select())

        # ---------- 编辑区 ----------
        self.edit_frame = ttk.Frame(self.root)
        self.edit_frame.pack(fill='x')

        self.edit_card = ttk.Frame(self.edit_frame, style='TFrame')
        self.edit_card.pack(fill='x')

        # 原名行
        ttk.Label(self.edit_card, text='原名', style='Sub.TLabel').grid(
            row=0, column=0, sticky='w')
        self.lbl_origin = ttk.Label(self.edit_card,
                                    text='（在上方选中一条）', style='TLabel')
        self.lbl_origin.grid(row=0, column=1, columnspan=3, sticky='w',
                             padx=(12, 0))

        # 中文名行
        ttk.Label(self.edit_card, text='中文名', style='Sub.TLabel').grid(
            row=1, column=0, sticky='w', pady=(10, 0))
        self.zh = tk.StringVar()
        self.ent = ttk.Entry(self.edit_card, textvariable=self.zh)
        self.ent.grid(row=1, column=1, sticky='we', padx=(12, 12),
                      pady=(10, 0))
        self.ent.bind('<Return>', lambda e: self.save_one())

        ttk.Button(self.edit_card, text='保存', style='Primary.TButton',
                   command=self.save_one).grid(row=1, column=2,
                                               pady=(10, 0), padx=(0, 10))
        ttk.Button(self.edit_card, text='恢复原名', style='Ghost.TButton',
                   command=self.revert_one).grid(row=1, column=3,
                                                 pady=(10, 0))
        self.edit_card.columnconfigure(1, weight=1)

        # ---------- 底栏 ----------
        self.bottom = ttk.Frame(self.root)
        self.bottom.pack(fill='x')

        self.msg = ttk.Label(self.bottom, text='就绪', style='Sub.TLabel')
        self.prog = ttk.Progressbar(self.bottom, mode='determinate',
                                    length=200)

        # 先 pack 右侧按钮，保证窗口缩小时优先保留按钮，状态文字可被压缩
        ttk.Button(self.bottom, text='一键汉化并重启 Epic',
                   style='Primary.TButton',
                   command=self.apply_all).pack(side='right')
        ttk.Button(self.bottom, text='仅写入（不启动）',
                   style='Ghost.TButton',
                   command=lambda: self.apply_all(launch=False)).pack(
                       side='right', padx=(0, 10))
        ttk.Button(self.bottom, text='还原备份', style='Ghost.TButton',
                   command=self.restore).pack(side='right', padx=(0, 10))
        self.prog.pack(side='right', padx=(0, 16))
        self.msg.pack(side='left', fill='x', expand=True)

    # ============================================================ 数据
    def say(self, text):
        self.msg.configure(text=text)

    def refresh(self):
        if self.busy:
            return
        self.say('正在读取 Epic 缓存…')

        def work():
            rows = core.read_all()
            table = core.full_table()
            self.root.after(0, lambda: self._after_read(rows, table))

        threading.Thread(target=work, daemon=True).start()

    def _after_read(self, rows, table):
        self.rows = []
        # 已写入缓存的条目在界面里显示的是中文标题，但词表仍以英文原名为键；
        # 反向映射出英文键，保证编辑/还原手动译名时能命中同一词条。
        rev = {}
        for en, zh in table.items():
            if zh:
                rev.setdefault(zh, en)
        for r in rows:
            t = r['title']
            source = r.get('source') or (t if t in table else rev.get(t))
            if source is None:
                lt = r.get('libTitle', '')
                source = lt if lt in table else (rev.get(lt) or t)
            zh = table.get(source, '')
            if not zh and core.has_cn(t):
                # 官方中文标题（无法反查英文键）直接显示当前中文名
                zh = t
            self.rows.append({
                'key': r.get('key', ''),
                'title': t,
                'source': source,
                'status': core.status_of(t),
                'zh': zh,
                'kind': r.get('kind', 'game'),
            })
        self.apply_filter()
        n = {'total': len(self.rows)}
        for k in ('zh', 'mixed', 'en'):
            n[k] = sum(1 for r in self.rows if r['status'] == k)
        for k, v in self.stat_cards.items():
            v.set(str(n[k]))
        self.say('读取完成')

    def apply_filter(self):
        q = self.q.get().strip().lower()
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
        self.lbl_origin.configure(text=r['title'])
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
        r['zh'] = core.load_base_table().get(source, '')
        self.say(f'已恢复：{source}')
        self.apply_filter()

    # ============================================================ 应用
    def apply_all(self, launch=True):
        if self.busy:
            return
        if core.epic_running():
            if not messagebox.askyesno(
                    '需要关闭 Epic',
                    '写入前必须完全退出 Epic。\n\n现在自动关闭并继续？'):
                return
            self.say('正在关闭 Epic…')
            self.root.update_idletasks()
            core.close_epic()

        self.busy = True
        self.prog['value'] = 0
        self.say('正在写入缓存…')

        def work():
            try:
                n, missed, bk = core.apply_to_cache(
                    progress=lambda i, t: self.root.after(
                        0, lambda i=i, t=t: self.prog.configure(
                            value=i * 100 / t)))
                self.root.after(0, lambda: self._after_apply(n, missed, bk,
                                                             launch))
            except Exception as ex:
                self.root.after(0, lambda: self._fail(str(ex)))

        threading.Thread(target=work, daemon=True).start()

    def _after_apply(self, n, missed, bk, launch):
        self.busy = False
        self.prog['value'] = 100
        if launch:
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
        bks = core.list_backups()
        if not bks:
            messagebox.showinfo('提示', '还没有任何备份')
            return
        names = [os.path.basename(b) for b in bks[:10]]
        dlg = tk.Toplevel(self.root)
        dlg.title('还原备份')
        dlg.transient(self.root)
        dlg.grab_set()
        dlg.configure(bg=C['bg'])
        ttk.Label(dlg, text='选择要还原的备份（按时间倒序）',
                  padding=(32, 28, 32, 20)).pack(anchor='w')
        lb = tk.Listbox(dlg, bg=C['surface'], fg=C['text'], borderwidth=0,
                        highlightthickness=0, font=('Consolas', 11),
                        activestyle='none', selectbackground=C['sel'])
        for nm in names:
            lb.insert('end', '  ' + nm)
        lb.pack(fill='both', expand=True, padx=32, pady=(0, 24))
        lb.selection_set(0)

        def ok():
            i = lb.curselection()
            if not i:
                return
            if core.epic_running():
                messagebox.showwarning('提示', '请先完全退出 Epic', parent=dlg)
                return
            ok_, msg = core.restore_backup(bks[i[0]])
            dlg.destroy()
            messagebox.showinfo('还原', msg)
            self.refresh()

        bt = ttk.Frame(dlg, padding=(32, 0, 32, 28))
        bt.pack(fill='x')
        ttk.Button(bt, text='取消', style='Ghost.TButton',
                   command=dlg.destroy).pack(side='right')
        ttk.Button(bt, text='还原', style='Primary.TButton',
                   command=ok).pack(side='right', padx=(0, 12))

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
            fp.write('# 填上中文名后贴进 src/epic_names_cn.py\n\n')
            for r in todo:
                fp.write(f'    "{r["title"]}": "",\n')
        self.say(f'已导出 {len(todo)} 项')
        messagebox.showinfo('完成', f'已导出 {len(todo)} 项')


def main():
    root = tk.Tk()
    try:
        root.iconbitmap(default='')
    except Exception:
        pass
    App(root)
    root.mainloop()


if __name__ == '__main__':
    main()
