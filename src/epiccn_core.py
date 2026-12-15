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

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

BASE = os.path.expandvars(r'%LOCALAPPDATA%\com.epicgames.eglv2\cache\prod')
CATALOG = os.path.join(BASE, 'catalog-cache.json')
ACCOUNT_DIR = os.path.join(BASE, 'account')
USER_NAMES = os.path.join(ROOT, 'user_names.json')
BACKUP_ROOT = os.path.join(ROOT, 'backups')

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


def close_epic(wait=6):
    subprocess.run(['taskkill', '/F', '/IM', 'EpicGamesLauncher.exe'],
                   capture_output=True)
    subprocess.run(['taskkill', '/F', '/IM', 'msedgewebview2.exe'],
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


def full_table():
    """合并词表：用户表优先"""
    t = load_base_table()
    t.update(load_user_table())
    return t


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
        if not title or title in seen:
            continue
        seen.add(title)

        rows.append({
            'key': it.get('relationshipId') or '',
            'title': title,
            'libTitle': lib_title,
            'kind': cat['kind'] if cat else kind_by_title(title),
            'owned': it.get('owned', True),
        })
    return rows


# ------------------------------------------------------------ 写入

def _write_json(path, data):
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as fp:
        json.dump(data, fp, ensure_ascii=False)
    shutil.move(tmp, path)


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
            zh = table.get(t)
            if zh and zh != t:
                it['title'] = zh
                n += 1
            elif status_of(t) != 'zh':
                missed.append(t)
        _write_json(CATALOG, d)
        if progress:
            progress(1, 2)

    if lib and os.path.exists(lib):
        d = json.load(open(lib, encoding='utf-8'))
        for it in d.get('items', []):
            t = it.get('title')
            zh = table.get(t) if t else None
            if zh and zh != t:
                it['title'] = zh
                n += 1
        _write_json(lib, d)
        if progress:
            progress(2, 2)

    return n, sorted(set(missed)), bkdir


def backup_current():
    """备份当前两个缓存文件到 backups/ 目录，返回备份目录"""
    import time
    bkdir = os.path.join(BACKUP_ROOT, time.strftime('%Y%m%d_%H%M%S'))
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
    if os.path.exists(exe):
        os.startfile(exe)
        return True
    return False
