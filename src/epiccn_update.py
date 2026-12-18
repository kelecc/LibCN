# -*- coding: utf-8 -*-
"""
在线功能：检查 GitHub Release 新版本、同步在线词表 data/names.json

只用标准库，不依赖 requests；网络失败时返回/抛出可读错误，不在这里弹窗。
"""
import base64
import hashlib
import json
import os
import re
import time
import urllib.request

REPO = 'kelecc/epic-cn'
APP_VERSION = '1.0.6'
BRANCH = 'main'

# 同步下来的词表和状态放在用户可写目录（程序装在 Program Files 下时也能写）
DATA_DIR = os.path.join(
    os.environ.get('LOCALAPPDATA') or os.path.expanduser('~'), 'epic-cn')
NAMES_FILE = os.path.join(DATA_DIR, 'synced_names.json')
STATE_FILE = os.path.join(DATA_DIR, 'state.json')

RELEASE_API = 'https://api.github.com/repos/%s/releases/latest' % REPO
NAMES_API = ('https://api.github.com/repos/%s/contents/data/names.json?ref=%s'
             % (REPO, BRANCH))
NAMES_RAW = ('https://raw.githubusercontent.com/%s/%s/data/names.json'
             % (REPO, BRANCH))

TIMEOUT = 8
CHECK_INTERVAL = 24 * 3600   # 自动检查间隔：24 小时
MIN_NAMES = 500              # 在线词表最少条数，太少的视为异常数据


class UpdateError(Exception):
    pass


def _get(url, timeout=TIMEOUT):
    req = urllib.request.Request(url, headers={
        'User-Agent': 'epic-cn-app/' + APP_VERSION,
        'Accept': 'application/vnd.github+json, application/json, */*',
    })
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


# ------------------------------------------------------------ 版本号

def parse_version(tag):
    """'v1.0.5' -> (1, 0, 5)；取不到数字的段补 0"""
    nums = [int(x) for x in re.findall(r'\d+', tag or '')[:3]]
    while len(nums) < 3:
        nums.append(0)
    return tuple(nums)


def is_newer(tag):
    """远程 tag 是否比当前版本新"""
    return parse_version(tag) > parse_version(APP_VERSION)


def check_latest_release():
    """返回最新 release 信息；网络/接口异常抛 UpdateError"""
    try:
        j = json.loads(_get(RELEASE_API).decode('utf-8'))
    except Exception as e:
        raise UpdateError(str(e))
    if not isinstance(j, dict) or not j.get('tag_name'):
        raise UpdateError('接口返回格式不正确')
    return {
        'tag': j.get('tag_name', ''),
        'name': j.get('name', ''),
        'body': j.get('body', '') or '',
        'html_url': j.get('html_url', ''),
        'published_at': j.get('published_at', ''),
    }


# ------------------------------------------------------------ 检查状态（24h 节流）

def _read_state():
    try:
        with open(STATE_FILE, encoding='utf-8') as fp:
            d = json.load(fp)
            return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _write_state(**kw):
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
        st = _read_state()
        st.update(kw)
        tmp = STATE_FILE + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as fp:
            json.dump(st, fp)
        os.replace(tmp, STATE_FILE)
    except Exception:
        pass


def release_check_due():
    t = _read_state().get('release_checked_at', 0) or 0
    return time.time() - t >= CHECK_INTERVAL


def mark_release_checked():
    _write_state(release_checked_at=time.time())


def names_check_due():
    t = _read_state().get('names_checked_at', 0) or 0
    return time.time() - t >= CHECK_INTERVAL


# ------------------------------------------------------------ 在线词表

def _clean_map(d):
    """过滤成干净的 字符串->字符串 字典"""
    if not isinstance(d, dict):
        return {}
    return {k: v for k, v in d.items()
            if isinstance(k, str) and isinstance(v, str)
            and k.strip() and v.strip()}


def _clean_overrides(d):
    if not isinstance(d, dict):
        d = {}
    return {'epic': _clean_map(d.get('epic')),
            'steam': _clean_map(d.get('steam'))}


def load_remote_data():
    """读取已同步的在线词表数据：names / aliases / overrides；没有或损坏时返回空结构"""
    empty = {'names': {}, 'aliases': {}, 'overrides': {'epic': {}, 'steam': {}}}
    try:
        with open(NAMES_FILE, encoding='utf-8') as fp:
            d = json.load(fp)
        if not isinstance(d, dict):
            return empty
        names = _clean_map(d.get('names'))
        if not names:
            return empty
        return {'names': names,
                'aliases': _clean_map(d.get('aliases')),
                'overrides': _clean_overrides(d.get('overrides'))}
    except Exception:
        return empty


def load_remote_table():
    """读取已同步的在线词表（只有 names）；没有/损坏时返回 {}"""
    return load_remote_data()['names']


def _validate_names(obj):
    """校验词表结构：names 必须是 字符串->字符串，且数量合理"""
    if not isinstance(obj, dict):
        return None
    names = obj.get('names')
    if not isinstance(names, dict) or len(names) < MIN_NAMES:
        return None
    clean = {}
    for k, v in names.items():
        if (isinstance(k, str) and isinstance(v, str)
                and k.strip() and v.strip()):
            clean[k] = v
    return clean if len(clean) >= MIN_NAMES else None


def _fetch_remote_names():
    """拉取远程 names.json：优先 GitHub API contents（国内较通），失败重试一次再试 raw"""
    last = None
    # 1. api.github.com contents 接口（返回 base64 内容），网络抖动时重试一次
    for _ in range(2):
        try:
            j = json.loads(_get(NAMES_API).decode('utf-8'))
            if isinstance(j, dict) and j.get('content'):
                raw = base64.b64decode(j['content'])
                obj = json.loads(raw.decode('utf-8'))
                if _validate_names(obj) is not None:
                    return j.get('sha', ''), obj
            last = '在线词表格式不正确'
            break
        except Exception as e:
            last = e
    # 2. raw.githubusercontent.com 备用地址
    try:
        raw = _get(NAMES_RAW)
        obj = json.loads(raw.decode('utf-8'))
        if _validate_names(obj) is not None:
            return '', obj
        last = last or '在线词表格式不正确'
    except Exception:
        pass
    raise UpdateError(str(last) if last else '在线词表格式不正确')


def sync_names(force=False):
    """
    从仓库同步在线词表到本地。
    返回 {'status': 'updated'|'latest'|'skipped'|'error', 'total', 'added', 'message'}
    force=False 时 24 小时内已检查过会直接 skipped，避免每次启动都请求。
    """
    if not force and not names_check_due():
        return {'status': 'skipped', 'total': 0, 'added': 0, 'message': ''}
    try:
        sha, obj = _fetch_remote_names()
        names = _validate_names(obj)
        if names is None:
            raise UpdateError('在线词表格式不正确')
        aliases = _clean_map(obj.get('aliases'))
        overrides = _clean_overrides(obj.get('overrides'))
    except Exception as e:
        return {'status': 'error', 'total': 0, 'added': 0,
                'message': '词表同步失败：%s' % e}

    # 用内容哈希判断是否真的变了（远程 sha 不稳定或走 raw 时没有 sha）
    # 别名/平台覆盖也算进哈希，改了它们同样会触发更新
    content_hash = hashlib.sha256(
        json.dumps({'names': names, 'aliases': aliases, 'overrides': overrides},
                   ensure_ascii=False, sort_keys=True).encode('utf-8')
    ).hexdigest()
    old_hash = ''
    try:
        with open(NAMES_FILE, encoding='utf-8') as fp:
            old = json.load(fp)
        if isinstance(old, dict):
            old_hash = old.get('hash', '')
    except Exception:
        pass

    now = time.time()
    version = obj.get('version', '') if isinstance(obj, dict) else ''
    if content_hash == old_hash and load_remote_table():
        _write_state(names_checked_at=now, names_version=version,
                     names_count=len(names))
        return {'status': 'latest', 'total': len(names), 'added': 0,
                'message': '词表已是最新（%d 条）' % len(names)}

    # 统计相对内置词表新增了多少条
    added = 0
    try:
        from epic_names_cn import EPIC_CN
        from popular_names import norm
        have = {norm(k) for k in EPIC_CN}
        added = sum(1 for k in names if norm(k) not in have)
    except Exception:
        added = 0

    try:
        os.makedirs(DATA_DIR, exist_ok=True)
        tmp = NAMES_FILE + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as fp:
            json.dump({'version': version, 'sha': sha, 'hash': content_hash,
                       'saved_at': now, 'names': names,
                       'aliases': aliases, 'overrides': overrides},
                      fp, ensure_ascii=False)
        os.replace(tmp, NAMES_FILE)
    except Exception as e:
        return {'status': 'error', 'total': 0, 'added': 0,
                'message': '保存词表失败：%s' % e}

    _write_state(names_checked_at=now, names_version=version,
                 names_count=len(names), names_sha=sha)
    return {'status': 'updated', 'total': len(names), 'added': added,
            'message': '词表已更新：共 %d 条（新增 %d 条）' % (len(names), added)}
