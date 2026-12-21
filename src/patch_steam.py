# -*- coding: utf-8 -*-
"""LibCN 库译 —— Steam 命令行版

与图形界面共用 libcn_core / steam_store 的读写逻辑：
  已安装游戏：各库目录 steamapps/appmanifest_<appid>.acf 的 name 字段
  未安装 / 家庭库：appcache/appinfo/appinfo_XX.vdf 分片缓存

用法：
  python src/patch_steam.py                  # 只预览，不写入
  python src/patch_steam.py --apply          # 备份并写入（需先退出 Steam）
  python src/patch_steam.py --apply --launch # 写入后自动启动 Steam
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import libcn_core as core
import steam_store


def main():
    apply_ = '--apply' in sys.argv
    launch_ = '--launch' in sys.argv
    close_ = '--close' in sys.argv

    steam_dir = steam_store.find_steam_dir()
    if not steam_dir:
        print('未检测到 Steam 安装或游戏库缓存')
        return 1
    print('steam dir     :', steam_dir)
    print('steamapps dirs:', steam_store.find_steamapps_dirs(steam_dir))
    print()

    lookup = core.Lookup('steam')
    if not apply_:
        rows = steam_store.read_all()
        n = 0
        missed = []
        for r in rows:
            t = r['title']
            source = r.get('source') or t
            key = r.get('key')
            if core.has_cn(t):
                # 当前已是中文：按写入逻辑，仅认手动译名或已记录的英文原名
                zh = lookup.zh(source, appid=key) \
                    if source != t and not core.has_cn(source) else ''
                if not zh or zh == t:
                    zh = lookup.manual_zh(t)
            else:
                zh = lookup.zh(source, appid=key) or lookup.zh(t, appid=key)
            if zh and zh != t:
                n += 1
            elif not core.has_cn(t) and core.status_of(t) != 'zh':
                missed.append(t)
        print(f'库内条目 {len(rows)} 个，可汉化 {n} 项')
        if missed:
            print(f'\n未匹配（词表里没有，保持原文）{len(set(missed))} 个：')
            for t in sorted(set(missed))[:25]:
                print(f'  {t}')
        print('\n加 --apply 才会写入')
        return 0

    if steam_store.steam_running():
        if not close_:
            print('Steam 正在运行，请先完全退出后再执行。')
            return 1
        print('正在关闭 Steam…')
        if not steam_store.close_steam():
            print('无法自动关闭 Steam，请手动退出后再执行。')
            return 1

    n, missed, bk = steam_store.apply_to_manifests(lookup=lookup)
    print(f'已写入 {n} 项，备份 -> {bk}')
    if missed:
        uniq = sorted(set(missed))
        print(f'\n未匹配（词表里没有，保持原文）{len(uniq)} 个：')
        for t in uniq[:25]:
            print(f'  {t}')
        if len(uniq) > 25:
            print(f'  ... 另有 {len(uniq) - 25} 个')
    else:
        print('\n全部条目已汉化，无未匹配项。')

    if launch_:
        if steam_store.launch_steam():
            print('\n已启动 Steam。')
        else:
            print('\n未能自动启动 Steam，请手动打开。')
    else:
        print('\n现在启动 Steam 即可看到中文名。')
    return 0


if __name__ == '__main__':
    sys.exit(main())
