# -*- coding: utf-8 -*-
"""
跨平台英文名差异配置

ALIASES：同一个游戏在不同平台/不同版本英文名不一致时，"变体英文名 -> 规范英文名"。
         查找时先对两边做 canon_name 归一化，规则处理不了的差异才需要写在这里。
OVERRIDES：极少数平台官方中文名不同时的覆盖，"平台 -> {规范英文名: 中文名}"。
         默认留空，查找优先级：用户手动 > 平台覆盖 > 共享词表。
"""

ALIASES = {
    # Steam 旧名 / 完整名 -> Epic 词表里的规范英文名
    'Fall Guys: Ultimate Knockout': 'Fall Guys',
    'Sid Meier’s Civilization VI': "Sid Meier's Civilization VI",
}

OVERRIDES = {
    'epic': {},
    'steam': {},
}
