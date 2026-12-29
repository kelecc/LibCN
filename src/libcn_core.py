# -*- coding: utf-8 -*-
"""
LibCN 库译 —— 核心层

名称来源（两级）：
  1. user_names.json   用户在图形工具里手动填的（最高优先，永久保存）
  2. libcn_names_cn.py 内置词表（社区通行译名）
  未匹配的保持原文，并列入清单。

写入目标：
  catalog-cache.json   Epic 界面实际读的标题（全局）
  library-cache.json   库条目记录（分账号）
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import unicodedata

import libcn_update

HERE = os.path.dirname(os.path.abspath(__file__))
# 隐藏子进程控制台窗口（打包成无控制台程序后调用 tasklist/taskkill 不闪黑框）
_NO_WINDOW = 0x08000000 if os.name == 'nt' else 0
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


def epic_cache_paths():
    """保存 Epic 游戏名的缓存文件（全局 catalog + 当前账号 library）"""
    return [CATALOG, find_library_cache() or '']


def stat_signature(paths):
    """文件列表的轻量签名（只看大小和修改时间，不读文件内容）"""
    h = hashlib.sha1()
    for p in paths:
        try:
            st = os.stat(p)
            h.update(('%s|%s|%s|' % (p, st.st_size, st.st_mtime_ns)).encode(
                'utf-8', 'replace'))
        except OSError:
            h.update(('%s|-|' % p).encode('utf-8', 'replace'))
    return h.hexdigest()


def write_launch_intent(name, sig=''):
    """记录本次平台由 LibCN 启动，并保存写入后的名称文件签名作为启动后监测基线"""
    try:
        import time
        dd = os.path.join(
            os.environ.get('LOCALAPPDATA') or os.path.expanduser('~'), 'LibCN')
        os.makedirs(dd, exist_ok=True)
        with open(os.path.join(dd, '%s_launch.intent' % name), 'w',
                  encoding='utf-8') as fp:
            json.dump({'ts': time.time(), 'sig': sig}, fp)
    except Exception:
        pass


def epic_running():
    try:
        out = subprocess.run(
            ['tasklist', '/FI', 'IMAGENAME eq EpicGamesLauncher.exe'],
            capture_output=True, text=True, encoding='gbk', errors='replace',
            creationflags=_NO_WINDOW)
        return 'EpicGamesLauncher.exe' in out.stdout
    except Exception:
        return False


def close_epic(wait=8):
    """只结束 Epic 自己的进程树，不再误杀其它程序的 WebView2 进程。"""
    subprocess.run(['taskkill', '/F', '/T', '/IM', 'EpicGamesLauncher.exe'],
                   capture_output=True, creationflags=_NO_WINDOW)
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
    from libcn_names_cn import NAMES_CN
    return dict(NAMES_CN)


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
        return libcn_update.load_remote_table()
    except Exception:
        return {}


def _remote_is_newer():
    """在线词表是否比内置词表新；旧同步缓存不覆盖新版内置词表"""
    try:
        from libcn_names_cn import NAMES_VERSION
        remote = libcn_update.load_remote_data().get('version') or ''
        return bool(remote and remote > NAMES_VERSION)
    except Exception:
        return False


def full_table():
    """合并词表（原始英文名 -> 中文名）：用户手动表 > 较新的一方（在线同步/内置）"""
    base = {k: v for k, v in load_base_table().items() if v and has_cn(v)}
    remote = {k: v for k, v in load_remote_table().items() if v and has_cn(v)}
    if _remote_is_newer():
        t = dict(base)
        t.update(remote)
    else:
        t = dict(remote)
        t.update(base)
    t.update(load_user_table())
    return t


# ------------------------------------------------------------ 名称归一化与跨平台匹配

# 常见版本后缀：匹配时去掉，避免 "X - Standard Edition" / "X Deluxe Edition" 对不上
_EDITION_SUFFIXES = (
    'digital deluxe edition', 'deluxe edition', 'ultimate edition',
    'gold edition', 'platinum edition', 'complete edition',
    'definitive edition', 'premium edition', 'enhanced edition',
    'standard edition', 'game of the year edition', 'goty edition',
    "collector's edition", 'collectors edition', "founder's edition",
    'founders edition', 'deluxe pack', 'starter pack', 'ultimate pack',
    'deathinitive edition', 'warmastered edition', 'remastered edition',
    'anniversary edition', 'special edition', 'legendary edition',
    'hd remastered', 'hd remaster', 'hd edition', 'classic edition',
    "director's cut edition", "director's cut", 'directors cut',
    'remastered', 'remaster', 'legacy mode', 'vr edition', 'hd',
    'edition',
)
# 末尾括号里的年份或版本词：FINAL FANTASY VII (2013) / Mafia II (Classic)
_PAREN_SUFFIX_RE = re.compile(
    r'\s*\((?:'
    r'(?:19|20)\d{2}'
    r'|classic|remastered|remaster|deluxe|complete|definitive|ultimate'
    r'|goty|game of the year|enhanced|anniversary|vr|hd'
    r')\)\s*$')
# 常见品牌前缀：Epic 有时带、Steam 有时不带
_NAME_PREFIXES = (
    "tom clancy's ", 'tom clancys ',
    "sid meier's ", 'sid meiers ',
)


def canon_name(s):
    """
    把游戏英文名归一化成查表用的 key（只用于匹配，不用于显示）。
    处理：大小写、全半角、商标符号、标点、& / and、品牌前缀、版本后缀。
    """
    if not s:
        return ''
    s = str(s)
    # 先去掉商标符号：™ 在 NFKC 下会被拆成 "TM"，必须提前删
    for ch in ('\u2122', '\u00ae', '\u00a9'):   # ™ ® ©
        s = s.replace(ch, '')
    s = unicodedata.normalize('NFKC', s)
    s = s.lower().replace('&', ' and ')
    # 去掉末尾括号里的年份/版本词（可能叠加多个）
    while True:
        m = _PAREN_SUFFIX_RE.search(s)
        if not m or not s[:m.start()].strip():
            break
        s = s[:m.start()].rstrip()
    s = s.replace('\u2019', "'").replace('\u2018', "'")
    s = s.replace("'", '')
    s = s.replace('_', ' ')
    s = re.sub(r'[^\w\s]', ' ', s)
    s = re.sub(r'\s+', ' ', s).strip()
    # 去掉品牌前缀
    changed = True
    while changed:
        changed = False
        for p in _NAME_PREFIXES:
            if s.startswith(p):
                s = s[len(p):].strip()
                changed = True
    # 去掉版本后缀（可能多个，如 "X Deluxe Edition"）
    changed = True
    while changed:
        changed = False
        for suf in _EDITION_SUFFIXES:
            if len(s) > len(suf) and s.endswith(' ' + suf):
                s = s[:-len(suf) - 1].strip()
                changed = True
                break
    return s


def load_aliases():
    """跨平台英文名别名表：归一化后的变体 -> 归一化后的规范英文名"""
    builtin = {}
    try:
        from name_aliases import ALIASES
        for k, v in ALIASES.items():
            ck, cv = canon_name(k), canon_name(v)
            if ck and cv:
                builtin[ck] = cv
    except Exception:
        pass
    remote = {}
    try:
        for k, v in (libcn_update.load_remote_data().get('aliases') or {}).items():
            ck, cv = canon_name(k), canon_name(v)
            if ck and cv:
                remote[ck] = cv
    except Exception:
        pass
    if _remote_is_newer():
        out = dict(builtin)
        out.update(remote)
    else:
        out = dict(remote)
        out.update(builtin)
    return out


def load_overrides(platform):
    """平台专属译名覆盖：{归一化英文名: 中文名}"""
    builtin = {}
    try:
        from name_aliases import OVERRIDES
        for k, v in (OVERRIDES.get(platform) or {}).items():
            ck = canon_name(k)
            if ck and v:
                builtin[ck] = v
    except Exception:
        pass
    remote = {}
    try:
        remote_data = libcn_update.load_remote_data().get('overrides') or {}
        for k, v in (remote_data.get(platform) or {}).items():
            ck = canon_name(k)
            if ck and v:
                remote[ck] = v
    except Exception:
        pass
    if _remote_is_newer():
        out = dict(builtin)
        out.update(remote)
    else:
        out = dict(remote)
        out.update(builtin)
    return out


class Lookup:
    """
    按平台查词表的统一入口。
    优先级：用户手动 > 平台专属覆盖 > 在线同步 > 内置词表；
    匹配顺序：精确英文名 -> 归一化英文名 -> 别名映射后的归一化英文名。
    """

    def __init__(self, platform='epic'):
        self.platform = platform
        self.exact = {}
        self.canon = {}
        self.user_exact = {}
        self.user_canon = {}

        def add_layer(d, exact=None, canon=None, require_cn=False):
            exact = self.exact if exact is None else exact
            canon = self.canon if canon is None else canon
            for en, zh in d.items():
                if not en or not zh:
                    continue
                if require_cn and not has_cn(zh):
                    continue
                exact[en] = zh
                c = canon_name(en)
                if c:
                    canon[c] = zh

        base = load_base_table()
        remote = load_remote_table()
        if _remote_is_newer():
            add_layer(base, require_cn=True)
            add_layer(remote, require_cn=True)
        else:
            add_layer(remote, require_cn=True)
            add_layer(base, require_cn=True)
        # 平台专属覆盖（内置 + 在线）：带版本后缀的精确条目一并覆盖
        for en, zh in load_overrides(platform).items():
            self.canon[en] = zh
            for k in list(self.exact):
                if canon_name(k) == en:
                    self.exact[k] = zh
        user = load_user_table()
        add_layer(user, self.user_exact, self.user_canon)
        add_layer(user)
        self.aliases = load_aliases()
        # Steam 专属：按 appid 记录的官方/社区中文名，作为英文词表查不到时的补充
        self.appid_map = {}
        if platform == 'steam':
            try:
                from steam_appid_cn import APPID_CN
                self.appid_map = {str(k): v for k, v in APPID_CN.items()}
            except Exception:
                pass

    def manual_zh(self, title):
        """只查用户手动保存的译名；查不到返回空字符串"""
        if not title:
            return ''
        if title in self.user_exact:
            return self.user_exact[title]
        c = canon_name(title)
        if c and c in self.user_canon:
            return self.user_canon[c]
        return ''

    def zh(self, title, appid=None):
        """返回中文名；查不到返回空字符串。appid 仅 Steam 用于补充官方译名"""
        if title:
            if title in self.user_exact:
                return self.user_exact[title]
            c = canon_name(title)
            if c:
                if c in self.user_canon:
                    return self.user_canon[c]
            if title in self.exact:
                return self.exact[title]
            if c:
                if c in self.canon:
                    return self.canon[c]
                tgt = self.aliases.get(c)
                if tgt and tgt in self.canon:
                    return self.canon[tgt]
        if appid is not None and self.appid_map:
            return self.appid_map.get(str(appid), '') or ''
        return ''


_MIX_LATIN_RE = re.compile(r'[A-Za-z]')
_MIX_CJK_RE = re.compile(r'[\u4e00-\u9fff]')
_MIX_PAREN_RE = re.compile(r'[\(（\[【]([^()（）\[\]【】]*)[\)）\]】]')
_MIX_SPLIT_RE = re.compile(r'\s*[:：|]\s*|\s+[-–—]\s+')


def _mix_cn_core(s):
    """只保留中文和数字用于比较：忽略空格、标点、英文"""
    return re.sub(r'[^0-9\u4e00-\u9fff]+', '', s or '')


def _mixed_candidates(title):
    """提取标题里可能的英文全名片段与剩余中文部分"""
    for m in _MIX_PAREN_RE.finditer(title):
        inner = m.group(1).strip()
        if inner and _MIX_LATIN_RE.search(inner) and not _MIX_CJK_RE.search(inner):
            rem = (title[:m.start()] + ' ' + title[m.end():]).strip()
            rem = rem.strip(' -–—:|：,，/')
            if rem and _MIX_CJK_RE.search(rem):
                yield inner, rem
    parts = _MIX_SPLIT_RE.split(title)
    if len(parts) == 2:
        a, b = parts[0].strip(), parts[1].strip()
        for cand, rem in ((a, b), (b, a)):
            if (cand and rem and _MIX_LATIN_RE.search(cand)
                    and not _MIX_CJK_RE.search(cand) and _MIX_CJK_RE.search(rem)):
                yield cand, rem.strip(' -–—:|：,，/')
    m = re.match(r"^([A-Za-z][A-Za-z0-9'&.,!?+\- ]*?)\s+(?=[\u4e00-\u9fff])", title)
    if m:
        cand = m.group(1).strip()
        rem = title[m.end():].strip()
        if cand and rem:
            yield cand, rem
    m = re.search(r"(?<=[\u4e00-\u9fff])\s+([A-Za-z][A-Za-z0-9'&.,!?+\- ]*)$", title)
    if m:
        cand = m.group(1).strip()
        rem = title[:m.start()].strip()
        if cand and rem:
            yield cand, rem


def mixed_cleanup(title, lookup=None):
    """
    中英混写清理：标题同时含中文全名和英文全名（如 "纪念碑谷 (Monument Valley)"）时，
    若英文片段的词表译名与中文部分一致，则去掉英文片段，返回 (清理后名称, 英文原名)。
    无法确认是同一名字时原样返回 (title, '')，避免误删品牌/缩写。
    """
    if not title or not has_cn(title) or not _MIX_LATIN_RE.search(title):
        return title, ''
    if lookup is None:
        lookup = Lookup('epic')
    for cand, rem in _mixed_candidates(title):
        zh = lookup.zh(cand)
        if not zh or not has_cn(zh):
            continue
        if _mix_cn_core(zh) and _mix_cn_core(zh) == _mix_cn_core(rem):
            return rem, cand
    return title, ''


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
    lookup = Lookup('epic')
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
                  or (cat_title if lookup.zh(cat_title) else None)
                  or rev.get(cat_title)
                  or (title if lookup.zh(title) else None)
                  or rev.get(title)
                  or (lib_title if lookup.zh(lib_title) else None)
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


def apply_to_cache(lookup=None, progress=None):
    """
    把词表写进两个缓存文件。
    返回 (改写数, 未匹配列表, 备份目录)
    """
    if lookup is None:
        lookup = Lookup('epic')
    lib = find_library_cache()

    bkdir = backup_current()

    n = 0
    missed = []
    sources = load_source_map()
    changed_sources = False
    protected = set()

    def original_title(pair, title, scope):
        """推断条目的英文原名；已是中文且无法反查时返回 None。"""
        if lookup.zh(title):
            return title
        key = _pair_key(pair, scope)
        if key and lookup.zh(sources.get(key, '')):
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
                # 中英混写（如 "纪念碑谷 (Monument Valley)"）：英文部分译名与中文一致时清理成纯中文
                cleaned, cand = mixed_cleanup(t, lookup)
                if cleaned != t:
                    it['title'] = cleaned
                    n += 1
                    if cand:
                        key = _pair_key(pair, 'c')
                        if key and sources.get(key) != cand:
                            sources[key] = cand
                            changed_sources = True
                    continue
                # 已是中文（官方译名或历史写入）且无法反查，保留不动；
                # 同一条目的 library 记录也不再用内置词表覆盖。
                if has_cn(t):
                    protected.add(pair)
                elif status_of(t) != 'zh':
                    missed.append(t)
                continue
            zh = lookup.zh(en) if en else None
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
            zh = lookup.zh(en) if en else None
            if en is None:
                cleaned, cand = mixed_cleanup(t, lookup)
                if cleaned != t:
                    en = cand
                    zh = cleaned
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
    # 记录本次 Epic 是 LibCN 自己启动的，并保存写入后的名称文件签名作为监测基线
    write_launch_intent('epic', stat_signature(epic_cache_paths()))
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
