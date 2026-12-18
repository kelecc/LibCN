# -*- coding: utf-8 -*-
"""
Epic 库中文化 —— 核心层

名称来源（两级）：
  1. user_names.json   用户在图形工具里手动填的（最高优先，永久保存）
  2. epic_names_cn.py  内置词表（社区通行译名）
  未匹配的保持原文，并列入清单。

写入目标：
  catalog-cache.json   Epic 界面实际读的标题（全局）
  library-cache.json   库条目记录（分账号）
"""
import json
import os
import re
import shutil
import subprocess
import sys

import epiccn_update

HERE = os.path.dirname(os.path.abspath(__file__))
# 源码运行时项目根目录是 src 的上一级；
# PyInstaller(on edir) 运行时资源/配置/备份应位于 exe 同级目录，
# 而不是 _internal 目录。
if getattr(sys, 'frozen', False):
    ROOT = os.path.dirname(os.path.abspath(sys.executable))
else:
    ROOT = os.path.dirname(HERE)

BASE = os.path.expandvars(r'%LOCALAPPDATA%\com.epicgames.eglv2\cache\prod')
CATALOG = os.path.join(BASE, 'catalog-cache.json')
ACCOUNT_DIR = os.path.join(BASE, 'account')
USER_NAMES = os.path.join(ROOT, 'user_names.json')
BACKUP_ROOT = os.path.join(ROOT, 'backups')
SOURCE_MAP = os.path.join(ROOT, 'source_map.json')

# 这些英文词在中文语境里是通用的，不算"没翻译"
ALLOW_EN = {
    'dlc', 'rpg', 'vr', 'hd', 'fps', 'tps', 'ost', 'goty', 'remaster',
    'remastered', 'edition', 'complete', 'definitive', 'enhanced', 'plus',
    'pro', 'max', 'ultra', 'beta', 'demo', 'alpha', 'test', 'testing',
    'public', 'private', 'pack', 'bundle', 'collection', 'soundtrack',
    'art', 'book', 'standard', 'deluxe', 'premium', 'gold', 'silver',
    'simulator', 'sim', 'tycoon', 'idle', 'clicker', 'roguelike',
    'sandbox', 'survival', 'horror', 'puzzle', 'platformer', 'shooter',
    'of', 'the', 'and', 'in', 'on', 'to', 'a', 'an', 'for', 'with',
    'ii', 'iii', 'iv', 'vi', 'vii', 'viii', 'ix', 'xi', 'xii',
}


def find_library_cache():
    if os.path.isdir(ACCOUNT_DIR):
        for d in os.listdir(ACCOUNT_DIR):
            p = os.path.join(ACCOUNT_DIR, d, 'library-cache.json')
            if os.path.exists(p):
                return p
    return None


def epic_running():
    try:
        out = subprocess.run(
            ['tasklist', '/FI', 'IMAGENAME eq EpicGamesLauncher.exe'],
            capture_output=True, text=True, encoding='gbk', errors='replace')
        return 'EpicGamesLauncher.exe' in out.stdout
    except Exception:
        return False


def close_epic(wait=8):
    """只结束 Epic 自己的进程树，不再误杀其它程序的 WebView2 进程。"""
    subprocess.run(['taskkill', '/F', '/T', '/IM', 'EpicGamesLauncher.exe'],
                   capture_output=True)
    import time
    for _ in range(wait * 2):
        if not epic_running():
            return True
        time.sleep(0.5)
    return not epic_running()


# ------------------------------------------------------------ 判定

def has_cn(s):
    return any('\u4e00' <= c <= '\u9fff' for c in (s or ''))


def english_words(s):
    """返回标题里"需要翻译"的英文词（排除通用词）"""
    out = []
    for w in re.findall(r'[A-Za-z][A-Za-z0-9\']*', s or ''):
        if len(w) < 2:
            continue
        if w.lower() in ALLOW_EN:
            continue
        out.append(w)
    return out


def status_of(title):
    """'en' 纯英文 / 'mixed' 中英混写 / 'zh' 已汉化"""
    if not has_cn(title):
        return 'en'
    if english_words(title):
        return 'mixed'
    return 'zh'


# ------------------------------------------------------------ 类型

def kind_of(item):
    """
    根据条目的 categories / mainGameItem 判定类型：
      'game'   游戏本体
      'dlc'    DLC / 资料片 / 扩展包
      'extra'  原声带、设定集等数字附加内容
      'engine' 引擎（虚幻引擎等）
    """
    if not isinstance(item, dict):
        return 'game'
    cats = {x.get('path', '') for x in (item.get('categories') or [])}
    if 'engines' in cats or any(c.startswith('engines/') for c in cats):
        return 'engine'
    if 'addons' in cats:
        return 'dlc'
    if 'digitalextras' in cats:
        return 'extra'
    if item.get('mainGameItem'):
        return 'dlc'
    return 'game'


def kind_by_title(title):
    """按标题关键词兜底判定类型（library 条目没有 categories 字段时用）"""
    t = (title or '').lower()
    if any(k in t for k in ('soundtrack', 'ost', '原声')):
        return 'extra'
    if any(k in t for k in ('art book', '设定集', 'artbook')):
        return 'extra'
    if any(k in t for k in ('dlc', 'expansion', 'pack', '资料片', '扩展包',
                            '情景包', 'scenario')):
        return 'dlc'
    if 'unreal engine' in t or '虚幻引擎' in t:
        return 'engine'
    return 'game'


KIND_LABEL = {'game': '游戏', 'dlc': 'DLC', 'extra': '附加内容', 'engine': '引擎'}


# ------------------------------------------------------------ 词表

def load_base_table():
    from epic_names_cn import EPIC_CN
    return dict(EPIC_CN)


def load_user_table():
    if os.path.exists(USER_NAMES):
        try:
            return json.load(open(USER_NAMES, encoding='utf-8'))
        except Exception:
            return {}
    return {}


def save_user_table(d):
    with open(USER_NAMES, 'w', encoding='utf-8') as fp:
        json.dump(d, fp, ensure_ascii=False, indent=1)


def load_remote_table():
    """在线同步下来的词表（没有同步过时为空）"""
    try:
        return epiccn_update.load_remote_table()
    except Exception:
        return {}


def full_table():
    """合并词表：用户手动表 > 在线同步表 > 内置词表"""
    t = load_base_table()
    t.update(load_remote_table())
    t.update(load_user_table())
    return t


def _pair_key(pair, scope=''):
    if not pair:
        return ''
    return '%s|%s|%s' % (scope, pair[0], pair[1])


def load_source_map():
    """缓存条目 (namespace, id) -> 原始英文标题。

    缓存一旦写成中文，Epic 之后返回/保存的 title 都是中文；
    只有记住英文原名，用户再次修改手动译名时才能命中同一词条。
    """
    if os.path.exists(SOURCE_MAP):
        try:
            with open(SOURCE_MAP, encoding='utf-8') as fp:
                return json.load(fp)
        except Exception:
            return {}
    return {}


def save_source_map(d):
    tmp = SOURCE_MAP + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as fp:
        json.dump(d, fp, ensure_ascii=False, indent=1)
    os.replace(tmp, SOURCE_MAP)


# ------------------------------------------------------------ 读取

def read_catalog():
    """返回 catalog 全部条目：[{key, title, kind, pair}]"""
    if not os.path.exists(CATALOG):
        return []
    d = json.load(open(CATALOG, encoding='utf-8'))
    rows = []
    for k, node in d.get('items', {}).items():
        it = node.get('item') if isinstance(node, dict) else None
        if isinstance(it, dict) and it.get('title'):
            rows.append({'key': k, 'title': it['title'],
                         'kind': kind_of(it),
                         'pair': (it.get('namespace'), it.get('id'))})
    return rows


def read_all():
    """
    读取"我的库"，显示 Epic 里实际看到的名字。

    库 = library-cache.json（账号真正拥有的游戏）。
    但界面显示的标题来自 catalog-cache.json，所以按
    (namespaceId, itemId) 关联，用 catalog 的标题作为"当前名称"。
    """
    lib = find_library_cache()
    if not lib:
        return []

    # catalog 按 (namespace, id) 建索引
    cat_by_pair = {}
    for r in read_catalog():
        if r.get('pair'):
            cat_by_pair[r['pair']] = r

    rows = []
    seen = set()
    sources = load_source_map()
    known_sources = set(sources.values())
    table = full_table()
    rev = {}
    for en, zh in table.items():
        if zh:
            rev.setdefault(zh, en)
    try:
        d = json.load(open(lib, encoding='utf-8'))
    except Exception:
        return []

    for it in d.get('items', []):
        a = it.get('appId') or {}
        pair = (a.get('namespaceId'), a.get('itemId'))
        lib_title = it.get('title') or ''
        cat = cat_by_pair.get(pair)

        # Epic 显示的是 catalog 标题；没有则退回 library 标题
        title = cat['title'] if cat else lib_title
        # 用 (namespace, itemId) 去重，而不是用标题：
        # 不同游戏译成中文后可能同名，按标题去重会把它们吞掉。
        uniq = (a.get('namespaceId'), a.get('itemId'))
        if uniq == (None, None):
            uniq = it.get('relationshipId')
        if not title or uniq in seen:
            continue
        seen.add(uniq)
        cat_title = cat['title'] if cat else None
        source = (sources.get(_pair_key(pair, 'c'))
                  or sources.get(_pair_key(pair, 'l'))
                  or (cat_title if cat_title in table else None)
                  or rev.get(cat_title)
                  or (title if title in table else None)
                  or rev.get(title)
                  or (lib_title if lib_title in table else None)
                  or title)

        rows.append({
            'key': it.get('relationshipId') or '',
            'pair': pair,
            'title': title,
            'libTitle': lib_title,
            'source': source,
            'kind': cat['kind'] if cat else kind_by_title(title),
            'owned': it.get('owned', True),
        })
    return rows


# ------------------------------------------------------------ 写入

def _write_json(path, data):
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as fp:
        json.dump(data, fp, ensure_ascii=False)
    os.replace(tmp, path)


def apply_to_cache(table=None, progress=None):
    """
    把词表写进两个缓存文件。
    返回 (改写数, 未匹配列表, 备份目录)
    """
    if table is None:
        table = full_table()
    lib = find_library_cache()

    bkdir = backup_current()

    n = 0
    missed = []
    sources = load_source_map()
    changed_sources = False
    protected = set()

    def original_title(pair, title, scope):
        """推断条目的英文原名；已是中文且无法反查时返回 None。"""
        if title in table:
            return title
        key = _pair_key(pair, scope)
        if key and sources.get(key) in table:
            return sources[key]
        return None

    if os.path.exists(CATALOG):
        d = json.load(open(CATALOG, encoding='utf-8'))
        items = d.get('items', {})
        for k, node in items.items():
            it = node.get('item') if isinstance(node, dict) else None
            if not isinstance(it, dict):
                continue
            t = it.get('title')
            if not t:
                continue
            pair = (it.get('namespace'), it.get('id'))
            en = original_title(pair, t, 'c')
            if en is None:
                # 已是中文（官方译名或历史写入）且无法反查，保留不动；
                # 同一条目的 library 记录也不再用内置词表覆盖。
                if has_cn(t):
                    protected.add(pair)
                elif status_of(t) != 'zh':
                    missed.append(t)
                continue
            zh = table.get(en) if en else None
            if en:
                key = _pair_key(pair, 'c')
                if key and sources.get(key) != en:
                    sources[key] = en
                    changed_sources = True
            if zh and zh != t:
                it['title'] = zh
                n += 1
            elif not zh and status_of(t) != 'zh':
                missed.append(t)
        _write_json(CATALOG, d)
        if progress:
            progress(1, 2)

    if lib and os.path.exists(lib):
        d = json.load(open(lib, encoding='utf-8'))
        for it in d.get('items', []):
            t = it.get('title')
            if not t:
                continue
            a = it.get('appId') or {}
            pair = (a.get('namespaceId'), a.get('itemId'))
            if pair in protected:
                continue
            en = original_title(pair, t, 'l')
            zh = table.get(en) if en else None
            if en:
                key = _pair_key(pair, 'l')
                if key and sources.get(key) != en:
                    sources[key] = en
                    changed_sources = True
            if zh and zh != t:
                it['title'] = zh
                n += 1
        _write_json(lib, d)
        if progress:
            progress(2, 2)

    if changed_sources:
        save_source_map(sources)

    return n, sorted(set(missed)), bkdir


def backup_current():
    """备份当前两个缓存文件到 backups/ 目录，返回备份目录"""
    import time
    bkdir = os.path.join(BACKUP_ROOT, time.strftime('%Y%m%d_%H%M%S'))
    # 同一秒内连续写入时不能复用/覆盖已有备份，否则会把已汉化的缓存当成"原始备份"
    if os.path.exists(bkdir):
        i = 1
        while os.path.exists(f'{bkdir}_{i}'):
            i += 1
        bkdir = f'{bkdir}_{i}'
    os.makedirs(bkdir, exist_ok=True)
    for p in (CATALOG, find_library_cache()):
        if p and os.path.exists(p):
            shutil.copy2(p, os.path.join(bkdir, os.path.basename(p)))
    return bkdir


def list_backups():
    """返回备份目录列表（新的在前）"""
    if not os.path.isdir(BACKUP_ROOT):
        return []
    return sorted((os.path.join(BACKUP_ROOT, d) for d in os.listdir(BACKUP_ROOT)
                   if os.path.isdir(os.path.join(BACKUP_ROOT, d))), reverse=True)


def restore_backup(bkdir):
    """从备份目录还原缓存文件"""
    if epic_running():
        return False, 'Epic 正在运行，请先退出'
    n = 0
    for name, target in (('catalog-cache.json', CATALOG),
                         ('library-cache.json', find_library_cache())):
        src = os.path.join(bkdir, name)
        if os.path.exists(src) and target:
            shutil.copy2(src, target)
            n += 1
    return n > 0, f'已还原 {n} 个文件'


def launch_epic():
    """启动 Epic 客户端"""
    exe = os.path.expandvars(
        r'%LOCALAPPDATA%\Epic Games\Launcher\EpicGamesLauncher.exe')
    if not os.path.exists(exe):
        return False
    if getattr(sys, 'frozen', False):
        # PyInstaller onedir 会把 _internal 加进 PATH，子进程 Epic 若继承了这个 PATH，
        # 会加载并锁住我们目录里的 VCRUNTIME140.dll 等运行库，导致以后无法重新打包。
        # 启动前把 _internal 从 PATH 里去掉，并让工作目录回到 Epic 自己的目录。
        internal = os.path.join(
            os.path.dirname(os.path.abspath(sys.executable)), '_internal')
        env = os.environ.copy()
        parts = env.get('PATH', '').split(os.pathsep)
        internal_l = os.path.normcase(os.path.abspath(internal))
        parts = [p for p in parts
                 if not p or os.path.normcase(os.path.abspath(p)) != internal_l]
        env['PATH'] = os.pathsep.join(parts)
        subprocess.Popen([exe], env=env, cwd=os.path.dirname(exe))
        return True
    os.startfile(exe)
    return True
