# -*- coding: utf-8 -*-
"""
LibCN 词表维护工具（独立工具，不随主程序打包发布）

运行：
    python tools/names_tool.py

功能：
  - 查看 / 搜索 / 筛选内置词表（src/libcn_names_cn.py 的 NAMES_CN）
  - 新增、修改、删除词条，校验重复与归一化冲突
  - 从「未匹配清单.txt」批量导入待翻译条目
  - 保存时同步写回 src/libcn_names_cn.py（删除时同时清理 popular_names.py），
    并调用 export_names.py 重新生成 data/names.json
"""
import ast
import importlib
import json
import os
import re
import subprocess
import sys
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, 'src')
if SRC not in sys.path:
    sys.path.insert(0, SRC)

import customtkinter as ctk

FONT = 'Microsoft YaHei UI'
ctk.set_appearance_mode('light')

# 与主程序一致的蓝白配色
C = {
    'bg': '#f4f6fa',
    'surface': '#ffffff',
    'surface2': '#f1f3f5',
    'border': '#e6e9ef',
    'text': '#212529',
    'text2': '#6c757d',
    'text3': '#adb5bd',
    'accent': '#4dabf7',
    'accent2': '#339af0',
    'success': '#40c057',
    'warning': '#fab005',
    'danger': '#fa5252',
    'num_zh': '#2f9e44',
    'num_missing': '#e8590c',
    'num_same': '#868e96',
    'tag_missing': '#fff5f5',
    'tag_same': '#fff9db',
    'sel': '#d0ebff',
    'ghost_hover': '#e9ecef',
}

NAMES_FILE = os.path.join(SRC, 'libcn_names_cn.py')
POPULAR_FILE = os.path.join(SRC, 'popular_names.py')
EXPORT_SCRIPT = os.path.join(ROOT, 'export_names.py')

# 词表条目行：键可以是双引号或单引号（少数带英文双引号的标题用单引号），值为双引号
ENTRY_RE = re.compile(
    r'^\s*("(?:[^"\\]|\\.)*"|\'(?:[^\'\\]|\\.)*\')\s*:\s*'
    r'("(?:[^"\\]|\\.)*")\s*,\s*$')

PAGE_SIZE = 200


def _decode_literal(lit):
    return ast.literal_eval(lit)


def _encode_literal(s):
    # json 字符串就是合法的 Python 双引号字符串字面量
    return json.dumps(str(s), ensure_ascii=False)


def parse_table_block(path, var_name):
    """解析源码文件里的 xxx = { ... } 字典块。

    返回 (lines, start, end, entries)：
      lines   按行保留换行符的列表
      start   字典声明所在行下标
      end     字典结束 } 所在行下标
      entries {key: {'idx': 行下标, 'value': 值}}
    """
    raw = open(path, 'r', encoding='utf-8', newline='').read()
    lines = raw.splitlines(keepends=True)
    start = None
    for i, line in enumerate(lines):
        if line.strip() == var_name + ' = {':
            start = i
            break
    if start is None:
        raise ValueError('找不到 %s 字典定义' % var_name)
    end = None
    for i in range(start + 1, len(lines)):
        if lines[i].rstrip('\r\n') == '}':
            end = i
            break
    if end is None:
        raise ValueError('找不到 %s 字典的结束大括号' % var_name)
    entries = {}
    for i in range(start + 1, end):
        body = lines[i].rstrip('\r\n')
        stripped = body.strip()
        if not stripped or stripped.startswith('#'):
            continue
        m = ENTRY_RE.match(body)
        if not m:
            continue
        key = _decode_literal(m.group(1))
        val = _decode_literal(m.group(2))
        entries[key] = {'idx': i, 'value': val}
    return lines, start, end, entries


def _line_ending(lines, idx):
    line = lines[idx]
    if line.endswith('\r\n'):
        return '\r\n'
    return '\n'


def rewrite_table_block(path, var_name, updates=None, deletions=None,
                        additions=None):
    """只改动变化的行，保留注释与原有顺序。"""
    updates = updates or {}
    deletions = set(deletions or ())
    additions = additions or {}
    lines, start, end, entries = parse_table_block(path, var_name)
    eol = _line_ending(lines, start)
    # 同一个键可能有多行（popular_names.py 历史遗留重复键），删除时全部删掉
    key_lines = {}
    for i in range(start + 1, end):
        m = ENTRY_RE.match(lines[i].rstrip('\r\n'))
        if m:
            key_lines.setdefault(_decode_literal(m.group(1)), []).append(i)
    removed = set()
    for key in deletions:
        idxs = key_lines.get(key)
        if not idxs:
            continue
        for idx in idxs:
            lines[idx] = None
        removed.add(key)
    for key, val in updates.items():
        info = entries.get(key)
        if not info or key in removed:
            continue
        lines[info['idx']] = '    %s: %s,%s' % (
            _encode_literal(key), _encode_literal(val), eol)
    new_lines = []
    for key in sorted(additions, key=lambda x: x.lower()):
        new_lines.append('    %s: %s,%s' % (
            _encode_literal(key), _encode_literal(additions[key]), eol))
    out = []
    for i, line in enumerate(lines):
        if line is None:
            continue
        if i == end:
            out.extend(new_lines)
        out.append(line)
    text = ''.join(out)
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8', newline='') as fp:
        fp.write(text)
    os.replace(tmp, path)


def _parse_import_keys(path):
    """解析未匹配清单.txt，返回 [(key, value), ...]"""
    out = []
    pat = re.compile(r'^\s*"((?:[^"\\]|\\.)*)"\s*:\s*"((?:[^"\\]|\\.)*)"\s*,?\s*$')
    with open(path, 'r', encoding='utf-8', errors='replace') as fp:
        for line in fp:
            m = pat.match(line.rstrip('\r\n'))
            if not m:
                continue
            try:
                key = _decode_literal('"' + m.group(1) + '"')
                val = _decode_literal('"' + m.group(2) + '"')
            except Exception:
                continue
            if key.strip():
                out.append((key, val))
    return out


class NamesTool:
    def __init__(self, root):
        self.root = root
        self.root.title('LibCN 词表维护工具')
        self.root.configure(fg_color=C['bg'])
        self.root.geometry('1160x780')
        self.root.minsize(960, 660)

        self.table = {}          # 英文原名 -> 中文名（内存中的完整词表）
        self.popular = set()     # 存在于 popular_names.py 的键（用于显示来源）
        self.filtered = []
        self.page = 0
        self.sort_key = 'en'
        self.sort_desc = False
        self.editing_key = None
        self.dirty = False
        self.page_items = []

        self._init_fonts()
        self._style_tree()
        self._build()
        self._load()
        self.root.bind('<Control-s>', lambda _e: self.save_all())
        self.root.bind('<F5>', lambda _e: self.reload())
        self.root.protocol('WM_DELETE_WINDOW', self.on_close)

    # ------------------------------------------------------------ 初始化
    def _init_fonts(self):
        self.fonts = {
            'title': ctk.CTkFont(family=FONT, size=24, weight='bold'),
            'subtitle': ctk.CTkFont(family=FONT, size=11),
            'stat_num': ctk.CTkFont(family=FONT, size=26, weight='bold'),
            'stat_label': ctk.CTkFont(family=FONT, size=10),
            'base': ctk.CTkFont(family=FONT, size=11),
            'button': ctk.CTkFont(family=FONT, size=11),
            'primary': ctk.CTkFont(family=FONT, size=11, weight='bold'),
            'section': ctk.CTkFont(family=FONT, size=12, weight='bold'),
        }

    def _style_tree(self):
        style = ttk.Style()
        try:
            style.theme_use('clam')
        except Exception:
            pass
        style.configure('Names.Treeview',
                        background=C['surface'],
                        fieldbackground=C['surface'],
                        foreground=C['text'],
                        rowheight=32, font=(FONT, 10),
                        borderwidth=0)
        style.configure('Names.Treeview.Heading',
                        background=C['surface2'],
                        foreground=C['text2'],
                        font=(FONT, 10, 'bold'),
                        relief='flat', padding=(8, 7))
        style.map('Names.Treeview',
                  background=[('selected', C['sel'])],
                  foreground=[('selected', C['text'])])
        style.map('Names.Treeview.Heading',
                  background=[('active', C['border'])])

    def _ghost_btn(self, parent, text, command, danger=False, width=None):
        kw = {}
        if width:
            kw['width'] = width
        return ctk.CTkButton(
            parent, text=text, command=command,
            font=self.fonts['button'], height=34, corner_radius=8,
            fg_color=C['surface'], hover_color=C['ghost_hover'],
            border_width=1, border_color=C['border'],
            text_color=C['danger'] if danger else C['text'], **kw)

    def _primary_btn(self, parent, text, command, width=None):
        kw = {}
        if width:
            kw['width'] = width
        return ctk.CTkButton(
            parent, text=text, command=command,
            font=self.fonts['primary'], height=34, corner_radius=8,
            fg_color=C['accent'], hover_color=C['accent2'],
            text_color='#ffffff', **kw)

    def _build(self):
        root = self.root
        root.grid_columnconfigure(0, weight=1)
        root.grid_rowconfigure(3, weight=1)

        # ---- 顶部标题栏
        head = ctk.CTkFrame(root, fg_color='transparent')
        head.grid(row=0, column=0, sticky='ew', padx=28, pady=(20, 10))
        head.grid_columnconfigure(0, weight=1)
        left = ctk.CTkFrame(head, fg_color='transparent')
        left.grid(row=0, column=0, sticky='w')
        ctk.CTkLabel(left, text='词表维护', font=self.fonts['title'],
                     text_color=C['text']).pack(anchor='w')
        ctk.CTkLabel(
            left, text='维护共享词表：编辑 src/libcn_names_cn.py 并重新导出 data/names.json',
            font=self.fonts['subtitle'], text_color=C['text2']).pack(
            anchor='w', pady=(2, 0))
        right = ctk.CTkFrame(head, fg_color='transparent')
        right.grid(row=0, column=1, sticky='e')
        self._ghost_btn(right, '重新载入', self.reload).pack(
            side='left', padx=(0, 8))
        self._ghost_btn(right, '导入未匹配清单', self.import_unmatched).pack(
            side='left', padx=(0, 8))
        self._primary_btn(right, '保存并导出', self.save_all, width=118).pack(
            side='left')

        # ---- 统计卡片
        stats = ctk.CTkFrame(root, fg_color='transparent')
        stats.grid(row=1, column=0, sticky='ew', padx=28, pady=(0, 12))
        for i in range(4):
            stats.grid_columnconfigure(i, weight=1, uniform='stat')
        self.stat_labels = {}
        cards = [
            ('total', '总词条', C['accent']),
            ('translated', '已翻译', C['num_zh']),
            ('missing', '待翻译（空值）', C['num_missing']),
            ('same', '与英文相同', C['num_same']),
        ]
        for i, (key, label, color) in enumerate(cards):
            card = ctk.CTkFrame(stats, fg_color=C['surface'],
                                border_width=1, border_color=C['border'],
                                corner_radius=12)
            card.grid(row=0, column=i, sticky='ew',
                      padx=(0 if i == 0 else 10, 0))
            num = ctk.CTkLabel(card, text='0', font=self.fonts['stat_num'],
                               text_color=color, anchor='w')
            num.pack(anchor='w', padx=18, pady=(10, 0))
            ctk.CTkLabel(card, text=label, font=self.fonts['stat_label'],
                         text_color=C['text2'], anchor='w').pack(
                anchor='w', padx=18, pady=(0, 10))
            self.stat_labels[key] = num

        # ---- 搜索 / 筛选工具栏
        bar = ctk.CTkFrame(root, fg_color='transparent')
        bar.grid(row=2, column=0, sticky='ew', padx=28, pady=(0, 10))
        self.search_var = tk.StringVar()
        self.entry_search = ctk.CTkEntry(
            bar, textvariable=self.search_var, width=340, height=34,
            corner_radius=8, border_width=1, border_color=C['border'],
            fg_color=C['surface'], text_color=C['text'],
            placeholder_text='搜索英文名 / 中文名…',
            font=self.fonts['base'])
        self.entry_search.pack(side='left')
        self.search_var.trace_add('write', lambda *_: self.on_filter_change())
        self.filter_var = tk.StringVar(value='全部')
        self.opt_filter = ctk.CTkOptionMenu(
            bar, values=['全部', '已翻译', '待翻译', '与英文相同', '热门来源'],
            variable=self.filter_var, width=130, height=34,
            corner_radius=8, fg_color=C['surface'],
            button_color=C['surface2'], button_hover_color=C['border'],
            text_color=C['text'], dropdown_fg_color=C['surface'],
            dropdown_text_color=C['text'],
            dropdown_hover_color=C['sel'],
            font=self.fonts['base'], command=lambda _v: self.on_filter_change())
        self.opt_filter.pack(side='left', padx=(10, 0))
        self._ghost_btn(bar, '＋ 新增词条', self.start_add).pack(
            side='left', padx=(10, 0))
        self.lbl_count = ctk.CTkLabel(
            bar, text='', font=self.fonts['base'], text_color=C['text2'])
        self.lbl_count.pack(side='right')

        # ---- 表格卡片
        table_card = ctk.CTkFrame(root, fg_color=C['surface'],
                                  border_width=1, border_color=C['border'],
                                  corner_radius=12)
        table_card.grid(row=3, column=0, sticky='nsew', padx=28, pady=(0, 10))
        table_card.grid_columnconfigure(0, weight=1)
        table_card.grid_rowconfigure(0, weight=1)
        cols = ('en', 'zh', 'status', 'source')
        self.tree = ttk.Treeview(
            table_card, columns=cols, show='headings',
            style='Names.Treeview', selectmode='browse')
        heads = {
            'en': ('英文原名', 430, 'w'),
            'zh': ('中文名', 380, 'w'),
            'status': ('状态', 100, 'center'),
            'source': ('来源', 90, 'center'),
        }
        for c in cols:
            text, width, anchor = heads[c]
            self.tree.heading(c, text=text,
                              command=lambda c=c: self.sort_by(c))
            self.tree.column(c, width=width, anchor=anchor,
                             stretch=(c in ('en', 'zh')))
        self.tree.tag_configure('missing', background=C['tag_missing'])
        self.tree.tag_configure('same', background=C['tag_same'])
        self.tree.grid(row=0, column=0, sticky='nsew', padx=(8, 0), pady=8)
        sb = ttk.Scrollbar(table_card, orient='vertical',
                           command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        sb.grid(row=0, column=1, sticky='ns', padx=(0, 8), pady=8)
        self.tree.bind('<Double-1>', self.on_double_click)
        self.tree.bind('<<TreeviewSelect>>', self.on_select_row)

        # ---- 分页条
        page_bar = ctk.CTkFrame(table_card, fg_color='transparent')
        page_bar.grid(row=1, column=0, columnspan=2, sticky='ew',
                      padx=14, pady=(0, 10))
        self.lbl_page_info = ctk.CTkLabel(
            page_bar, text='', font=self.fonts['base'],
            text_color=C['text2'])
        self.lbl_page_info.pack(side='left')
        self.btn_next = self._ghost_btn(page_bar, '下一页 →', self.next_page)
        self.btn_next.pack(side='right')
        self.lbl_page = ctk.CTkLabel(
            page_bar, text='', font=self.fonts['base'], text_color=C['text2'])
        self.lbl_page.pack(side='right', padx=10)
        self.btn_prev = self._ghost_btn(page_bar, '← 上一页', self.prev_page)
        self.btn_prev.pack(side='right')

        # ---- 编辑区
        edit_card = ctk.CTkFrame(root, fg_color=C['surface'],
                                 border_width=1, border_color=C['border'],
                                 corner_radius=12)
        edit_card.grid(row=4, column=0, sticky='ew', padx=28, pady=(0, 10))
        edit_card.grid_columnconfigure(1, weight=1)
        self.lbl_edit = ctk.CTkLabel(
            edit_card, text='编辑词条', font=self.fonts['section'],
            text_color=C['text'])
        self.lbl_edit.grid(row=0, column=0, columnspan=3, sticky='w',
                           padx=18, pady=(12, 8))
        self.key_var = tk.StringVar()
        self.val_var = tk.StringVar()
        ctk.CTkLabel(edit_card, text='英文原名', font=self.fonts['base'],
                     text_color=C['text2']).grid(
            row=1, column=0, sticky='w', padx=(18, 10), pady=(0, 8))
        self.entry_key = ctk.CTkEntry(
            edit_card, textvariable=self.key_var, height=34,
            corner_radius=8, border_width=1, border_color=C['border'],
            fg_color=C['surface2'], text_color=C['text'],
            font=self.fonts['base'])
        self.entry_key.grid(row=1, column=1, sticky='ew', pady=(0, 8))
        ctk.CTkLabel(edit_card, text='中文名', font=self.fonts['base'],
                     text_color=C['text2']).grid(
            row=1, column=2, sticky='w', padx=(14, 10), pady=(0, 8))
        self.entry_val = ctk.CTkEntry(
            edit_card, textvariable=self.val_var, height=34,
            corner_radius=8, border_width=1, border_color=C['border'],
            fg_color=C['surface2'], text_color=C['text'],
            font=self.fonts['base'])
        self.entry_val.grid(row=1, column=3, sticky='ew', padx=(0, 12), pady=(0, 8))
        edit_card.grid_columnconfigure(3, weight=1)
        self.entry_val.bind('<Return>', lambda _e: self.save_entry())
        self.entry_key.bind('<Return>', lambda _e: self.entry_val.focus_set())

        btns = ctk.CTkFrame(edit_card, fg_color='transparent')
        btns.grid(row=2, column=0, columnspan=4, sticky='ew',
                  padx=18, pady=(0, 8))
        self.btn_save_entry = self._primary_btn(
            btns, '保存词条', self.save_entry, width=104)
        self.btn_save_entry.pack(side='left')
        self._ghost_btn(btns, '清空编辑', self.clear_editor).pack(
            side='left', padx=(8, 0))
        self._ghost_btn(btns, '删除选中', self.delete_selected,
                        danger=True).pack(side='right')

        hint = ctk.CTkLabel(
            edit_card,
            text='双击表格行载入编辑；修改只在内存中，点右上角「保存并导出」才会写入源码并重新生成 data/names.json。',
            font=self.fonts['base'], text_color=C['text3'], anchor='w',
            justify='left', wraplength=1000)
        hint.grid(row=3, column=0, columnspan=4, sticky='w',
                  padx=18, pady=(0, 12))

        # ---- 状态栏
        self.status_var = tk.StringVar(value='就绪')
        ctk.CTkLabel(root, textvariable=self.status_var,
                     font=self.fonts['base'], text_color=C['text2'],
                     anchor='w').grid(row=5, column=0, sticky='ew',
                                      padx=28, pady=(0, 14))

    # ------------------------------------------------------------ 数据加载
    def _load(self):
        import libcn_names_cn
        import popular_names
        importlib.reload(popular_names)
        importlib.reload(libcn_names_cn)
        self.table = dict(libcn_names_cn.NAMES_CN)
        self.popular = set(popular_names.POPULAR.keys())
        self._loaded_keys = set(self.table)
        self.dirty = False
        self.page = 0
        self.editing_key = None
        self.clear_editor()
        self.refresh()

    def reload(self):
        if self.dirty:
            if not messagebox.askyesno(
                    '重新载入', '当前有未保存的修改，确定放弃并重新载入？'):
                return
        self._load()
        self.set_status('已重新载入词表（%d 条）' % len(self.table))

    # ------------------------------------------------------------ 过滤与渲染
    def set_status(self, msg):
        self.status_var.set(msg)

    def _status_of(self, key, val):
        if not str(val).strip():
            return '待翻译'
        if val == key:
            return '与英文相同'
        return '已翻译'

    def on_filter_change(self):
        self.page = 0
        self.refresh()

    def refresh(self):
        q = self.search_var.get().strip().lower()
        f = self.filter_var.get()
        rows = []
        for k, v in self.table.items():
            st = self._status_of(k, v)
            if f == '已翻译' and st != '已翻译':
                continue
            if f == '待翻译' and st != '待翻译':
                continue
            if f == '与英文相同' and st != '与英文相同':
                continue
            if f == '热门来源' and k not in self.popular:
                continue
            if q and q not in k.lower() and q not in str(v).lower():
                continue
            rows.append((k, v, st, '热门' if k in self.popular else '内置'))
        order = {'en': 0, 'zh': 1, 'status': 2, 'source': 3}
        k = self.sort_key
        if k == 'en':
            rows.sort(key=lambda r: r[0].lower(), reverse=self.sort_desc)
        elif k == 'zh':
            rows.sort(key=lambda r: str(r[1]).lower(), reverse=self.sort_desc)
        elif k == 'status':
            rows.sort(key=lambda r: (r[2], r[0].lower()),
                      reverse=self.sort_desc)
        else:
            rows.sort(key=lambda r: (r[3], r[0].lower()),
                      reverse=self.sort_desc)
        self.filtered = rows
        total_pages = max(1, (len(rows) + PAGE_SIZE - 1) // PAGE_SIZE)
        if self.page >= total_pages:
            self.page = total_pages - 1
        start = self.page * PAGE_SIZE
        page_rows = rows[start:start + PAGE_SIZE]
        self.page_items = page_rows
        self.tree.delete(*self.tree.get_children())
        for i, (key, val, st, src) in enumerate(page_rows):
            tag = ''
            if st == '待翻译':
                tag = 'missing'
            elif st == '与英文相同':
                tag = 'same'
            self.tree.insert('', 'end', iid=str(i),
                             values=(key, val, st, src), tags=(tag,))
        self.lbl_count.configure(text='共 %d 条' % len(rows))
        if rows:
            self.lbl_page_info.configure(
                text='显示 %d–%d / %d' % (start + 1, start + len(page_rows),
                                          len(rows)))
        else:
            self.lbl_page_info.configure(text='没有匹配的词条')
        self.lbl_page.configure(text='第 %d / %d 页' % (self.page + 1, total_pages))
        self.btn_prev.configure(
            state='normal' if self.page > 0 else 'disabled')
        self.btn_next.configure(
            state='normal' if self.page < total_pages - 1 else 'disabled')
        self._update_stats()
        self._update_title()

    def _update_stats(self):
        total = len(self.table)
        missing = sum(1 for v in self.table.values() if not str(v).strip())
        same = sum(1 for k, v in self.table.items()
                   if str(v).strip() and v == k)
        translated = total - missing - same
        self.stat_labels['total'].configure(text=str(total))
        self.stat_labels['translated'].configure(text=str(translated))
        self.stat_labels['missing'].configure(text=str(missing))
        self.stat_labels['same'].configure(text=str(same))

    def _update_title(self):
        mark = ' *' if self.dirty else ''
        self.root.title('LibCN 词表维护工具' + mark)

    def sort_by(self, col):
        if self.sort_key == col:
            self.sort_desc = not self.sort_desc
        else:
            self.sort_key = col
            self.sort_desc = False
        self.refresh()

    def prev_page(self):
        if self.page > 0:
            self.page -= 1
            self.refresh()

    def next_page(self):
        total_pages = max(1, (len(self.filtered) + PAGE_SIZE - 1) // PAGE_SIZE)
        if self.page < total_pages - 1:
            self.page += 1
            self.refresh()

    # ------------------------------------------------------------ 编辑
    def clear_editor(self):
        self.editing_key = None
        self.key_var.set('')
        self.val_var.set('')
        self.lbl_edit.configure(text='新增词条')
        self.btn_save_entry.configure(text='添加到词表')

    def start_add(self):
        self.clear_editor()
        self.tree.selection_remove(self.tree.selection())
        self.entry_key.focus_set()

    def on_select_row(self, _event=None):
        sel = self.tree.selection()
        if not sel:
            return
        idx = int(sel[0])
        if idx >= len(self.page_items):
            return
        key, val, _st, _src = self.page_items[idx]
        self.editing_key = key
        self.key_var.set(key)
        self.val_var.set(val)
        self.lbl_edit.configure(text='编辑词条：' + key)
        self.btn_save_entry.configure(text='保存修改')

    def on_double_click(self, _event=None):
        self.on_select_row()
        self.entry_val.focus_set()
        self.entry_val.select_range(0, 'end')

    def _canon(self, s):
        try:
            import libcn_core as core
            return core.canon_name(s)
        except Exception:
            return s.strip().lower()

    def save_entry(self):
        key = self.key_var.get().strip()
        val = self.val_var.get().strip()
        if not key:
            messagebox.showwarning('提示', '英文原名不能为空')
            return
        old = self.editing_key
        if old is not None and old != key and key in self.table:
            if not messagebox.askyesno(
                    '重名', '词条 “%s” 已存在，是否用当前内容覆盖？' % key):
                return
        if old is None and key in self.table:
            if not messagebox.askyesno(
                    '已存在', '词条 “%s” 已存在（当前译名：%s），是否覆盖？'
                    % (key, self.table[key] or '（空）')):
                return
        # 归一化后同名提醒（只提醒，不阻止）
        c = self._canon(key)
        conflict = None
        for k2 in self.table:
            if k2 == key or (old is not None and k2 == old):
                continue
            if self._canon(k2) == c:
                conflict = k2
                break
        if conflict:
            if not messagebox.askyesno(
                    '归一化冲突',
                    '该英文名与现有词条 “%s” 归一化后相同，\n'
                    '运行时可能互相覆盖，仍要保存吗？' % conflict):
                return
        if old is not None and old != key:
            del self.table[old]
            if old in self.popular:
                self.popular.discard(old)
        self.table[key] = val
        self.editing_key = key
        self.dirty = True
        self.lbl_edit.configure(text='编辑词条：' + key)
        self.btn_save_entry.configure(text='保存修改')
        self.refresh()
        self.set_status('已修改 “%s”，点右上角「保存并导出」写入文件' % key)

    def delete_selected(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo('提示', '先在表格里选中要删除的词条')
            return
        idx = int(sel[0])
        if idx >= len(self.page_items):
            return
        key = self.page_items[idx][0]
        if not messagebox.askyesno('删除词条',
                                   '确定从词表删除 “%s” 吗？' % key):
            return
        self.table.pop(key, None)
        self.popular.discard(key)
        if self.editing_key == key:
            self.clear_editor()
        self.dirty = True
        self.refresh()
        self.set_status('已删除 “%s”，点右上角「保存并导出」写入文件' % key)

    # ------------------------------------------------------------ 导入 / 保存
    def import_unmatched(self):
        path = filedialog.askopenfilename(
            title='选择未匹配清单.txt',
            filetypes=[('文本文件', '*.txt'), ('所有文件', '*.*')])
        if not path:
            return
        try:
            pairs = _parse_import_keys(path)
        except Exception as e:
            messagebox.showerror('导入失败', str(e))
            return
        added = 0
        existed = 0
        for key, val in pairs:
            if key in self.table:
                existed += 1
                continue
            self.table[key] = val
            added += 1
        if added:
            self.dirty = True
            self.filter_var.set('待翻译')
            self.page = 0
            self.refresh()
        self.set_status('已导入未匹配清单：新增 %d 条，已存在跳过 %d 条'
                        % (added, existed))
        messagebox.showinfo('导入完成',
                            '新增 %d 条，已存在跳过 %d 条' % (added, existed))

    def save_all(self):
        if not self.dirty:
            messagebox.showinfo('保存', '没有需要保存的修改')
            return
        missing = [k for k, v in self.table.items() if not str(v).strip()]
        if missing:
            if not messagebox.askyesno(
                    '仍有空值',
                    '还有 %d 条没有填写中文名（空值不会生效），\n仍要保存吗？'
                    % len(missing)):
                return
        try:
            self._write_sources()
        except Exception as e:
            messagebox.showerror('保存失败', '写入词表源文件失败：%s' % e)
            return
        self.dirty = False
        self._update_title()
        self.refresh()
        self.set_status('已写入源码并导出 data/names.json（共 %d 条）'
                        % len(self.table))
        messagebox.showinfo(
            '保存成功',
            '已更新：\n%s\n%s\n并重新生成 data/names.json（%d 条）'
            % (NAMES_FILE, POPULAR_FILE, len(self.table)))

    def _write_sources(self):
        # 读取旧表与旧文件内容（导出失败时可回滚）
        old_names_raw = open(NAMES_FILE, 'r', encoding='utf-8',
                             newline='').read()
        old_pop_raw = open(POPULAR_FILE, 'r', encoding='utf-8',
                           newline='').read()
        _lines, _s, _e, old_entries = parse_table_block(NAMES_FILE, 'NAMES_CN')
        old_table = {k: v['value'] for k, v in old_entries.items()}
        # 解析结果必须和载入时导入的完整词表一致，避免漏解析导致误删/重复键
        if set(old_table) != self._loaded_keys:
            raise RuntimeError('词表文件解析结果与模块导入不一致，已中止写入')
        updates = {}
        additions = {}
        deletions = set()
        for key, val in self.table.items():
            if key not in old_table:
                additions[key] = val
            elif old_table[key] != val:
                updates[key] = val
        for key in old_table:
            if key not in self.table:
                deletions.add(key)
        changed_names = bool(updates or additions or deletions)
        if changed_names:
            rewrite_table_block(NAMES_FILE, 'NAMES_CN',
                                updates=updates, deletions=deletions,
                                additions=additions)
        # popular_names.py 里同步删除被删掉的键，避免导出/合并时“复活”
        changed_pop = False
        if deletions:
            _pl, _ps, _pe, pop_entries = parse_table_block(
                POPULAR_FILE, 'POPULAR')
            pop_del = deletions & set(pop_entries)
            if pop_del:
                rewrite_table_block(POPULAR_FILE, 'POPULAR',
                                    deletions=pop_del)
                changed_pop = True
        # 调用 export_names.py 重新生成 data/names.json
        env = os.environ.copy()
        env['PYTHONIOENCODING'] = 'utf-8'
        res = subprocess.run(
            [sys.executable, EXPORT_SCRIPT], cwd=ROOT, env=env,
            capture_output=True, text=True, encoding='utf-8', errors='replace')
        if res.returncode != 0:
            # 回滚源文件
            with open(NAMES_FILE, 'w', encoding='utf-8', newline='') as fp:
                fp.write(old_names_raw)
            if changed_pop:
                with open(POPULAR_FILE, 'w', encoding='utf-8', newline='') as fp:
                    fp.write(old_pop_raw)
            raise RuntimeError((res.stderr or res.stdout or 'export_names.py 执行失败').strip()[:500])
        self._loaded_keys = set(self.table)

    def on_close(self):
        if self.dirty:
            if not messagebox.askyesno(
                    '退出', '有未保存的修改，确定直接退出吗？'):
                return
        self.root.destroy()


def main():
    root = ctk.CTk()
    NamesTool(root)
    root.mainloop()


if __name__ == '__main__':
    main()
