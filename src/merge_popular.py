# -*- coding: utf-8 -*-
"""把 popular_names.py 合并进 libcn_names_cn.py（去重、保留原有词条）"""
import re
import os
import shutil

from libcn_names_cn import NAMES_CN
from popular_names import POPULAR, norm

HERE = os.path.dirname(os.path.abspath(__file__))
TARGET = os.path.join(HERE, 'libcn_names_cn.py')


def main():
    have = {norm(k) for k in NAMES_CN}
    new = {}
    for k, v in POPULAR.items():
        n = norm(k)
        if n in have or k in new:
            continue
        # 清理译名：去掉首尾空格，统一多余空格
        v = re.sub(r'\s+', ' ', v).strip()
        if not v:
            continue
        new[k] = v
        have.add(n)

    print(f'原词表 {len(NAMES_CN)} 条，新增 {len(new)} 条')

    # 读原文件，插入到 NAMES_CN 字典的结束 } 之前
    # （文件末尾还有 DISPLAY_FIX 等其它字典，不能直接找最后一个 }）
    src = open(TARGET, encoding='utf-8').read()
    start = src.index('NAMES_CN = {')
    idx = src.index('\n}', start)
    head = src[:idx].rstrip()

    lines = ['', '', '    # ---- 热门游戏补充（popular_names.py 合并）----']
    for k in sorted(new):
        kk = k.replace('\\', '\\\\').replace('"', '\\"')
        vv = new[k].replace('\\', '\\\\').replace('"', '\\"')
        lines.append(f'    "{kk}": "{vv}",')

    out = head + '\n' + '\n'.join(lines) + src[idx:]
    shutil.copy2(TARGET, TARGET + '.bak')
    with open(TARGET, 'w', encoding='utf-8') as fp:
        fp.write(out)
    print(f'已写入 {TARGET}')
    print(f'备份 -> {TARGET}.bak')


if __name__ == '__main__':
    main()
