# -*- coding: utf-8 -*-
"""
LibCN 库译 —— 自动守护（后台轻量修复）

两种模式（都在设置里手动开启，默认关闭，不影响旧版行为）：
  1. 常驻守护（--guard-daemon）：开机自启，后台轮询进程状态，平台退出后自动修复
  2. 计划任务巡检（--guard-once）：Windows 计划任务每 10 分钟静默检查一次，不常驻进程

守护进程尽量轻量：平时只用 ctypes 快照查进程 + 偶尔 stat 几个文件，
不启动子进程、不加载 Tk/界面库；只有检测到文件变化且平台未运行时才读取词表并写入。
"""
import ctypes
import ctypes.wintypes as wt
import hashlib
import json
import os
import subprocess
import sys
import time

DATA_DIR = os.path.join(
    os.environ.get('LOCALAPPDATA') or os.path.expanduser('~'), 'LibCN')
SETTINGS_FILE = os.path.join(DATA_DIR, 'settings.json')
STATE_FILE = os.path.join(DATA_DIR, 'guard_state.json')
LOG_FILE = os.path.join(DATA_DIR, 'guard.log')

TASK_NAME = 'LibCNGuard'
RUN_KEY = r'Software\Microsoft\Windows\CurrentVersion\Run'
RUN_VALUE = 'LibCNGuard'

DEFAULT_SETTINGS = {
    'guard_enabled': False,      # 总开关：开机自启动并自动修复
    'task_mode': False,          # True=计划任务轻量巡检；False=常驻后台守护
    'steam_post_verify': False,  # Steam 启动后校验，发现被改回时自动二次修复（仅常驻守护模式）
    'steam_verify_manual': False,  # 二级开关：手动启动 Steam 时也自动二次修复（无游戏运行时）
    'epic_post_verify': False,   # Epic 启动后校验，发现被改回时自动二次修复（仅常驻守护模式）
    'epic_verify_manual': False,  # 二级开关：手动启动 Epic 时也自动二次修复（无游戏运行时）
}

_mutex_handle = None
# 隐藏子进程控制台窗口（调用 schtasks 等控制台程序时不闪黑框）
_NO_WINDOW = 0x08000000 if os.name == 'nt' else 0


# ------------------------------------------------------------ 设置与状态

def _normalize_settings(d):
    """计划任务轻量巡检不常驻进程，不支持启动后校验；二级开关依赖对应一级开关"""
    out = {k: bool(d.get(k, DEFAULT_SETTINGS[k])) for k in DEFAULT_SETTINGS}
    if out['task_mode']:
        out['steam_post_verify'] = False
        out['epic_post_verify'] = False
    if not out['steam_post_verify']:
        out['steam_verify_manual'] = False
    if not out['epic_post_verify']:
        out['epic_verify_manual'] = False
    return out


def load_settings():
    d = dict(DEFAULT_SETTINGS)
    try:
        raw = json.load(open(SETTINGS_FILE, encoding='utf-8'))
        if isinstance(raw, dict):
            for k in DEFAULT_SETTINGS:
                if k in raw:
                    d[k] = bool(raw[k])
    except Exception:
        pass
    return _normalize_settings(d)


def save_settings(d):
    out = _normalize_settings(d)
    os.makedirs(DATA_DIR, exist_ok=True)
    tmp = SETTINGS_FILE + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as fp:
        json.dump(out, fp, ensure_ascii=False, indent=1)
    os.replace(tmp, SETTINGS_FILE)
    return out


def load_state():
    try:
        raw = json.load(open(STATE_FILE, encoding='utf-8'))
        return raw if isinstance(raw, dict) else {}
    except Exception:
        return {}


def save_state(state):
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
        tmp = STATE_FILE + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as fp:
            json.dump(state, fp, ensure_ascii=False, indent=1)
        os.replace(tmp, STATE_FILE)
    except Exception:
        pass


def _log(msg):
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
        if os.path.exists(LOG_FILE) and os.path.getsize(LOG_FILE) > 200 * 1024:
            raw = open(LOG_FILE, 'rb').read()[-60 * 1024:]
            open(LOG_FILE, 'wb').write(raw)
        with open(LOG_FILE, 'a', encoding='utf-8') as fp:
            fp.write(time.strftime('%Y-%m-%d %H:%M:%S ') + msg + '\n')
    except Exception:
        pass


# ------------------------------------------------------------ 轻量进程检测（纯 ctypes，不 spawn tasklist）

class _PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ('dwSize', wt.DWORD),
        ('cntUsage', wt.DWORD),
        ('th32ProcessID', wt.DWORD),
        ('th32DefaultHeapID', ctypes.c_void_p),
        ('th32ModuleID', wt.DWORD),
        ('cntThreads', wt.DWORD),
        ('th32ParentProcessID', wt.DWORD),
        ('pcPriClassBase', ctypes.c_long),
        ('dwFlags', wt.DWORD),
        ('szExeFile', wt.WCHAR * 260),
    ]


def process_names():
    """返回当前进程名小写集合；失败时退回空集合"""
    names = set()
    k32 = ctypes.windll.kernel32
    k32.CreateToolhelp32Snapshot.restype = ctypes.c_void_p
    k32.CreateToolhelp32Snapshot.argtypes = [wt.DWORD, wt.DWORD]
    k32.Process32FirstW.argtypes = [ctypes.c_void_p, ctypes.POINTER(_PROCESSENTRY32W)]
    k32.Process32FirstW.restype = wt.BOOL
    k32.Process32NextW.argtypes = [ctypes.c_void_p, ctypes.POINTER(_PROCESSENTRY32W)]
    k32.Process32NextW.restype = wt.BOOL
    k32.CloseHandle.argtypes = [ctypes.c_void_p]
    k32.CloseHandle.restype = wt.BOOL
    snap = k32.CreateToolhelp32Snapshot(0x00000002, 0)
    if not snap or snap == ctypes.c_void_p(-1).value:
        return names
    try:
        entry = _PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(entry)
        ok = k32.Process32FirstW(snap, ctypes.byref(entry))
        while ok:
            if entry.szExeFile:
                names.add(entry.szExeFile.lower())
            ok = k32.Process32NextW(snap, ctypes.byref(entry))
    finally:
        k32.CloseHandle(snap)
    return names


def _steam_running(procs=None):
    procs = process_names() if procs is None else procs
    return 'steam.exe' in procs


def _epic_running(procs=None):
    procs = process_names() if procs is None else procs
    return 'epicgameslauncher.exe' in procs


def _launch_intent(name, max_age=180):
    """平台是否是在最近 max_age 秒内由 LibCN 自己启动的（脚本/一键汉化）"""
    try:
        p = os.path.join(DATA_DIR, '%s_launch.intent' % name)
        with open(p, encoding='utf-8') as fp:
            ts = float(fp.read().strip())
        return 0 <= time.time() - ts <= max_age
    except Exception:
        return False


def _steam_launch_intent(max_age=180):
    return _launch_intent('steam', max_age)


def _epic_launch_intent(max_age=300):
    return _launch_intent('epic', max_age)


def _any_process_under(prefixes):
    """是否有正在运行的进程，其可执行文件路径位于给定目录/路径前缀下"""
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
    snap = k32.CreateToolhelp32Snapshot(0x00000002, 0)
    if not snap or snap == ctypes.c_void_p(-1).value:
        return False
    try:
        entry = _PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(entry)
        ok = k32.Process32FirstW(snap, ctypes.byref(entry))
        while ok:
            pid = entry.th32ProcessID
            ok = k32.Process32NextW(snap, ctypes.byref(entry))
            if not pid:
                continue
            h = k32.OpenProcess(0x1000, False, pid)   # PROCESS_QUERY_LIMITED_INFORMATION
            if not h:
                continue
            try:
                buf = ctypes.create_unicode_buffer(1024)
                size = wt.DWORD(1024)
                if k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
                    path = os.path.normcase(os.path.abspath(buf.value))
                    if any(path.startswith(pre) for pre in prefixes):
                        return True
            finally:
                k32.CloseHandle(h)
    finally:
        k32.CloseHandle(snap)
    return False


def _steam_game_running():
    """是否有 Steam 游戏正在运行（用户正在玩时绝不打断）

    只统计安装清单里类型为 Game 的条目；Wallpaper Engine 等常驻工具/应用不算。
    """
    try:
        import steam_store
        import steam_appinfo
        sd = steam_store.find_steam_dir()
        if not sd:
            return False
        apps = steam_appinfo.read_apps(sd)
        lib_dirs = steam_store.find_steamapps_dirs(sd)
        prefixes = []
        for it in steam_store._read_manifests(sd):
            installdir = steam_store._field(it['text'], 'installdir')
            if not installdir:
                continue
            try:
                aid = int(it['appid'])
            except (TypeError, ValueError):
                continue
            typ = (apps.get(aid) or {}).get('type') or ''
            # 工具/应用类（Wallpaper Engine、Steamworks、Godot 等）不算在玩游戏
            if typ and typ.lower() != 'game':
                continue
            for sa in lib_dirs:
                p = os.path.normcase(os.path.abspath(
                    os.path.join(sa, 'common', installdir)))
                prefixes.append(p + os.sep)
        if not prefixes:
            return False
        return _any_process_under(prefixes)
    except Exception:
        return False


def _epic_game_running():
    """是否有 Epic 游戏正在运行（按已安装清单的安装目录匹配进程路径）"""
    try:
        pd = os.path.join(
            os.environ.get('ProgramData') or r'C:\ProgramData',
            'Epic', 'EpicGamesLauncher', 'Data', 'Manifests')
        prefixes = []
        if os.path.isdir(pd):
            for fn in os.listdir(pd):
                if not fn.lower().endswith('.item'):
                    continue
                try:
                    d = json.load(open(os.path.join(pd, fn), encoding='utf-8'))
                except Exception:
                    continue
                loc = d.get('InstallLocation') or ''
                if loc:
                    prefixes.append(os.path.normcase(
                        os.path.abspath(loc)) + os.sep)
        # 新版清单目录不存在时退回 LauncherInstalled.dat
        if not prefixes:
            dat = os.path.join(
                os.environ.get('ProgramData') or r'C:\ProgramData',
                'Epic', 'UnrealEngineLauncher', 'LauncherInstalled.dat')
            try:
                lst = json.load(open(dat, encoding='utf-8')).get(
                    'InstallationList') or []
                for it in lst:
                    loc = it.get('InstallLocation') or ''
                    if loc:
                        prefixes.append(os.path.normcase(
                            os.path.abspath(loc)) + os.sep)
            except Exception:
                pass
        if not prefixes:
            return False
        return _any_process_under(prefixes)
    except Exception:
        return False


def _acquire_daemon_mutex():
    global _mutex_handle
    k32 = ctypes.windll.kernel32
    k32.CreateMutexW.restype = ctypes.c_void_p
    k32.CreateMutexW.argtypes = [ctypes.c_void_p, wt.BOOL, wt.LPCWSTR]
    k32.CloseHandle.argtypes = [ctypes.c_void_p]
    h = k32.CreateMutexW(None, False, 'Local\\LibCNGuardDaemon')
    if not h:
        return False
    if k32.GetLastError() == 183:   # ERROR_ALREADY_EXISTS
        k32.CloseHandle(h)
        return False
    _mutex_handle = h
    return True


# ------------------------------------------------------------ 文件变化签名

def _hash_paths(paths):
    h = hashlib.sha1()
    for p in paths:
        try:
            st = os.stat(p)
            h.update(('%s|%s|%s|' % (p, st.st_size, st.st_mtime_ns)).encode('utf-8', 'replace'))
        except OSError:
            h.update(('%s|-|' % p).encode('utf-8', 'replace'))
    return h.hexdigest()


def _extra_paths():
    import libcn_core as core
    return [
        core.USER_NAMES,
        os.path.join(DATA_DIR, 'synced_names.json'),
        os.path.join(core.HERE, 'libcn_names_cn.py'),
    ]


def _steam_signature():
    try:
        import steam_store
        sd = steam_store.find_steam_dir()
        if not sd:
            return 'none'
        paths = []
        ad = os.path.join(sd, 'appcache', 'appinfo')
        try:
            with os.scandir(ad) as it:
                for e in it:
                    if e.name.lower().endswith('.vdf'):
                        paths.append(e.path)
        except OSError:
            pass
        for sa in steam_store.find_steamapps_dirs(sd):
            try:
                with os.scandir(sa) as it:
                    for e in it:
                        ln = e.name.lower()
                        if ln.startswith('appmanifest_') and ln.endswith('.acf'):
                            paths.append(e.path)
            except OSError:
                pass
        paths.sort(key=lambda x: x.lower())
        return _hash_paths(paths + _extra_paths())
    except Exception:
        return 'error'


def _epic_signature():
    try:
        import libcn_core as core
        paths = [core.CATALOG, core.find_library_cache() or '']
        return _hash_paths(paths + _extra_paths())
    except Exception:
        return 'error'


# ------------------------------------------------------------ 待修复检测与写入

def _steam_pending():
    import libcn_core as core
    import steam_store
    rows = steam_store.read_all()
    if not rows:
        return 0
    lk = core.Lookup('steam')
    n = 0
    for r in rows:
        t = r.get('title') or ''
        src = r.get('source') or t
        key = r.get('key')
        if not core.has_cn(t):
            # 纯英文：词表/手动译名能译成中文才算待修复
            zh = lk.zh(src, appid=key) or lk.zh(t, appid=key)
            if zh and zh != t:
                n += 1
        else:
            # 已是中文（含官方中英混写）：用户手动译名、可清理的中英混写、
            # 词表直接收录的混写词条都算待修复
            zh = lk.manual_zh(t)
            if zh and zh != t:
                n += 1
            elif core.mixed_cleanup(t, lk)[0] != t:
                n += 1
            else:
                z2 = lk.zh(t)
                if z2 and z2 != t and core.has_cn(z2):
                    n += 1
    return n


def _epic_pending():
    import libcn_core as core
    rows = core.read_all()
    if not rows:
        return 0
    lk = core.Lookup('epic')
    n = 0
    for r in rows:
        t = r.get('title') or ''
        src = r.get('source') or t
        if not core.has_cn(t):
            zh = lk.zh(src) or lk.zh(t)
            if zh and zh != t:
                n += 1
        else:
            zh = lk.manual_zh(t)
            if zh and zh != t:
                n += 1
            elif core.mixed_cleanup(t, lk)[0] != t:
                n += 1
            else:
                z2 = lk.zh(t)
                if z2 and z2 != t and core.has_cn(z2):
                    n += 1
    return n


STEAM_LOGIN_VERIFY_DELAY = 3    # 登录成功后等界面/缓存稳定再校验
STEAM_VERIFY_FALLBACK = 120     # 读不到登录日志时的兜底等待时间


def _steam_log_size(sd):
    try:
        return os.path.getsize(os.path.join(sd, 'logs', 'connection_log.txt'))
    except OSError:
        return 0


def _steam_login_since(sd, offset):
    """读取 connection_log 自 offset 起的新内容，判断是否出现登录成功记录"""
    p = os.path.join(sd, 'logs', 'connection_log.txt')
    try:
        size = os.path.getsize(p)
        if size <= offset:
            return False, offset
        with open(p, 'rb') as f:
            f.seek(offset)
            chunk = f.read(min(size - offset, 2 * 1024 * 1024))
        text = chunk.decode('utf-8', 'replace')
        ok = ('[Logged On' in text
              or ("RecvMsgClientLogOnResponse() :" in text and "'OK'" in text))
        return ok, size
    except OSError:
        return False, offset


def _repair_platform(platform):
    """只在平台未运行时执行；返回 (是否成功, 修复条目数)"""
    try:
        if platform == 'steam':
            if 'steam.exe' in process_names() or 'steamwebhelper.exe' in process_names():
                return False, 0
            import libcn_core as core
            import steam_store
            if _steam_pending() <= 0:
                return True, 0
            n, _missed, bk = steam_store.apply_to_manifests(
                lookup=core.Lookup('steam'))
            if n:
                _log('Steam 自动修复 %d 项（备份 %s）' % (n, bk))
            return True, n
        else:
            if 'epicgameslauncher.exe' in process_names():
                return False, 0
            import libcn_core as core
            if _epic_pending() <= 0:
                return True, 0
            n, _missed, bk = core.apply_to_cache(lookup=core.Lookup('epic'))
            if n:
                _log('Epic 自动修复 %d 项（备份 %s）' % (n, bk))
            return True, n
    except Exception as e:
        _log('%s 自动修复失败：%s' % (platform, e))
        return False, 0


def _check_platform(platform, state):
    """签名变化且平台未运行时检查并修复；返回修复条目数"""
    if platform == 'steam':
        if 'steam.exe' in process_names() or 'steamwebhelper.exe' in process_names():
            return 0
        key = 'steam_sig'
        sig = _steam_signature()
    else:
        if 'epicgameslauncher.exe' in process_names():
            return 0
        key = 'epic_sig'
        sig = _epic_signature()
    if state.get(key) == sig:
        return 0
    ok, n = _repair_platform(platform)
    if ok:
        state[key] = _steam_signature() if platform == 'steam' else _epic_signature()
        state[platform + '_checked_at'] = time.time()
        save_state(state)
    return n


# ------------------------------------------------------------ 开机自启 / 计划任务

def _python_gui_command():
    """返回 (可执行文件, 脚本参数前缀)，用于源码方式运行守护"""
    python = sys.executable
    if os.path.basename(python).lower() == 'python.exe':
        pyw = os.path.join(os.path.dirname(python), 'pythonw.exe')
        if os.path.exists(pyw):
            python = pyw
    script = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                          'libcn_gui.py')
    return python, '"%s"' % script


def _exec_and_arguments(once=False):
    flag = '--guard-once' if once else '--guard-daemon'
    if getattr(sys, 'frozen', False):
        return os.path.abspath(sys.executable), flag
    python, script_arg = _python_gui_command()
    return python, script_arg + ' ' + flag


def _install_autostart(once=False):
    """写入 HKCU Run（普通用户无需管理员权限）"""
    try:
        import winreg
        exe, args = _exec_and_arguments(once=once)
        cmd = '"%s" %s' % (exe, args)
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0,
                            winreg.KEY_SET_VALUE) as k:
            winreg.SetValueEx(k, RUN_VALUE, 0, winreg.REG_SZ, cmd)
        return True
    except Exception:
        return False


def install_watch_autostart():
    """开机自动启动常驻守护"""
    return _install_autostart(once=False)


def install_once_autostart():
    """开机自动执行一次巡检（计划任务模式用）"""
    return _install_autostart(once=True)


def remove_watch_autostart():
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0,
                            winreg.KEY_SET_VALUE) as k:
            try:
                winreg.DeleteValue(k, RUN_VALUE)
            except FileNotFoundError:
                pass
    except Exception:
        pass


def install_scheduled_task():
    """注册每 10 分钟运行一次的静默计划任务，返回 (ok, 错误信息)。

    普通用户没有权限创建“登录触发(ONLOGON)”任务，所以登录时的一次巡检
    由 HKCU Run 里的 --guard-once 负责，这里只负责周期巡检。
    """
    # 说明：只使用普通用户可创建的 /SC MINUTE 任务，避免 ONLOGON 需要管理员权限
    try:
        exe, args = _exec_and_arguments(once=True)
        tr = '"%s" %s' % (exe, args)
        res = subprocess.run(
            ['schtasks', '/Create', '/TN', TASK_NAME, '/TR', tr,
             '/SC', 'MINUTE', '/MO', '10', '/F'],
            capture_output=True, text=True, encoding='gbk', errors='replace',
            creationflags=_NO_WINDOW)
        if res.returncode == 0:
            return True, ''
        return False, (res.stderr or res.stdout or 'schtasks 返回错误').strip()
    except Exception as e:
        return False, str(e)


def remove_scheduled_task():
    try:
        subprocess.run(['schtasks', '/Delete', '/TN', TASK_NAME, '/F'],
                       capture_output=True, text=True,
                       encoding='gbk', errors='replace',
                       creationflags=_NO_WINDOW)
    except Exception:
        pass


def _scheduled_task_exists():
    try:
        res = subprocess.run(['schtasks', '/Query', '/TN', TASK_NAME],
                             capture_output=True, creationflags=_NO_WINDOW)
        return res.returncode == 0
    except Exception:
        return False


def _spawn_guard(once=False):
    exe, args = _exec_and_arguments(once=once)
    if getattr(sys, 'frozen', False):
        argv = [exe, '--guard-once' if once else '--guard-daemon']
    else:
        python, script_arg = _python_gui_command()
        script = script_arg.strip('"')
        argv = [python, script, '--guard-once' if once else '--guard-daemon']
    flags = 0x00000008 | 0x00000200   # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    try:
        subprocess.Popen(argv, stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         creationflags=flags, close_fds=True)
        return True
    except Exception as e:
        _log('启动守护进程失败：%s' % e)
        return False


def start_watch_daemon():
    return _spawn_guard(once=False)


def start_once_process():
    return _spawn_guard(once=True)


def apply_settings(new_settings):
    """保存设置并同步开机自启 / 计划任务 / 守护进程；返回 (ok, message)"""
    old = load_settings()
    new = save_settings(new_settings)
    if not new['guard_enabled']:
        remove_watch_autostart()
        remove_scheduled_task()
        return True, '已关闭自动守护，行为与之前一致'
    if new['task_mode']:
        ok, err = install_scheduled_task()
        if not ok:
            save_settings(old)
            if old.get('guard_enabled'):
                if old.get('task_mode'):
                    install_scheduled_task()
                    install_once_autostart()
                else:
                    install_watch_autostart()
                    start_watch_daemon()
            return False, '计划任务创建失败：%s' % err
        install_once_autostart()
        start_once_process()
        return True, ('已开启计划任务轻量巡检（登录时 + 每 10 分钟静默检查一次）；'
                      'Steam / Epic 启动后校验仅常驻守护模式支持，已自动关闭')
    remove_scheduled_task()
    install_watch_autostart()
    start_watch_daemon()
    return True, '已开启自动守护：开机自启，平台退出后自动修复'


def ensure_running():
    """软件启动时调用：保持开机自启项和守护进程与设置一致"""
    s = load_settings()
    if not s.get('guard_enabled'):
        return
    if s.get('task_mode'):
        install_once_autostart()
        if not _scheduled_task_exists():
            install_scheduled_task()
    else:
        install_watch_autostart()
        start_watch_daemon()


# ------------------------------------------------------------ 守护主循环 / 单次巡检

def run_once():
    s = load_settings()
    if not s.get('guard_enabled') or not s.get('task_mode'):
        return 0
    state = load_state()
    procs = process_names()
    if 'steam.exe' not in procs and 'steamwebhelper.exe' not in procs:
        n = _check_platform('steam', state)
        if n:
            _log('计划任务巡检修复 Steam %d 项' % n)
    if 'epicgameslauncher.exe' not in procs:
        n = _check_platform('epic', state)
        if n:
            _log('计划任务巡检修复 Epic %d 项' % n)
    return 0


def run_daemon():
    s = load_settings()
    if not s.get('guard_enabled') or s.get('task_mode'):
        return 0
    if not _acquire_daemon_mutex():
        return 0
    _log('守护进程已启动（pid=%d）' % os.getpid())
    state = load_state()
    procs = process_names()
    steam_run = 'steam.exe' in procs
    epic_run = 'epicgameslauncher.exe' in procs

    # 启动时先检查一次未运行的平台（处理关闭软件期间被改回的情况）
    if not steam_run and 'steamwebhelper.exe' not in procs:
        _check_platform('steam', state)
    if not epic_run:
        _check_platform('epic', state)

    steam_started_at = time.time() if steam_run else 0
    steam_login_at = 0
    steam_log_offset = 0
    steam_verify_done = True      # 守护启动时 Steam 已运行：本会话不做启动后校验
    epic_started_at = time.time() if epic_run else 0
    epic_verify_done = True       # 守护启动时 Epic 已运行：本会话不做启动后校验
    last_periodic = time.time()
    steam_exit_retry = False

    while True:
        time.sleep(5)
        s = load_settings()
        if not s.get('guard_enabled') or s.get('task_mode'):
            break
        now = time.time()
        procs = process_names()
        s_run = 'steam.exe' in procs
        e_run = 'epicgameslauncher.exe' in procs

        # 平台退出：等子进程收尾后自动修复
        if steam_run and not s_run:
            steam_exit_retry = False
            for _ in range(10):
                if 'steamwebhelper.exe' not in process_names():
                    break
                time.sleep(0.5)
            time.sleep(2.0)
            if 'steam.exe' in process_names():
                _log('Steam 退出后很快又重新启动，跳过本次退出修复')
            elif 'steamwebhelper.exe' in process_names():
                _log('Steam 已退出但子进程尚未收尾，稍后重试修复')
                steam_exit_retry = True
            else:
                n = _check_platform('steam', state)
                if n:
                    _log('Steam 退出后自动修复 %d 项' % n)
                else:
                    _log('Steam 退出后检查：无需修复')
        if steam_exit_retry:
            if s_run:
                steam_exit_retry = False
            elif 'steamwebhelper.exe' not in process_names():
                n = _check_platform('steam', state)
                steam_exit_retry = False
                if n:
                    _log('Steam 退出后自动修复 %d 项' % n)
                else:
                    _log('Steam 退出后检查：无需修复')
        if epic_run and not e_run:
            time.sleep(1.5)
            if 'epicgameslauncher.exe' in process_names():
                _log('Epic 退出后很快又重新启动，跳过本次退出修复')
            else:
                n = _check_platform('epic', state)
                if n:
                    _log('Epic 退出后自动修复 %d 项' % n)
                else:
                    _log('Epic 退出后检查：无需修复')

        # Steam 启动后校验：在登录成功进入库界面后检测一次，
        # 处理启动同步把刚改好的名字又覆盖回去的情况
        if not steam_run and s_run:
            steam_started_at = now
            steam_login_at = 0
            steam_log_offset = 0
            steam_verify_done = not s.get('steam_post_verify')
            try:
                import steam_store
                sd = steam_store.find_steam_dir()
                if sd:
                    steam_log_offset = _steam_log_size(sd)
            except Exception:
                pass
        if s_run and not steam_verify_done and s.get('steam_post_verify'):
            if not steam_login_at:
                try:
                    import steam_store
                    sd = steam_store.find_steam_dir()
                    if sd:
                        seen, new_off = _steam_login_since(sd, steam_log_offset)
                        steam_log_offset = max(steam_log_offset, new_off)
                        if seen:
                            steam_login_at = now
                            _log('Steam 登录成功，%d 秒后校验 appinfo' % STEAM_LOGIN_VERIFY_DELAY)
                except Exception:
                    pass
            ready = False
            if steam_login_at and now - steam_login_at >= STEAM_LOGIN_VERIFY_DELAY:
                ready = True
            elif not steam_login_at and now - steam_started_at >= STEAM_VERIFY_FALLBACK:
                ready = True
                _log('未检测到 Steam 登录日志，按启动超时执行校验')
            if ready:
                steam_verify_done = True
                try:
                    pending = _steam_pending()
                except Exception:
                    pending = 0
                if pending <= 0:
                    _log('Steam 启动后校验：未发现被改回条目')
                if pending > 0:
                    # 安全限制：只有“这次 Steam 是 LibCN 自己启动的”且“没有游戏在运行”时
                    # 才允许自动关闭并重启 Steam；用户手动打开的 Steam 或正在玩游戏时
                    # 一律不打断，等 Steam 退出后由退出检测自动修复。
                    manual_ok = bool(s.get('steam_verify_manual'))
                    if not _steam_launch_intent() and not manual_ok:
                        _log('Steam 启动后校验发现 %d 项被改回，但 Steam 不是由 LibCN 启动，'
                             '不自动重启，待 Steam 退出后修复' % pending)
                    elif _steam_game_running():
                        _log('Steam 启动后校验发现 %d 项被改回，检测到游戏正在运行，'
                             '不自动重启，待 Steam 退出后修复' % pending)
                    else:
                        _log('Steam 启动后校验发现 %d 项被同步改回，自动二次修复' % pending)
                        try:
                            import steam_store
                            # 关闭前再确认一次，避免校验后这几秒内用户刚好启动了游戏
                            if _steam_game_running():
                                _log('Steam 启动后校验发现 %d 项被改回，关闭前检测到游戏正在运行，'
                                     '不自动重启，待 Steam 退出后修复' % pending)
                            elif steam_store.close_steam():
                                _repair_platform('steam')
                                state['steam_sig'] = _steam_signature()
                                state['steam_checked_at'] = time.time()
                                save_state(state)
                                launched = steam_store.launch_steam()
                                # 重新启动的这一次视为 LibCN 自己拉起的会话，不再重复触发校验；
                                # 否则下一次启动检测会把刚拉起的 Steam 当成新启动，可能陷入重启循环
                                s_run = True if launched else ('steam.exe' in process_names())
                                steam_started_at = 0
                                steam_login_at = 0
                                steam_verify_done = True
                            else:
                                _log('Steam 启动后二次修复失败：无法关闭 Steam')
                        except Exception as e:
                            _log('Steam 启动后二次修复失败：%s' % e)

        # Epic 启动后校验：Epic 启动/入库时会重写缓存，发现被改回时按安全规则二次修复
        if not epic_run and e_run:
            epic_started_at = now
            epic_verify_done = not s.get('epic_post_verify')
        if (e_run and not epic_verify_done
                and s.get('epic_post_verify')
                and now - epic_started_at >= 30):
            epic_verify_done = True
            try:
                pending = _epic_pending()
            except Exception:
                pending = 0
            if pending <= 0:
                _log('Epic 启动后校验：未发现被改回条目')
            if pending > 0:
                manual_ok = bool(s.get('epic_verify_manual'))
                if not _epic_launch_intent() and not manual_ok:
                    _log('Epic 启动后校验发现 %d 项被改回，但 Epic 不是由 LibCN 启动，'
                         '不自动重启，待 Epic 退出后修复' % pending)
                elif _epic_game_running():
                    _log('Epic 启动后校验发现 %d 项被改回，检测到游戏正在运行，'
                         '不自动重启，待 Epic 退出后修复' % pending)
                else:
                    _log('Epic 启动后校验发现 %d 项被同步改回，自动二次修复' % pending)
                    try:
                        import libcn_core as core
                        if core.close_epic():
                            _repair_platform('epic')
                            state['epic_sig'] = _epic_signature()
                            state['epic_checked_at'] = time.time()
                            save_state(state)
                            launched = core.launch_epic()
                            e_run = True if launched else ('epicgameslauncher.exe' in process_names())
                            epic_started_at = 0
                            epic_verify_done = True
                        else:
                            _log('Epic 启动后二次修复失败：无法关闭 Epic')
                    except Exception as e:
                        _log('Epic 启动后二次修复失败：%s' % e)

        # 平台未运行期间定期检查文件变化（例如其它程序改了缓存 / 更新了词表）
        if now - last_periodic >= 30:
            last_periodic = now
            if not s_run:
                _check_platform('steam', state)
            if not e_run:
                _check_platform('epic', state)

        steam_run, epic_run = s_run, e_run
    _log('守护进程已退出')
    return 0


def cli():
    if '--guard-once' in sys.argv:
        return run_once()
    return run_daemon()
