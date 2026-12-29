# -*- coding: utf-8 -*-
"""
LibCN 库译 —— Steam 核心层（整个库：已安装 + 未安装 / 家庭库）

- 已安装游戏：改 steamapps/appmanifest_<appid>.acf 的 "name" 字段
- 未安装 / 家庭库游戏：改 appcache/appinfo/appinfo_XX.vdf 里的 common.name
两个位置写入前都会备份到 backups_steam/<时间>/，可一键还原。
"""
import json
import os
import re
import shutil
import subprocess
import sys
import time

import libcn_core as core
import steam_appinfo

ROOT = core.ROOT
BACKUP_ROOT = os.path.join(ROOT, 'backups_steam')
SOURCES_FILE = os.path.join(ROOT, 'steam_sources.json')
# 隐藏子进程控制台窗口（打包成无控制台程序后调用 tasklist/taskkill 不闪黑框）
_NO_WINDOW = 0x08000000 if os.name == 'nt' else 0


# ------------------------------------------------------------ 定位 Steam 与库目录

def find_steam_dir():
    """找 Steam 安装目录：注册表优先，其次默认安装路径；找不到返回 None"""
    cands = []
    try:
        import winreg
        for root, key in (
                (winreg.HKEY_CURRENT_USER, r'Software\Valve\Steam'),
                (winreg.HKEY_LOCAL_MACHINE, r'SOFTWARE\WOW6432Node\Valve\Steam'),
                (winreg.HKEY_LOCAL_MACHINE, r'SOFTWARE\Valve\Steam')):
            try:
                with winreg.OpenKey(root, key) as k:
                    for val in ('SteamPath', 'InstallPath'):
                        try:
                            p, _ = winreg.QueryValueEx(k, val)
                            if p:
                                cands.append(str(p))
                        except Exception:
                            pass
            except Exception:
                pass
    except Exception:
        pass
    for env in ('ProgramFiles(x86)', 'ProgramFiles'):
        base = os.environ.get(env)
        if base:
            cands.append(os.path.join(base, 'Steam'))
    for p in cands:
        p = os.path.normpath(p.replace('/', '\\'))
        if (os.path.isfile(os.path.join(p, 'steam.exe'))
                or os.path.isdir(os.path.join(p, 'steamapps'))):
            return p
    return None


def find_steamapps_dirs(steam_dir=None):
    """返回所有库的 steamapps 目录（主目录 + libraryfolders.vdf 里的其它盘）"""
    if not steam_dir:
        steam_dir = find_steam_dir()
    if not steam_dir:
        return []
    out = []
    main = os.path.join(steam_dir, 'steamapps')
    if os.path.isdir(main):
        out.append(main)
    vdf = os.path.join(main, 'libraryfolders.vdf')
    if os.path.isfile(vdf):
        try:
            text = open(vdf, encoding='utf-8', errors='replace').read()
            paths = []
            # 新版格式： "path"  "D:\\SteamLibrary"
            paths += re.findall(r'"path"\s+"((?:[^"\\]|\\.)*)"', text)
            # 老版格式： "1"     "D:\\SteamLibrary"
            paths += re.findall(r'^\s*"\d+"\s+"((?:[^"\\]|\\.)*)"',
                                text, re.M)
            for raw in paths:
                p = raw.replace('\\\\', '\\')
                sa = os.path.join(p, 'steamapps')
                if os.path.isdir(sa):
                    out.append(sa)
        except Exception:
            pass
    # 去重（忽略大小写与末尾斜杠）
    seen, uniq = set(), []
    for d in out:
        k = os.path.normcase(os.path.normpath(d))
        if k not in seen:
            seen.add(k)
            uniq.append(os.path.normpath(d))
    return uniq


def _field(text, name):
    """读取 appmanifest 顶层的 "字段" "值" """
    m = re.search(r'^\s*"%s"\s+"((?:[^"\\]|\\.)*)"' % re.escape(name),
                  text, re.M)
    if not m:
        return ''
    return m.group(1).replace('\\"', '"').replace('\\\\', '\\')


def _read_manifests(steam_dir=None):
    """读取所有 appmanifest 文件：[{appid, path, text, name}]"""
    items = []
    for sa in find_steamapps_dirs(steam_dir):
        try:
            files = os.listdir(sa)
        except Exception:
            continue
        for fn in files:
            m = re.match(r'appmanifest_(\d+)\.acf$', fn, re.I)
            if not m:
                continue
            path = os.path.join(sa, fn)
            try:
                text = open(path, 'rb').read().decode('utf-8-sig')
            except Exception:
                continue
            name = _field(text, 'name')
            appid = _field(text, 'appid') or m.group(1)
            if name:
                items.append({'appid': appid, 'path': path,
                              'text': text, 'name': name})
    return items


def name_file_paths(steam_dir=None):
    """返回保存游戏名的文件：appinfo 分片缓存 + 各库 appmanifest 清单"""
    sd = steam_dir or find_steam_dir()
    if not sd:
        return []
    paths = []
    ad = os.path.join(sd, 'appcache', 'appinfo')
    try:
        with os.scandir(ad) as it:
            for e in it:
                if e.name.lower().endswith('.vdf'):
                    paths.append(e.path)
    except OSError:
        pass
    for sa in find_steamapps_dirs(sd):
        try:
            with os.scandir(sa) as it:
                for e in it:
                    ln = e.name.lower()
                    if ln.startswith('appmanifest_') and ln.endswith('.acf'):
                        paths.append(e.path)
        except OSError:
            pass
    paths.sort(key=lambda x: x.lower())
    return paths


# ------------------------------------------------------------ 运行状态 / 启停

def steam_running():
    try:
        out = subprocess.run(
            ['tasklist', '/FI', 'IMAGENAME eq steam.exe'],
            capture_output=True, text=True, encoding='gbk', errors='replace',
            creationflags=_NO_WINDOW)
        return 'steam.exe' in out.stdout.lower()
    except Exception:
        return False


def _steam_helpers_running():
    try:
        out = subprocess.run(
            ['tasklist', '/FI', 'IMAGENAME eq steamwebhelper.exe'],
            capture_output=True, text=True, encoding='gbk', errors='replace',
            creationflags=_NO_WINDOW)
        return 'steamwebhelper.exe' in out.stdout.lower()
    except Exception:
        return False


def close_steam(wait=15):
    """关闭 Steam 客户端并等待完全退出。

    优先用 steam.exe -shutdown 优雅退出，成功不了再 taskkill；
    主进程退出后还会等 webhelper 等子进程收尾，避免新启动的 Steam
    因为残留进程或文件占用而闪退。
    """
    if not steam_running():
        return True

    d = find_steam_dir()
    exe = os.path.join(d, 'steam.exe') if d else ''
    if exe and os.path.exists(exe):
        try:
            subprocess.Popen([exe, '-shutdown'], cwd=d,
                             stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)
        except Exception:
            pass
        for _ in range(wait * 2):
            if not steam_running():
                break
            time.sleep(0.5)

    if steam_running():
        subprocess.run(['taskkill', '/F', '/T', '/IM', 'steam.exe'],
                       capture_output=True, creationflags=_NO_WINDOW)
        for _ in range(12):
            if not steam_running():
                break
            time.sleep(0.5)

    # 等 steamwebhelper 等子进程退出
    for _ in range(10):
        if not _steam_helpers_running():
            break
        time.sleep(0.5)
    if _steam_helpers_running():
        subprocess.run(['taskkill', '/F', '/IM', 'steamwebhelper.exe'],
                       capture_output=True, creationflags=_NO_WINDOW)
        time.sleep(0.8)

    # 给 Steam 留一点释放 IPC / 缓存文件句柄的时间
    time.sleep(1.5)
    return not steam_running()


def launch_steam():
    d = find_steam_dir()
    if not d:
        return False
    exe = os.path.join(d, 'steam.exe')
    if not os.path.exists(exe):
        return False
    # 记录本次 Steam 是 LibCN 自己启动的，并保存写入后的名称文件签名作为监测基线
    core.write_launch_intent('steam', core.stat_signature(name_file_paths(d)))
    if getattr(sys, 'frozen', False):
        # 与 Epic 一样：启动时去掉 PyInstaller 的 _internal PATH，避免子进程锁住运行库
        internal = os.path.join(
            os.path.dirname(os.path.abspath(sys.executable)), '_internal')
        env = os.environ.copy()
        parts = [p for p in env.get('PATH', '').split(os.pathsep)
                 if not p or os.path.normcase(os.path.abspath(p))
                 != os.path.normcase(os.path.abspath(internal))]
        env['PATH'] = os.pathsep.join(parts)
        subprocess.Popen([exe], env=env, cwd=d)
        return True
    os.startfile(exe)
    return True


# ------------------------------------------------------------ 原始英文名记录

def load_sources():
    if os.path.exists(SOURCES_FILE):
        try:
            d = json.load(open(SOURCES_FILE, encoding='utf-8'))
            if isinstance(d, dict):
                return d
        except Exception:
            pass
    return {}


def save_sources(d):
    tmp = SOURCES_FILE + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as fp:
        json.dump(d, fp, ensure_ascii=False, indent=1)
    os.replace(tmp, SOURCES_FILE)


# ------------------------------------------------------------ 读取

def read_all():
    """
    返回 Steam 游戏库（已安装 + 未安装 + 家庭库共享）：
    [{key(appid), title, source, kind, installed, ...}]
    """
    steam_dir = find_steam_dir()
    if not steam_dir:
        return []
    sources = load_sources()
    manifests = _read_manifests(steam_dir)
    manifest_ids = set()
    for it in manifests:
        try:
            manifest_ids.add(int(it['appid']))
        except ValueError:
            pass
    apps = steam_appinfo.read_apps(steam_dir)
    rows = []

    # 1) 未安装 / 家庭库：来自 appinfo 缓存，只保留游戏类型
    for appid, info in apps.items():
        if appid in manifest_ids:
            continue
        if info.get('type') not in ('Game', 'game'):
            continue
        name = info['name']
        if core.has_cn(name):
            source = sources.get(str(appid)) or name
        else:
            source = name
        rows.append({
            'key': appid,
            'title': name,
            'source': source,
            'libTitle': name,
            'kind': 'game',
            'installed': False,
        })

    # 2) 已安装：Steam 中文界面实际显示的是 appinfo 里的名字
    #    （name_localized.schinese 优先），appmanifest 的 name 只作后备。
    for it in manifests:
        name, appid = it['name'], it['appid']
        try:
            info = apps.get(int(appid))
        except ValueError:
            info = None
        if info and info.get('name'):
            name = info['name']
        # 当前名已经是中文（之前写入过）时，用记录下来的英文原名继续查词表
        if core.has_cn(name):
            source = sources.get(appid) or name
        else:
            source = name
        rows.append({
            'key': appid,
            'title': name,
            'source': source,
            'libTitle': name,
            'kind': 'game',
            'installed': True,
            'path': it['path'],
        })
    return rows


# ------------------------------------------------------------ 写入与备份

def _vdf_escape(s):
    return s.replace('\\', '\\\\').replace('"', '\\"')


def _replace_name(text, new_name):
    """只替换 appmanifest 顶层的第一个 "name" 字段"""
    return re.sub(
        r'(?m)^(\s*"name"\s+)"(?:[^"\\]|\\.)*"',
        lambda m: m.group(1) + '"' + _vdf_escape(new_name) + '"',
        text, count=1)


def backup_current(items, appinfo_files=None):
    """备份 appmanifest 与将要修改的 appinfo 分片到 backups_steam/<时间>/，返回备份目录"""
    bkdir = os.path.join(BACKUP_ROOT, time.strftime('%Y%m%d_%H%M%S'))
    if os.path.exists(bkdir):
        i = 1
        while os.path.exists(f'{bkdir}_{i}'):
            i += 1
        bkdir = f'{bkdir}_{i}'
    os.makedirs(bkdir, exist_ok=True)
    info = {'manifests': {}, 'appinfo': []}
    for it in items:
        fn = os.path.basename(it['path'])
        shutil.copy2(it['path'], os.path.join(bkdir, fn))
        info['manifests'][fn] = it['path']
    if appinfo_files:
        adir = os.path.join(bkdir, 'appinfo')
        os.makedirs(adir, exist_ok=True)
        for p in appinfo_files:
            fn = os.path.basename(p)
            shutil.copy2(p, os.path.join(adir, fn))
            info['appinfo'].append(fn)
    with open(os.path.join(bkdir, 'backup_info.json'), 'w',
              encoding='utf-8') as fp:
        json.dump(info, fp, ensure_ascii=False, indent=1)
    return bkdir


def apply_to_manifests(lookup=None, progress=None):
    """
    把词表写进 Steam 游戏库：
      - 已安装游戏：appmanifest 的 name 字段
      - 未安装 / 家庭库游戏：appinfo 缓存里 common.name（只改 Game 类型）
    返回 (改写条目数, 未匹配列表, 备份目录)
    """
    if lookup is None:
        lookup = core.Lookup('steam')
    steam_dir = find_steam_dir()
    if not steam_dir:
        return 0, [], ''
    items = _read_manifests(steam_dir)
    shard_items = steam_appinfo.load_shards(steam_dir)

    # 先算出已安装游戏的目标译名；同一 appid 也用于同步 appinfo 缓存
    sources = load_sources()
    app_display = {}
    for item in shard_items:
        sh = item['shard']
        for rec in sh['records']:
            dn = steam_appinfo.get_display_name(sh, rec)
            if dn:
                app_display[rec['appid']] = dn

    manifest_rows = []
    manifest_zh = {}
    for it in items:
        name, appid = it['name'], it['appid']
        en = (sources.get(appid) or name) if core.has_cn(name) else name
        try:
            appid_int = int(appid)
        except (TypeError, ValueError):
            appid_int = None
        disp = app_display.get(appid_int) if appid_int is not None else None
        # 手动译名优先（可能针对清单原名，也可能针对 appinfo 里的中文显示名）
        manual = lookup.manual_zh(en) or (lookup.manual_zh(disp) if disp else '')
        cleaned_name, cand_name = ((core.mixed_cleanup(name, lookup)
                                    if core.has_cn(name) else (name, '')))
        if manual:
            zh = manual
        elif disp and core.has_cn(disp):
            # appinfo 在 Steam 中文界面已经显示中文：清单同步成同名，避免版本名被缩写
            cleaned_disp, cand_disp = core.mixed_cleanup(disp, lookup)
            if cleaned_disp != disp:
                zh = cleaned_disp
                en = cand_disp
            else:
                # 词表里直接收录了中英混写显示名的纯中文写法
                zh_disp = lookup.zh(disp, appid=appid)
                if zh_disp and zh_disp != disp and core.has_cn(zh_disp):
                    zh = zh_disp
                else:
                    zh = disp
        elif cleaned_name != name:
            zh = cleaned_name
            en = cand_name
        else:
            zh = lookup.zh(en, appid=appid)
        manifest_rows.append((it, en, zh))
        if appid_int is not None:
            manifest_zh[appid_int] = zh

    # 先算出 appinfo 需要改哪些名称。
    # 注意：
    # - 当前名已经是中文时也要检查，用户为它保存过手动译名时要能覆盖；
    # - 已安装应用的 appinfo 名称可能和清单名不同（如 Godot / Godot Engine），
    #   直接沿用清单按 appid 算出的译名；
    # - 非游戏类型（工具/应用）默认保留英文，只有用户手动改过才改。
    plan = []
    missed = []
    for item in shard_items:
        sh = item['shard']
        for rec in sh['records']:
            typ = steam_appinfo.get_type(sh, rec)
            name = steam_appinfo.get_name(sh, rec)
            if not name:
                continue
            appid = rec['appid']
            appid_str = str(appid)
            zh = manifest_zh.get(appid) or ''
            src_en = ''
            manual_hit = False
            if not zh and typ in ('Game', 'game'):
                prev = sources.get(appid_str)
                if prev and core.has_cn(name):
                    zh = lookup.zh(prev, appid=appid)
                if not zh:
                    if core.has_cn(name):
                        zh = lookup.manual_zh(name)
                        if zh:
                            manual_hit = True
                        else:
                            cleaned, cand = core.mixed_cleanup(name, lookup)
                            if cleaned != name:
                                zh = cleaned
                                src_en = cand
                            else:
                                # 词表里直接收录了中英混写名的纯中文写法
                                zh2 = lookup.zh(name, appid=appid)
                                if zh2 and zh2 != name and core.has_cn(zh2):
                                    zh = zh2
                    else:
                        zh = lookup.zh(name, appid=appid)
            if not zh and typ not in ('Game', 'game'):
                zh = lookup.manual_zh(name)
                manual_hit = bool(zh)
            if zh and core.has_cn(zh) and not manual_hit:
                cleaned_zh, cand_zh = core.mixed_cleanup(zh, lookup)
                if cleaned_zh != zh:
                    zh = cleaned_zh
                    src_en = src_en or cand_zh
            if zh and zh != name:
                plan.append((item, rec, name, zh, src_en))
            elif (typ in ('Game', 'game') and not core.has_cn(name)
                  and core.status_of(name) != 'zh'):
                missed.append(name)

    if not items and not plan:
        return 0, [], ''
    changed_files = sorted({item['path'] for item, _, _, _, _ in plan})
    bkdir = backup_current(items, changed_files)

    changed_ids = set()
    changed_sources = False
    total_steps = max(1, len(items) + len(plan))
    step = 0

    # 1) 已安装游戏：改写 appmanifest
    for it, en, zh in manifest_rows:
        name, appid = it['name'], it['appid']
        if en and not core.has_cn(en) and sources.get(appid) != en:
            sources[appid] = en
            changed_sources = True
        if zh and zh != name:
            new_text = _replace_name(it['text'], zh)
            if new_text and new_text != it['text']:
                tmp = it['path'] + '.tmp'
                with open(tmp, 'w', encoding='utf-8', newline='') as fp:
                    fp.write(new_text)
                os.replace(tmp, it['path'])
                changed_ids.add(str(appid))
        elif not zh and core.status_of(name) != 'zh':
            missed.append(name)
        step += 1
        if progress:
            progress(step, total_steps)

    # 2) 未安装 / 家庭库游戏：改写 appinfo 分片缓存里的 common.name
    touched = set()
    for item, rec, old_name, zh, src_en in plan:
        if steam_appinfo.set_name(item['shard'], rec, zh):
            appid = str(rec['appid'])
            if old_name and not sources.get(appid):
                sources[appid] = src_en or old_name
                changed_sources = True
            changed_ids.add(appid)
            touched.add(item['path'])
        step += 1
        if progress:
            progress(step, total_steps)
    for item in shard_items:
        if item['path'] not in touched:
            continue
        data = steam_appinfo.encode_shard(item['shard'])
        tmp = item['path'] + '.tmp'
        with open(tmp, 'wb') as fp:
            fp.write(data)
        os.replace(tmp, item['path'])

    if changed_sources:
        save_sources(sources)
    return len(changed_ids), sorted(set(missed)), bkdir


def list_backups():
    if not os.path.isdir(BACKUP_ROOT):
        return []
    return sorted((os.path.join(BACKUP_ROOT, d)
                   for d in os.listdir(BACKUP_ROOT)
                   if os.path.isdir(os.path.join(BACKUP_ROOT, d))),
                  reverse=True)


def restore_backup(bkdir):
    """从备份目录还原 appmanifest 与 appinfo 分片"""
    if steam_running():
        return False, 'Steam 正在运行，请先退出'
    info = {}
    try:
        p = os.path.join(bkdir, 'backup_info.json')
        if os.path.exists(p):
            info = json.load(open(p, encoding='utf-8'))
    except Exception:
        info = {}
    if isinstance(info.get('manifests'), dict):
        manifest_info = info['manifests']
        appinfo_list = info.get('appinfo') or []
    else:
        manifest_info = info
        appinfo_list = []
    n = 0
    for fn in os.listdir(bkdir):
        if fn == 'backup_info.json' or not fn.lower().endswith('.acf'):
            continue
        src = os.path.join(bkdir, fn)
        target = manifest_info.get(fn)
        if not target or not os.path.isdir(os.path.dirname(target)):
            # 游戏库目录可能被移动过：按 appid 重新找当前位置
            m = re.match(r'appmanifest_(\d+)\.acf$', fn, re.I)
            target = None
            if m:
                for it in _read_manifests():
                    if it['appid'] == m.group(1):
                        target = it['path']
                        break
        if target:
            shutil.copy2(src, target)
            n += 1
    adir_src = os.path.join(bkdir, 'appinfo')
    steam_dir = find_steam_dir()
    if appinfo_list and steam_dir and os.path.isdir(adir_src):
        adir_dst = os.path.join(steam_dir, 'appcache', 'appinfo')
        if os.path.isdir(adir_dst):
            for fn in appinfo_list:
                src = os.path.join(adir_src, fn)
                if os.path.isfile(src):
                    shutil.copy2(src, os.path.join(adir_dst, fn))
                    n += 1
    return n > 0, f'已还原 {n} 个文件'
