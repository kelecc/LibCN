# -*- coding: utf-8 -*-
"""
在线功能：检查 GitHub Release 新版本、同步在线词表 data/names.json

只用标准库，不依赖 requests；网络失败时返回/抛出可读错误，不在这里弹窗。
"""
import base64
import ctypes
import filecmp
import hashlib
import http.cookiejar
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
import zipfile

REPO = 'kelecc/LibCN'
APP_VERSION = '1.0.13'
BRANCH = 'main'

# 同步下来的词表和状态放在用户可写目录（程序装在 Program Files 下时也能写）
DATA_DIR = os.path.join(
    os.environ.get('LOCALAPPDATA') or os.path.expanduser('~'), 'LibCN')
NAMES_FILE = os.path.join(DATA_DIR, 'synced_names.json')
STATE_FILE = os.path.join(DATA_DIR, 'state.json')

# 自动更新的下载/解压/结果文件都放在用户可写目录，不动安装目录里的用户数据
UPDATE_DIR = os.path.join(DATA_DIR, 'update')
UPDATE_ZIP = os.path.join(UPDATE_DIR, 'update.zip')
UPDATE_STAGING = os.path.join(UPDATE_DIR, 'staging')
UPDATE_RESULT = os.path.join(UPDATE_DIR, 'result.json')
UPDATE_LOG = os.path.join(UPDATE_DIR, 'update.log')

# 更新时绝对不能覆盖的用户数据（文件名 / 目录名）
USER_DATA_FILES = {'user_names.json', 'source_map.json', 'steam_sources.json'}
USER_DATA_DIRS = {'backups', 'backups_steam'}

RELEASE_API = 'https://api.github.com/repos/%s/releases/latest' % REPO
NAMES_API = ('https://api.github.com/repos/%s/contents/data/names.json?ref=%s'
             % (REPO, BRANCH))
NAMES_RAW = ('https://raw.githubusercontent.com/%s/%s/data/names.json'
             % (REPO, BRANCH))

TIMEOUT = 8
CHECK_INTERVAL = 24 * 3600   # 自动检查间隔：24 小时
MIN_NAMES = 500              # 在线词表最少条数，太少的视为异常数据

# 蓝奏云更新包镜像（国内下载更快；解析失败或文件不对时自动回退 GitHub）
LANZOU_FOLDER_URL = 'https://kelecc.lanzoub.com/b0waaokyb'
LANZOU_PASSWORD = '4o6j'
LANZOU_DOWNLOAD_HOST = 'https://developer2oss.lanzouc.com:661'
LANZOU_UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
             'AppleWebKit/537.36 (KHTML, like Gecko) '
             'Chrome/124.0.0.0 Safari/537.36')
LANZOU_HEADERS = {
    'User-Agent': LANZOU_UA,
    'Accept': ('text/html,application/xhtml+xml,application/xml;q=0.9,'
               'image/avif,image/webp,*/*;q=0.8'),
    'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8',
}


class UpdateError(Exception):
    pass


def _get(url, timeout=TIMEOUT):
    req = urllib.request.Request(url, headers={
        'User-Agent': 'LibCN-app/' + APP_VERSION,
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
    assets = []
    for a in (j.get('assets') or []):
        if isinstance(a, dict):
            assets.append({
                'name': a.get('name', '') or '',
                'size': a.get('size') or 0,
                'digest': a.get('digest') or '',
                'browser_download_url': a.get('browser_download_url', '') or '',
                'url': a.get('url', '') or '',
            })
    return {
        'tag': j.get('tag_name', ''),
        'name': j.get('name', ''),
        'body': j.get('body', '') or '',
        'html_url': j.get('html_url', ''),
        'published_at': j.get('published_at', ''),
        'assets': assets,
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
    """读取已同步的在线词表数据：version / names / aliases / overrides；没有或损坏时返回空结构"""
    empty = {'version': '', 'names': {}, 'aliases': {},
             'overrides': {'epic': {}, 'steam': {}}}
    try:
        with open(NAMES_FILE, encoding='utf-8') as fp:
            d = json.load(fp)
        if not isinstance(d, dict):
            return empty
        names = _clean_map(d.get('names'))
        if not names:
            return empty
        return {'version': str(d.get('version') or ''),
                'names': names,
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
        from libcn_names_cn import NAMES_CN
        from popular_names import norm
        have = {norm(k) for k in NAMES_CN}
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


# ------------------------------------------------------------ 程序自动更新

def install_dir():
    """当前程序所在目录（打包后就是 LibCN.exe 同级目录）"""
    if getattr(sys, 'frozen', False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def install_dir_writable(path):
    """检查安装目录能否写入（装在 Program Files 下时可能没有权限）"""
    probe = os.path.join(path, '.libcn_write_test')
    try:
        with open(probe, 'w', encoding='utf-8') as fp:
            fp.write('ok')
        os.remove(probe)
        return True
    except Exception:
        return False


def _lanzou_headers(referer=None):
    h = dict(LANZOU_HEADERS)
    if referer:
        h['Referer'] = referer
    return h


def resolve_lanzou_download(tag):
    """
    从蓝奏云分享文件夹里找到对应版本的 LibCN-v<版本>.zip，解析出临时直链。
    找不到对应版本或解析失败时抛 UpdateError，由调用方回退 GitHub。
    """
    ver = (tag or '').lstrip('vV')
    if not ver:
        raise UpdateError('缺少版本号')
    want_names = {
        'libcn-v%s.zip' % ver.lower(),
        'libcn-%s.zip' % ver.lower(),   # 兼容早期没带 v 的命名
    }
    folder_url = LANZOU_FOLDER_URL
    base = '/'.join(folder_url.split('/', 3)[:3])
    cj = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))

    def request(url, data=None, referer=None):
        h = _lanzou_headers(referer)
        if data is not None:
            h['X-Requested-With'] = 'XMLHttpRequest'
            h['Origin'] = base
        req = urllib.request.Request(url, data=data, headers=h)
        with opener.open(req, timeout=15) as r:
            return r.read().decode('utf-8', 'ignore')

    def pick(pattern, text):
        m = re.search(pattern, text)
        if not m:
            raise UpdateError('蓝奏云页面结构已变化')
        return m.group(1)

    # 1) 打开分享文件夹页，取密码验证参数
    html = request(folder_url)
    fid = pick(r"ajaxfolder\.php\?file=(\d+)", html)
    uid = pick(r"'uid'\s*:\s*'(\d+)'", html)
    puid = pick(r"'puid'\s*:\s*'([^']+)'", html)
    # 页面 JS 变量名会变化：先从 ajax 数据里读变量名，再按名字取值
    t_name = pick(r"'t'\s*:\s*([A-Za-z0-9_]+)", html)
    k_name = pick(r"'k'\s*:\s*([A-Za-z0-9_]+)", html)
    t = pick(r"var\s+%s\s*=\s*'([^']*)'" % re.escape(t_name), html)
    k = pick(r"var\s+%s\s*=\s*'([^']*)'" % re.escape(k_name), html)
    # 2) 提交密码，拿到文件列表
    form = urllib.parse.urlencode({
        'lx': 2, 'fid': fid, 'uid': uid, 'puid': puid, 'pg': 1,
        'rep': '0', 't': t, 'k': k, 'up': 1, 'ls': 1,
        'pwd': LANZOU_PASSWORD,
    }).encode('utf-8')
    raw = request('https://apifile2.woozooo.com/ajaxfolder.php?file=' + fid,
                  data=form, referer=folder_url)
    try:
        info = json.loads(raw)
    except Exception:
        raise UpdateError('蓝奏云文件列表解析失败')
    if info.get('zt') != 1:
        raise UpdateError('蓝奏云文件夹密码错误或列表获取失败')
    chosen = None
    for item in (info.get('text') or []):
        if not isinstance(item, dict):
            continue
        name = (item.get('name_all') or '').strip()
        if name.lower() in want_names:
            chosen = item
            break
    if not chosen:
        raise UpdateError('蓝奏云还没有上传对应版本的更新包')
    file_id = chosen.get('id') or ''
    if not file_id:
        raise UpdateError('蓝奏云文件链接为空')
    # 3) 打开文件页，取内嵌 iframe
    file_url = base + '/' + file_id
    html2 = request(file_url, referer=folder_url)
    iframe = pick(r'<iframe[^>]+src="([^"]+)"', html2)
    iframe_url = base + iframe if iframe.startswith('/') else iframe
    # 4) 打开 iframe，取直链接口参数
    html3 = request(iframe_url, referer=file_url)
    fid2 = pick(r"ajaxfiles\.php\?file=(\d+)", html3)
    wp_sign = pick(r"var\s+wp_sign\s*=\s*'([^']+)'", html3)
    ajaxdata = pick(r"var\s+ajaxdata\s*=\s*'([^']+)'", html3)
    form2 = urllib.parse.urlencode({
        'action': 'downprocess', 'websignkey': ajaxdata,
        'signs': ajaxdata, 'sign': wp_sign, 'websign': '2',
        'kd': 0, 'ves': 1,
    }).encode('utf-8')
    raw2 = request(base + '/ajaxfiles.php?file=' + fid2, data=form2,
                   referer=iframe_url)
    try:
        info2 = json.loads(raw2)
    except Exception:
        raise UpdateError('蓝奏云直链解析失败')
    token = info2.get('url') or ''
    if info2.get('zt') != 1 or not token:
        raise UpdateError('蓝奏云直链获取失败')
    return LANZOU_DOWNLOAD_HOST + '/file/' + token + '&toolsdown'


def find_update_asset(rel):
    """从 Release 资产里找 zip 更新包：优先名字里带版本号的那个"""
    assets = rel.get('assets') or []
    candidates = []
    for a in assets:
        if not isinstance(a, dict):
            continue
        name = (a.get('name') or '').strip()
        url = a.get('browser_download_url') or ''
        low = name.lower()
        if not url or not low.startswith('libcn') or not low.endswith('.zip'):
            continue
        candidates.append(a)
    if not candidates:
        return None
    tag = (rel.get('tag') or '').lstrip('vV')
    if tag:
        for a in candidates:
            if tag in (a.get('name') or ''):
                return a
    return candidates[0]


def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as fp:
        while True:
            chunk = fp.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def _remove_path(path):
    """删除文件或目录，失败不抛异常（文件被占用时留给下次启动清理）"""
    try:
        if os.path.isdir(path):
            # 先去掉只读属性再删，避免被杀毒软件或已解压残留卡住
            for root, _dirs, files in os.walk(path, topdown=False):
                for name in files:
                    try:
                        os.chmod(os.path.join(root, name), 0o666)
                    except Exception:
                        pass
            shutil.rmtree(path, ignore_errors=True)
        elif os.path.exists(path):
            try:
                os.chmod(path, 0o666)
            except Exception:
                pass
            os.remove(path)
    except Exception:
        pass


def _cleanup_prefixed_dirs(prefix):
    """清理 update 目录下指定前缀的旧临时目录（如 staging、staging_xxx）"""
    try:
        for name in os.listdir(UPDATE_DIR):
            if name == prefix or name.startswith(prefix + '_'):
                _remove_path(os.path.join(UPDATE_DIR, name))
    except Exception:
        pass


def _make_update_dir(prefix):
    """每次更新用全新的临时目录，避免旧残留或被占用文件导致 Permission denied"""
    base = os.path.join(UPDATE_DIR, '%s_%d_%d' % (
        prefix, os.getpid(), int(time.time() * 1000)))
    os.makedirs(base, exist_ok=True)
    return base


def _replace_with_retry(src, dst, attempts=5):
    """替换文件；目标被杀毒软件短暂占用时重试"""
    last = None
    for i in range(attempts):
        try:
            os.replace(src, dst)
            return
        except OSError as e:
            last = e
            if i + 1 < attempts:
                time.sleep(0.2 * (i + 1))
    raise last


def _write_zip_entry(zf, info, out, attempts=4):
    """解压单个文件；被杀毒软件短暂锁定或残留文件挡住时清理后重试"""
    last = None
    for i in range(attempts):
        try:
            with zf.open(info) as src, open(out, 'wb') as dst:
                shutil.copyfileobj(src, dst)
            return
        except OSError as e:
            last = e
            # 目标可能被占用/带只读属性，尽力清掉残留后再试
            try:
                if os.path.isfile(out):
                    os.chmod(out, 0o666)
                    os.remove(out)
            except Exception:
                pass
            if i + 1 < attempts:
                time.sleep(0.2 * (i + 1))
    raise last


def _download_to_file(url, headers, tmp, progress=None, size_hint=0):
    """下载单个地址到 tmp；返回 (已下载字节数, 总大小)"""
    req = urllib.request.Request(url, headers=headers)
    done = 0
    total = int(size_hint or 0)
    with urllib.request.urlopen(req, timeout=30) as r, open(tmp, 'wb') as fp:
        if not total:
            try:
                total = int(r.headers.get('Content-Length') or 0)
            except Exception:
                total = 0
        while True:
            chunk = r.read(16 * 1024)
            if not chunk:
                break
            fp.write(chunk)
            done += len(chunk)
            if progress:
                try:
                    progress(done, total)
                except Exception:
                    pass
    return done, total


def _range_download(urls, tmp, total, progress=None, workers=10,
                    chunk_size=256 * 1024):
    """
    多线程分段下载（GitHub 单连接限速时明显更快）。
    把文件切成小块放进队列，多个线程并行下载，单块失败会重试；
    仍然失败则抛异常，由调用方回退到单线程下载。
    """
    chunks = []
    start = 0
    idx = 0
    while start < total:
        end = min(total - 1, start + chunk_size - 1)
        chunks.append((idx, start, end))
        start = end + 1
        idx += 1
    lock = threading.Lock()
    completed = {'bytes': 0, 'ts': 0.0}
    partials = {}   # 每块当前已下载字节数；重试时覆盖，不重复累加
    errors = []
    abort = {'flag': False}
    q = queue.Queue()
    for c in chunks:
        q.put(c)

    def report(force=False):
        if not progress:
            return
        call = False
        cur = 0
        with lock:
            cur = completed['bytes'] + sum(partials.values())
            if cur > total:
                cur = total
            now = time.time()
            if force or now - completed['ts'] >= 0.2:
                completed['ts'] = now
                call = True
        if call:
            try:
                progress(cur, total)
            except Exception:
                pass

    def fetch_chunk(index, start, end):
        part = '%s.part%d' % (tmp, index)
        last_err = None
        for _attempt in range(5):
            for url, headers in urls:
                try:
                    h = dict(headers)
                    h['Range'] = 'bytes=%d-%d' % (start, end)
                    req = urllib.request.Request(url, headers=h)
                    with urllib.request.urlopen(req, timeout=15) as r:
                        if getattr(r, 'status', 200) != 206:
                            raise UpdateError('服务器不支持分段下载')
                        got = 0
                        t0 = time.time()
                        with open(part, 'wb') as fp:
                            while True:
                                chunk = r.read(4 * 1024)
                                if not chunk:
                                    break
                                fp.write(chunk)
                                got += len(chunk)
                                with lock:
                                    partials[index] = got
                                report()
                                # 个别连接会一直龟速卡住，超时直接放弃换新连接重试
                                if time.time() - t0 > 45:
                                    raise UpdateError('分段下载超时')
                        if got != end - start + 1:
                            raise UpdateError('分段下载不完整')
                    with lock:
                        completed['bytes'] += got
                        partials.pop(index, None)
                    report(force=True)
                    return
                except Exception as e:
                    last_err = e
                    _remove_path(part)
                    with lock:
                        partials.pop(index, None)
                    report()
        raise last_err or UpdateError('分段下载失败')

    def worker():
        while not abort['flag']:
            try:
                index, start, end = q.get_nowait()
            except queue.Empty:
                return
            try:
                fetch_chunk(index, start, end)
            except Exception as e:
                with lock:
                    errors.append(e)
                abort['flag'] = True
                return

    threads = []
    for _ in range(workers):
        t = threading.Thread(target=worker, daemon=True)
        t.start()
        threads.append(t)
    for t in threads:
        t.join()
    if errors:
        for i, _s, _e in chunks:
            _remove_path('%s.part%d' % (tmp, i))
        raise errors[0]
    try:
        with open(tmp, 'wb') as out:
            for i, _s, _e in chunks:
                p = '%s.part%d' % (tmp, i)
                with open(p, 'rb') as src:
                    shutil.copyfileobj(src, out, 1024 * 1024)
    finally:
        for i, _s, _e in chunks:
            _remove_path('%s.part%d' % (tmp, i))
    if os.path.getsize(tmp) != total:
        _remove_path(tmp)
        raise UpdateError('下载文件大小不正确')


def _download_from_urls(urls, tmp, size_hint, progress=None, workers=10,
                        allow_range=True):
    """从一组候选地址下载到 tmp；先试多线程分段，失败回退单线程"""
    done = 0
    total = size_hint
    last_err = None
    # 体积较大且知道大小时，先尝试多线程分段下载；失败再回退单线程
    # 蓝奏云会把每个 Range 请求都算一次下载，所以蓝奏云传 allow_range=False 走单连接
    if allow_range and size_hint >= 1024 * 1024:
        try:
            _range_download(urls, tmp, size_hint, progress, workers=workers)
            done, total = size_hint, size_hint
        except Exception as e:
            last_err = e
            _remove_path(tmp)
    if not (size_hint > 0 and done == size_hint):
        done = 0
        total = size_hint
        last_err = None
        for url, headers in urls:
            try:
                done, total = _download_to_file(
                    url, headers, tmp, progress, size_hint)
                last_err = None
                break
            except Exception as e:
                last_err = e
                _remove_path(tmp)
        if last_err is not None:
            raise UpdateError('下载更新包失败：%s' % last_err)
    return done, total


def download_update(asset, progress=None, tag=''):
    """
    下载更新包到本地临时目录，校验 sha256 后返回 zip 路径。
    优先从蓝奏云镜像下载，失败或校验不通过时自动回退 GitHub。
    progress(done, total) 用于界面显示下载进度。
    """
    asset = asset or {}
    user_agent = 'LibCN-app/' + APP_VERSION
    github_urls = []
    browser_url = asset.get('browser_download_url') or ''
    if browser_url:
        github_urls.append((browser_url, {
            'User-Agent': user_agent,
            'Accept': 'application/octet-stream, */*',
        }))
    api_url = asset.get('url') or ''
    if api_url and api_url != browser_url:
        # GitHub API 资产地址（会 302 到实际文件），github.com 直连不通时备用
        github_urls.append((api_url, {
            'User-Agent': user_agent,
            'Accept': 'application/octet-stream',
        }))
    if not github_urls:
        raise UpdateError('更新包没有下载地址')
    try:
        os.makedirs(UPDATE_DIR, exist_ok=True)
    except Exception as e:
        raise UpdateError('创建更新目录失败：%s' % e)
    _remove_path(UPDATE_ZIP)
    tmp = UPDATE_ZIP + '.part'
    size_hint = int(asset.get('size') or 0)
    digest = (asset.get('digest') or '').strip().lower()

    sources = []
    if tag:
        try:
            lz_url = resolve_lanzou_download(tag)
            if lz_url:
                sources.append(('蓝奏云', [
                    (lz_url, _lanzou_headers('https://kelecc.lanzoub.com/')),
                ], 1, False))
        except Exception:
            pass   # 蓝奏云解析失败不报错，直接走 GitHub
    sources.append(('GitHub', github_urls, 10, True))

    last_err = None
    for name, urls, workers, allow_range in sources:
        try:
            done, total = _download_from_urls(
                urls, tmp, size_hint, progress, workers=workers,
                allow_range=allow_range)
            # GitHub Release 会提供 sha256 digest；没有时只能跳过校验
            if digest.startswith('sha256:'):
                want = digest.split(':', 1)[1]
                if _sha256_file(tmp).lower() != want.lower():
                    raise UpdateError('更新包校验失败')
            if total and done != total:
                raise UpdateError('更新包下载不完整，请重试')
            try:
                _replace_with_retry(tmp, UPDATE_ZIP)
            except Exception as e:
                raise UpdateError('保存更新包失败：%s' % e)
            return UPDATE_ZIP
        except Exception as e:
            last_err = e
            _remove_path(tmp)
    if last_err is not None:
        raise UpdateError('下载更新包失败：%s' % last_err)
    raise UpdateError('下载更新包失败')


def extract_update(zip_path):
    """
    解压更新包到 staging 目录（去掉 zip 顶层 LibCN/ 目录），返回 staging 路径。
    会跳过用户数据，并校验包内必须有 LibCN.exe 和 _internal。
    """
    # 每次使用全新的 staging 目录：旧目录若被安全软件/残留文件占用也不会影响本次解压
    _cleanup_prefixed_dirs('staging')
    try:
        staging = _make_update_dir('staging')
    except Exception as e:
        raise UpdateError('创建解压目录失败：%s' % e)
    max_total = 500 * 1024 * 1024   # 正常包约 50MB，超过 500MB 视为异常
    try:
        with zipfile.ZipFile(zip_path) as zf:
            infos = zf.infolist()
            files = [i.filename.replace('\\', '/') for i in infos if not i.is_dir()]
            # 打包时 zip 顶层是 LibCN/，解压时把这个前缀去掉
            prefix = ''
            if files and all('/' in n for n in files):
                first = files[0].split('/', 1)[0]
                if first and all(n.startswith(first + '/') for n in files):
                    prefix = first + '/'
            total = 0
            for info in infos:
                if info.is_dir():
                    continue
                raw = info.filename.replace('\\', '/')
                raw_parts = raw.split('/')
                if raw.startswith('/') or ':' in raw_parts[0] or '..' in raw_parts:
                    raise UpdateError('更新包包含非法路径')
                name = raw[len(prefix):] if prefix and raw.startswith(prefix) else raw
                parts = name.split('/')
                if not name or any(p in ('', '.', '..') for p in parts):
                    continue
                # 双保险：就算包里带了用户数据也不解压
                if parts[0] in USER_DATA_DIRS or parts[-1] in USER_DATA_FILES:
                    continue
                total += info.file_size
                if total > max_total:
                    raise UpdateError('更新包内容异常（体积过大）')
                out = os.path.join(staging, *parts)
                os.makedirs(os.path.dirname(out), exist_ok=True)
                _write_zip_entry(zf, info, out)
    except UpdateError:
        _remove_path(staging)
        raise
    except Exception as e:
        _remove_path(staging)
        raise UpdateError('解压更新包失败：%s' % e)
    if (not os.path.isfile(os.path.join(staging, 'LibCN.exe'))
            or not os.path.isdir(os.path.join(staging, '_internal'))):
        _remove_path(staging)
        raise UpdateError('更新包内容不完整')
    return staging


def start_update(staging, target, version=''):
    """
    启动更新助手：先把当前程序复制到临时目录再运行。
    这样不依赖新包里的 exe 是否带助手代码，即使新包是旧版本构建也能完成替换。
    """
    _cleanup_prefixed_dirs('helper')
    try:
        helper_dir = _make_update_dir('helper')
        helper = os.path.join(helper_dir, 'LibCN.exe')
        if getattr(sys, 'frozen', False):
            cur_exe = os.path.abspath(sys.executable)
            cur_internal = os.path.join(os.path.dirname(cur_exe), '_internal')
            if not os.path.isfile(cur_exe) or not os.path.isdir(cur_internal):
                raise UpdateError('找不到当前程序文件，无法启动更新助手')
            shutil.copy2(cur_exe, helper)
            shutil.copytree(cur_internal, os.path.join(helper_dir, '_internal'))
        else:
            # 源码运行（仅调试用）：直接使用解压出来的新版 exe
            helper = os.path.join(staging, 'LibCN.exe')
            if not os.path.isfile(helper):
                raise UpdateError('更新助手不存在')
    except UpdateError:
        raise
    except Exception as e:
        raise UpdateError('准备更新助手失败：%s' % e)
    argv = [helper, '--apply-update', staging, target, str(os.getpid())]
    if version:
        argv.append(str(version))
    flags = 0x00000008 | 0x00000200   # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    try:
        subprocess.Popen(argv, cwd=os.path.dirname(helper),
                         stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         creationflags=flags, close_fds=True)
    except Exception as e:
        raise UpdateError('启动更新助手失败：%s' % e)


# ------------------------------------------------------------ 更新助手（--apply-update）

def _log_update(msg):
    try:
        os.makedirs(UPDATE_DIR, exist_ok=True)
        if os.path.exists(UPDATE_LOG) and os.path.getsize(UPDATE_LOG) > 200 * 1024:
            raw = open(UPDATE_LOG, 'rb').read()[-60 * 1024:]
            open(UPDATE_LOG, 'wb').write(raw)
        with open(UPDATE_LOG, 'a', encoding='utf-8') as fp:
            fp.write(time.strftime('%Y-%m-%d %H:%M:%S ') + msg + '\n')
    except Exception:
        pass


def _write_update_result(ok, message):
    try:
        os.makedirs(UPDATE_DIR, exist_ok=True)
        tmp = UPDATE_RESULT + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as fp:
            json.dump({'ok': bool(ok), 'message': message or '',
                       'at': time.time()}, fp, ensure_ascii=False)
        os.replace(tmp, UPDATE_RESULT)
    except Exception:
        pass


def consume_update_result():
    """新版启动时读取上次更新结果并删除，返回 dict 或 None"""
    try:
        with open(UPDATE_RESULT, encoding='utf-8') as fp:
            d = json.load(fp)
    except Exception:
        return None
    _remove_path(UPDATE_RESULT)
    return d if isinstance(d, dict) else None


def cleanup_after_update():
    """新版启动后清理更新临时文件（等更新助手完全退出再删）"""
    time.sleep(2)
    _cleanup_prefixed_dirs('staging')
    _cleanup_prefixed_dirs('helper')
    _remove_path(UPDATE_ZIP)
    _remove_path(UPDATE_ZIP + '.part')
    target = install_dir()
    for name in ('_internal.old', 'LibCN.exe.old', '_internal.new', 'LibCN.exe.new'):
        _remove_path(os.path.join(target, name))


def _wait_pid_exit(pid, timeout=60):
    """等待指定进程退出；进程已不存在或等待成功返回 True"""
    if not pid or pid <= 0 or os.name != 'nt':
        return True
    import ctypes.wintypes as wt
    k32 = ctypes.windll.kernel32
    k32.OpenProcess.restype = ctypes.c_void_p
    k32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
    k32.WaitForSingleObject.argtypes = [ctypes.c_void_p, wt.DWORD]
    k32.WaitForSingleObject.restype = wt.DWORD
    k32.CloseHandle.argtypes = [ctypes.c_void_p]
    h = k32.OpenProcess(0x00100000, False, int(pid))   # SYNCHRONIZE
    if not h:
        return True
    try:
        return k32.WaitForSingleObject(h, int(timeout * 1000)) == 0
    finally:
        k32.CloseHandle(h)


class _PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ('dwSize', ctypes.c_ulong),
        ('cntUsage', ctypes.c_ulong),
        ('th32ProcessID', ctypes.c_ulong),
        ('th32DefaultHeapID', ctypes.c_void_p),
        ('th32ModuleID', ctypes.c_ulong),
        ('cntThreads', ctypes.c_ulong),
        ('th32ParentProcessID', ctypes.c_ulong),
        ('pcPriClassBase', ctypes.c_long),
        ('dwFlags', ctypes.c_ulong),
        ('szExeFile', ctypes.c_wchar * 260),
    ]


def _processes_with_exe(target_exe):
    """返回可执行文件路径等于 target_exe 的其它进程 PID 列表"""
    if os.name != 'nt':
        return []
    import ctypes.wintypes as wt
    k32 = ctypes.windll.kernel32
    k32.CreateToolhelp32Snapshot.restype = ctypes.c_void_p
    k32.CreateToolhelp32Snapshot.argtypes = [wt.DWORD, wt.DWORD]
    k32.Process32FirstW.argtypes = [ctypes.c_void_p, ctypes.POINTER(_PROCESSENTRY32W)]
    k32.Process32FirstW.restype = wt.BOOL
    k32.Process32NextW.argtypes = [ctypes.c_void_p, ctypes.POINTER(_PROCESSENTRY32W)]
    k32.Process32NextW.restype = wt.BOOL
    k32.OpenProcess.restype = ctypes.c_void_p
    k32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
    k32.QueryFullProcessImageNameW.argtypes = [
        ctypes.c_void_p, wt.DWORD, wt.LPWSTR, ctypes.POINTER(wt.DWORD)]
    k32.QueryFullProcessImageNameW.restype = wt.BOOL
    k32.CloseHandle.argtypes = [ctypes.c_void_p]
    k32.CloseHandle.restype = wt.BOOL
    want = os.path.normcase(os.path.abspath(target_exe))
    me = os.getpid()
    pids = []
    snap = k32.CreateToolhelp32Snapshot(0x00000002, 0)
    if not snap or snap == ctypes.c_void_p(-1).value:
        return pids
    try:
        entry = _PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(entry)
        ok = k32.Process32FirstW(snap, ctypes.byref(entry))
        while ok:
            pid = int(entry.th32ProcessID)
            ok = k32.Process32NextW(snap, ctypes.byref(entry))
            if not pid or pid == me:
                continue
            h = k32.OpenProcess(0x1000, False, pid)   # PROCESS_QUERY_LIMITED_INFORMATION
            if not h:
                continue
            try:
                buf = ctypes.create_unicode_buffer(1024)
                size = wt.DWORD(1024)
                if k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
                    if os.path.normcase(os.path.abspath(buf.value)) == want:
                        pids.append(pid)
            finally:
                k32.CloseHandle(h)
    finally:
        k32.CloseHandle(snap)
    return pids


def _stop_old_processes(target_exe):
    """结束安装目录里旧版本的 LibCN.exe（主要是后台守护进程），避免锁住文件"""
    if os.name != 'nt':
        return
    import ctypes.wintypes as wt
    k32 = ctypes.windll.kernel32
    k32.OpenProcess.restype = ctypes.c_void_p
    k32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
    k32.TerminateProcess.argtypes = [ctypes.c_void_p, ctypes.c_uint]
    k32.TerminateProcess.restype = wt.BOOL
    k32.CloseHandle.argtypes = [ctypes.c_void_p]
    for _ in range(20):
        pids = _processes_with_exe(target_exe)
        if not pids:
            return
        for pid in pids:
            h = k32.OpenProcess(0x0001, False, pid)   # PROCESS_TERMINATE
            if h:
                try:
                    k32.TerminateProcess(h, 1)
                finally:
                    k32.CloseHandle(h)
        time.sleep(0.25)


def _copy_file_retry(src, dst, attempts=5):
    """复制单个文件；安全软件短暂占用目标文件时清理后重试"""
    last = None
    for i in range(attempts):
        try:
            shutil.copy2(src, dst)
            return
        except OSError as e:
            last = e
            try:
                if os.path.isfile(dst):
                    os.chmod(dst, 0o666)
                    os.remove(dst)
            except Exception:
                pass
            if i + 1 < attempts:
                time.sleep(0.25 * (i + 1))
    raise last


def _copy_tree_with_retry(src, dst, link_from=None):
    """复制目录：内容相同的旧文件用硬链接，其余单文件重试复制"""
    for root, _dirs, files in os.walk(src):
        rel = os.path.relpath(root, src)
        out_dir = dst if rel == '.' else os.path.join(dst, rel)
        os.makedirs(out_dir, exist_ok=True)
        for name in files:
            s = os.path.join(root, name)
            d = os.path.join(out_dir, name)
            if link_from:
                old = os.path.join(link_from, os.path.relpath(s, src))
                try:
                    if (os.path.isfile(old)
                            and os.path.getsize(old) == os.path.getsize(s)
                            and filecmp.cmp(old, s, shallow=False)):
                        # 未变化的运行库直接硬链接，避免重复写入被安全软件盯上的 DLL
                        os.link(old, d)
                        continue
                except OSError:
                    pass
            _copy_file_retry(s, d)


def _apply_files_once(staging, target):
    """把 staging 里的程序文件替换到 target；失败会尽量回滚后抛出异常"""
    target_exe = os.path.join(target, 'LibCN.exe')
    staging_exe = os.path.join(staging, 'LibCN.exe')
    target_internal = os.path.join(target, '_internal')
    staging_internal = os.path.join(staging, '_internal')
    tmp_internal = os.path.join(target, '_internal.new')
    old_internal = os.path.join(target, '_internal.old')
    new_exe = target_exe + '.new'
    old_exe = target_exe + '.old'

    # 清理上次残留；如果上次异常中断导致旧备份还在而主文件丢了，先恢复回来
    if not os.path.isdir(target_internal) and os.path.isdir(old_internal):
        try:
            os.rename(old_internal, target_internal)
        except Exception:
            pass
    if not os.path.isfile(target_exe) and os.path.isfile(old_exe):
        try:
            os.rename(old_exe, target_exe)
        except Exception:
            pass
    if os.path.isdir(target_internal):
        _remove_path(old_internal)
    if os.path.isfile(target_exe):
        _remove_path(old_exe)
    _remove_path(tmp_internal)
    _remove_path(new_exe)

    # 1) 先把新内容复制到目标目录的临时位置，原程序此时还没动
    _copy_tree_with_retry(staging_internal, tmp_internal, link_from=target_internal)
    _copy_file_retry(staging_exe, new_exe)

    # 2) 替换 _internal 目录
    had_internal = os.path.isdir(target_internal)
    if had_internal:
        os.rename(target_internal, old_internal)
    try:
        os.rename(tmp_internal, target_internal)
    except Exception:
        if had_internal and os.path.isdir(old_internal) and not os.path.isdir(target_internal):
            os.rename(old_internal, target_internal)
        raise

    # 3) 替换 LibCN.exe
    had_exe = os.path.isfile(target_exe)
    try:
        if had_exe:
            os.rename(target_exe, old_exe)
        os.rename(new_exe, target_exe)
    except Exception:
        if had_exe and os.path.isfile(old_exe) and not os.path.isfile(target_exe):
            os.rename(old_exe, target_exe)
        # 回滚 _internal
        _remove_path(target_internal)
        if had_internal and os.path.isdir(old_internal):
            os.rename(old_internal, target_internal)
        raise

    # 4) 其余文件（README / LICENSE 等）直接覆盖，跳过用户数据
    for name in os.listdir(staging):
        src = os.path.join(staging, name)
        if name in ('_internal', 'LibCN.exe') or name in USER_DATA_FILES or name in USER_DATA_DIRS:
            continue
        try:
            if os.path.isdir(src):
                shutil.copytree(src, os.path.join(target, name), dirs_exist_ok=True)
            else:
                shutil.copy2(src, os.path.join(target, name))
        except Exception:
            pass

    # 5) 清理旧文件；被占用删不掉也没关系，下次启动还会再清
    _remove_path(old_internal)
    _remove_path(old_exe)


def _apply_files(staging, target):
    """替换程序文件，遇到文件被短暂占用时重试几次"""
    last = None
    for _ in range(10):
        try:
            _apply_files_once(staging, target)
            return
        except Exception as e:
            last = e
            time.sleep(0.5)
    raise UpdateError('替换程序文件失败：%s' % last)


def _launch_app(exe_path):
    """启动指定目录的 LibCN.exe，并去掉 PATH 里的 _internal 避免锁住运行库"""
    folder = os.path.dirname(os.path.abspath(exe_path))
    env = os.environ.copy()
    drop = set()
    for p in (os.path.join(folder, '_internal'), getattr(sys, '_MEIPASS', '')):
        if p:
            drop.add(os.path.normcase(os.path.abspath(p)))
    parts = []
    for p in env.get('PATH', '').split(os.pathsep):
        if p and os.path.normcase(os.path.abspath(p)) in drop:
            continue
        parts.append(p)
    env['PATH'] = os.pathsep.join(parts)
    flags = 0x00000008 | 0x00000200   # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    subprocess.Popen([exe_path], cwd=folder, env=env,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, creationflags=flags, close_fds=True)


def apply_update_cli():
    """
    更新助手入口（由新版本 staging/LibCN.exe --apply-update 调用）：
    等主程序退出 -> 停掉旧守护进程 -> 替换程序文件（保留用户数据）-> 重启新版本
    """
    try:
        i = sys.argv.index('--apply-update')
        staging = os.path.abspath(sys.argv[i + 1])
        target = os.path.abspath(sys.argv[i + 2])
        pid = int(sys.argv[i + 3]) if len(sys.argv) > i + 3 else 0
        version = sys.argv[i + 4] if len(sys.argv) > i + 4 else ''
    except Exception:
        return 2
    label = (version or APP_VERSION).strip()
    if not label.lower().startswith('v'):
        label = 'v' + label
    target_exe = os.path.join(target, 'LibCN.exe')
    _log_update('更新助手启动：staging=%s target=%s pid=%s' % (staging, target, pid))
    try:
        if not _wait_pid_exit(pid, timeout=60):
            raise UpdateError('等待主程序退出超时')
        _stop_old_processes(target_exe)
        _apply_files(staging, target)
    except Exception as e:
        _log_update('更新失败：%s' % e)
        _write_update_result(False, str(e))
        # 更新失败时把旧版重新打开，别让用户没程序可用
        if os.path.isfile(target_exe):
            try:
                _launch_app(target_exe)
            except Exception:
                pass
        return 1
    _log_update('程序文件替换完成')
    _write_update_result(True, '已更新到 %s' % label)
    try:
        _launch_app(target_exe)
    except Exception as e:
        _log_update('启动新版本失败：%s' % e)
        _write_update_result(False, '文件已更新，但启动新版本失败：%s' % e)
        return 1
    _log_update('更新完成，已启动新版本 %s' % label)
    return 0
