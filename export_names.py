# -*- coding: utf-8 -*-
"""
导出在线词表：把内置词表 + 热门词表合并去重，写到 data/names.json

客户端启动时会从仓库同步这份 JSON，这样平时只更新词表不用发新版本。
运行：python export_names.py
"""
import datetime
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, 'src'))

from libcn_names_cn import NAMES_CN
from popular_names import POPULAR, norm
from name_aliases import ALIASES, OVERRIDES

OUT = os.path.join(HERE, 'data', 'names.json')


def build_table():
    """合并两份词表：内置词表优先，热门表里归一化后不重复的补进来"""
    merged = dict(NAMES_CN)
    have = {norm(k) for k in merged}
    for k, v in POPULAR.items():
        nk = norm(k)
        if nk and nk not in have:
            merged[k] = v
            have.add(nk)
    return merged


def main():
    table = build_table()
    data = {
        'version': datetime.datetime.now().strftime('%Y-%m-%dT%H:%M:%S'),
        'count': len(table),
        'names': dict(sorted(table.items(), key=lambda kv: kv[0].lower())),
        # 跨平台英文名差异的别名（变体 -> 规范英文名）与平台专属译名覆盖
        'aliases': dict(sorted(ALIASES.items(), key=lambda kv: kv[0].lower())),
        'overrides': {
            'epic': dict(OVERRIDES.get('epic') or {}),
            'steam': dict(OVERRIDES.get('steam') or {}),
        },
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, 'w', encoding='utf-8', newline='\n') as fp:
        json.dump(data, fp, ensure_ascii=False, separators=(',', ':'))
        fp.write('\n')
    size_kb = os.path.getsize(OUT) / 1024
    print('已导出 %s：%d 条，%d 条别名，%.1f KB'
          % (OUT, len(table), len(data['aliases']), size_kb))


if __name__ == '__main__':
    main()
