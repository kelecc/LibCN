# -*- coding: utf-8 -*-
"""LibCN 库译 —— Epic 命令行版

与图形界面共用 libcn_core 的读写逻辑：
  catalog-cache.json   界面实际读的标题（全局）
  library-cache.json   库条目记录（分账号）

用法：
  python src/patch_cache.py            # 只预览，不写入
  python src/patch_cache.py --apply    # 备份并写入（需先退出 Epic）
  python src/patch_cache.py --apply --launch  # 写入后自动启动 Epic
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import libcn_core as core


def main():
    apply_ = '--apply' in sys.argv
    launch_ = '--launch' in sys.argv
    lib = core.find_library_cache()

    print('catalog-cache :', core.CATALOG, os.path.exists(core.CATALOG))
    print('library-cache :', lib, os.path.exists(lib) if lib else False)
    print()

    if not os.path.exists(core.CATALOG):
        print('找不到 catalog-cache.json')
        return 1

    if apply_:
        if core.epic_running():
            print('Epic 正在运行，请先完全退出（含托盘）再执行。')
            return 1
        n, missed, bk = core.apply_to_cache()
        print(f'已写入 {n} 项，备份 -> {bk}')
    else:
        # 只读预览：在内存中统计可改写数量，不触碰任何缓存文件
        lookup = core.Lookup('epic')
        rows = core.read_all()
        n = 0
        missed = []
        for r in rows:
            t = r['title']
            zh = lookup.zh(r.get('source') or t) or lookup.zh(t)
            if zh and zh != t:
                n += 1
            elif core.status_of(t) != 'zh':
                missed.append(t)
        print(f'可汉化 {n} 项')
        print('\n加 --apply 才会写入')
        return 0

    if missed:
        uniq = sorted(set(missed))
        print(f'\n未匹配（词表里没有，保持原文）{len(uniq)} 个：')
        for t in uniq[:25]:
            print(f'  {t}')
        if len(uniq) > 25:
            print(f'  ... 另有 {len(uniq) - 25} 个')
        out = os.path.join(core.ROOT, '未匹配清单.txt')
        with open(out, 'w', encoding='utf-8') as fp:
            fp.write('# 这些游戏词表里没有，把中文名加进 libcn_names_cn.py 或 user_names.json 即可\n')
            fp.write('# 格式："英文名": "中文名",\n\n')
            for t in uniq:
                fp.write(f'    "{t}": "",\n')
        print(f'\n完整清单已写入 {out}')
    else:
        print('\n全部条目已汉化，无未匹配项。')

    if launch_:
        if core.launch_epic():
            print('\n已启动 Epic。')
        else:
            print('\n未能自动启动 Epic，请手动打开。')
    else:
        print('\n现在启动 Epic 即可看到中文名。')
    return 0


if __name__ == '__main__':
    sys.exit(main())
