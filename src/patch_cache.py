# -*- coding: utf-8 -*-
"""Epic 库中文化（持久化版）

同时修改两个缓存文件：
  catalog-cache.json   ← 界面实际用的标题来源
  library-cache.json   ← 库条目记录

必须先完全退出 Epic。
"""
import json
import os
import sys
import shutil

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from epic_names_cn import EPIC_CN

BASE = os.path.expandvars(r'%LOCALAPPDATA%\com.epicgames.eglv2\cache\prod')
CATALOG = os.path.join(BASE, 'catalog-cache.json')
ACCOUNT_DIR = os.path.join(BASE, 'account')


def find_library_cache():
    if os.path.isdir(ACCOUNT_DIR):
        for d in os.listdir(ACCOUNT_DIR):
            p = os.path.join(ACCOUNT_DIR, d, 'library-cache.json')
            if os.path.exists(p):
                return p
    return None


def cn(s):
    return any('\u4e00' <= c <= '\u9fff' for c in (s or ''))


def steam_running():
    import subprocess
    try:
        out = subprocess.run(['tasklist', '/FI', 'IMAGENAME eq EpicGamesLauncher.exe'],
                             capture_output=True, text=True, encoding='gbk',
                             errors='replace')
        return 'EpicGamesLauncher.exe' in out.stdout
    except Exception:
        return False


def patch_catalog(path, dry=True):
    d = json.load(open(path, encoding='utf-8'))
    items = d.get('items', {})
    n = 0
    missed = []
    for k, node in items.items():
        it = node.get('item') if isinstance(node, dict) else None
        if not isinstance(it, dict):
            continue
        t = it.get('title')
        if not t:
            continue
        zh = EPIC_CN.get(t)
        if zh and zh != t:
            if not dry:
                it['title'] = zh
            n += 1
        elif not cn(t):
            # 仍是英文且词表里没有 -> 记入未匹配
            missed.append(t)
    if not dry:
        tmp = path + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as fp:
            json.dump(d, fp, ensure_ascii=False)
        shutil.move(tmp, path)
    return n, missed


def patch_library(path, dry=True):
    d = json.load(open(path, encoding='utf-8'))
    n = 0
    for it in d.get('items', []):
        t = it.get('title')
        zh = EPIC_CN.get(t)
        if zh and zh != t:
            if not dry:
                it['title'] = zh
            n += 1
    if not dry:
        tmp = path + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as fp:
            json.dump(d, fp, ensure_ascii=False)
        shutil.move(tmp, path)
    return n


def main():
    apply_ = '--apply' in sys.argv
    lib = find_library_cache()

    print('catalog-cache :', CATALOG, os.path.exists(CATALOG))
    print('library-cache :', lib, os.path.exists(lib) if lib else False)
    print()

    if not os.path.exists(CATALOG):
        print('找不到 catalog-cache.json')
        return 1

    if apply_ and steam_running():
        print('Epic 正在运行，请先完全退出（含托盘）再执行。')
        return 1

    # 先备份
    if apply_:
        for p in (CATALOG, lib):
            if p and os.path.exists(p):
                bk = os.path.join(HERE, os.path.basename(p) + '.backup')
                if not os.path.exists(bk):
                    shutil.copy2(p, bk)
                    print('已备份 ->', bk)

    n1, missed = patch_catalog(CATALOG, dry=not apply_)
    n2 = patch_library(lib, dry=not apply_) if lib else 0

    print(f'catalog-cache 可汉化 {n1} 项')
    print(f'library-cache 可汉化 {n2} 项')

    # 未匹配清单：换账号或买新游戏时，缺哪些一目了然
    if missed:
        uniq = sorted(set(missed))
        print(f'\n未匹配（词表里没有，保持英文）{len(uniq)} 个：')
        for t in uniq[:25]:
            print(f'  {t}')
        if len(uniq) > 25:
            print(f'  ... 另有 {len(uniq) - 25} 个')
        out = os.path.join(HERE, '未匹配清单.txt')
        with open(out, 'w', encoding='utf-8') as fp:
            fp.write('# 这些游戏词表里没有，把中文名加进 epic_names_cn.py 即可\n')
            fp.write('# 格式："英文名": "中文名",\n\n')
            for t in uniq:
                fp.write(f'    "{t}": "",\n')
        print(f'\n完整清单已写入 {out}')

    if not apply_:
        print('\n加 --apply 才会写入')
        return 0

    print(f'\n已写入 {n1 + n2} 项，现在启动 Epic 即可看到中文名。')
    return 0


if __name__ == '__main__':
    sys.exit(main())
