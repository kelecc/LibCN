# Epic 库中文化工具

把 Epic 游戏库里的英文名换成中文，支持手动编辑、批量汉化、备份还原。

![GitHub release](https://img.shields.io/github/v/release/kelecc/epic-cn)
![GitHub stars](https://img.shields.io/github/stars/kelecc/epic-cn?style=social)
![GitHub downloads](https://img.shields.io/github/downloads/kelecc/epic-cn/total)
![License](https://img.shields.io/github/license/kelecc/epic-cn)
![Python](https://img.shields.io/badge/python-3.8+-blue)

## 📸 界面预览

![工具界面](assets/gui-screenshot.png)

## ✅ 实际效果

![Epic 库汉化效果](assets/epic-library-screenshot.png)

## ✨ 特性

- **2427 条游戏译名**：内置社区通行译名词表，覆盖主流大作
- **智能识别**：自动区分游戏、DLC、附加内容、引擎
- **三态显示**：已汉化（绿）、中英混写（黄）、纯英文（红）
- **手动编辑**：双击任意条目即可修改中文名
- **一键汉化**：自动关闭 Epic → 写入缓存 → 重新启动
- **备份还原**：每次写入自动备份，随时可还原
- **在线同步词表**：自动从仓库同步最新 `data/names.json`，不发新版本也能更新译名（也可手动点「同步词表」）
- **自动检查更新**：启动时检测 GitHub 新 Release，有更新会弹窗提醒并可一键前往下载（也可手动点「检查更新」）
- **持久化**：直接修改 Epic 缓存文件，重启电脑后依然有效
- **零依赖**：提供打包好的 exe，无需安装 Python

## 📥 下载

### 方式一：直接下载 exe（推荐）

前往 [Releases](https://github.com/kelecc/epic-cn/releases) 页面下载最新版本：

- `epic-cn.exe`（约 40 MB）
- 双击 `epic-cn.exe` 即可运行，**无需安装 Python**

### 方式二：从源码运行

```bash
# 克隆仓库
git clone https://github.com/kelecc/epic-cn.git
cd epic-cn

# 运行（需要 Python 3.8+）
python src/epiccn_gui.py
```

### 方式三：自己打包

```bash
# 安装依赖
pip install pyinstaller customtkinter

# 打包成 exe（会顺带导出 data/names.json 在线词表）
python build.py
```

输出：`dist/epic-cn/epic-cn.exe` 与 `dist/epic-cn.zip`

## 🚀 快速开始

### 使用 exe 版本

1. 下载 `Epic 库中文化工具.exe`
2. 双击运行
3. 点击 **"一键汉化并重启 Epic"**
4. 等待自动完成
5. 打开 Epic 查看效果

### 使用源码版本

```bash
python src/epiccn_gui.py
```

### 使用命令行

```bash
python src/patch_cache.py --apply
```

### 使用 Windows 快捷方式

双击 `一键汉化 Epic.bat`

## 📖 使用说明

### 主界面

- **统计卡片**：显示库内条目总数、已汉化、中英混写、纯英文数量
- **搜索框**：按游戏名搜索（支持中英文）
- **状态筛选**：全部 / 未汉化 / 纯英文 / 中英混写 / 已汉化
- **类型筛选**：全部类型 / 游戏 / DLC / 附加内容 / 引擎
- **表格**：显示所有游戏，双击可编辑中文名
- **编辑区**：修改选中游戏的中文名，点击"保存"生效
- **底部按钮**：一键汉化 / 仅写入 / 还原备份

### 手动编辑

1. 在表格中选中一条游戏
2. 下方编辑区会显示原名和当前中文名
3. 修改中文名输入框
4. 点击 **"保存"** 或按回车
5. 点击 **"一键汉化并重启 Epic"** 写入缓存

### 导出未汉化清单

点击 **"导出清单"**，生成 `.txt` 文件，格式如下：

```python
    "游戏英文名": "",
    "另一个游戏": "",
```

填上中文名后，贴进 `src/epic_names_cn.py` 即可扩充词表。

### 还原备份

点击 **"还原备份"**，选择之前的备份时间点，即可恢复原始英文名。

## 🔧 技术原理

### 数据来源

Epic 客户端把库数据缓存在本地：

```
%LOCALAPPDATA%\com.epicgames.eglv2\cache\prod\
  ├─ catalog-cache.json          ← 界面实际读的标题（全局）
  └─ account\<账号 ID>\
       └─ library-cache.json     ← 库条目记录（分账号）
```

工具修改 `catalog-cache.json` 里每条的 `item.title`，Epic 启动时读缓存，中文名就生效。

### 名称匹配

工具通过 `(namespaceId, itemId)` 关联 library 和 catalog，确保显示的是 Epic 实际看到的名字。

### 类型识别

根据 `categories` 字段判定：

| 类型 | 判定条件 |
|------|----------|
| 游戏 | 普通条目 |
| DLC | `categories` 含 `addons`，或有 `mainGameItem` |
| 附加内容 | `categories` 含 `digitalextras` |
| 引擎 | `categories` 含 `engines` |

### 翻译来源

**纯本地词表，不联网。** 两层：

1. `user_names.json` —— 你在工具里手动填的（最高优先）
2. `src/epic_names_cn.py` —— 内置词表（2427 条，社区通行译名）

Epic 国区商店返回的标题本身就是英文，没有官方中文名可拉，所以用的是玩家平时叫的名字。

## 📁 项目结构

```
epic-cn/
├── src/
│   ├── epiccn_core.py      # 核心逻辑（读取、写入、类型识别）
│   ├── epiccn_gui.py       # 图形界面
│   ├── epic_names_cn.py    # 内置词表（2427 条）
│   ├── popular_names.py    # 热门游戏补充词表
│   ├── patch_cache.py      # 命令行版写入脚本
│   └── merge_popular.py    # 词表合并工具
├── assets/
│   ├── gui-screenshot.png  # 界面截图
│   └── epic-library-screenshot.png  # Epic 库汉化效果
├── backups/                # 自动备份目录
├── user_names.json         # 用户手动填写的译名
├── 一键汉化 Epic.bat       # Windows 快捷启动
├── LICENSE                 # MIT 许可证
└── README.md               # 本文件
```

## 🤝 贡献

欢迎提交 PR 扩充词表！

### 添加新游戏译名

编辑 `src/epic_names_cn.py`，按格式添加：

```python
    "游戏英文名": "中文名",
```

### 报告问题

如果发现有游戏译名不准确，欢迎提 Issue。

## ⚠️ 注意事项

- **必须完全退出 Epic**：写入前工具会自动关闭 Epic，如果失败请手动退出
- **联网同步可能覆盖**：Epic 联网同步 catalog 时可能把缓存覆盖回英文，再跑一次工具即可
- **换账号需重新运行**：`catalog-cache.json` 是全局文件，换账号后 Epic 会重新拉取，需要再跑一次工具
- **仅修改本地缓存**：不会影响你的 Epic 账号、游戏存档、云同步等

## 📝 更新日志

### v1.0.0 (2026-12-15)

- 初始版本
- 初始词表 1582 条游戏译名（现已扩充）
- 图形界面
- 备份还原功能
- 类型识别（游戏/DLC/附加内容/引擎）
- 三态显示（已汉化/中英混写/纯英文）

## 📄 许可证

[MIT License](LICENSE)

## 🙏 致谢

- 译名来源：Steam 商店、Epic 商店、玩家社区

---

**作者**：可乐  
**最后更新**：2026-12-15
