# Epic 库中文化工具

把 Epic / Steam 游戏库里的英文名换成中文，两个平台共用一个工具和一份词表，支持手动编辑、批量汉化、备份还原。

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

- **支持 Epic + Steam**：右上角一键切换平台；Steam 当前处理已安装游戏（`appmanifest_*.acf` 的 `name` 字段），自动扫描多库目录
- **共用一份词表**：2427 条游戏译名，跨平台英文名差异通过名称归一化（去商标符号 / 版本后缀 / 品牌前缀）+ 别名映射自动匹配，少数平台官方译名不同可单独覆盖
- **智能识别**：自动区分游戏、DLC、附加内容、引擎
- **三态显示**：已汉化（绿）、中英混写（黄）、纯英文（红）
- **手动编辑**：双击任意条目即可修改中文名
- **一键汉化**：自动关闭对应平台 → 写入缓存/清单 → 重新启动，写入前自动备份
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

1. 下载 `epic-cn.zip`，解压后双击 `epic-cn\epic-cn.exe`
2. 在右上角选择 **Epic** 或 **Steam**
3. 点击 **"一键汉化并重启 Epic / Steam"**
4. 等待自动完成
5. 打开对应平台查看效果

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

Steam 已安装游戏的名字来自各库目录 `steamapps\appmanifest_<appid>.acf` 的 `"name"` 字段（库目录从 `libraryfolders.vdf` 读取）。工具只替换这个字段并全程备份，未安装游戏依赖的二进制 `appinfo.vdf` 暂不处理。

### 名称匹配

- Epic：通过 `(namespaceId, itemId)` 关联 library 和 catalog，确保显示的是 Epic 实际看到的名字
- 跨平台匹配：英文名做归一化（大小写、商标符号、标点、`Tom Clancy's` 等品牌前缀、`Standard Edition` 等版本后缀）后查表；仍对不上的由 `src/name_aliases.py` 的别名映射（变体 -> 规范英文名）兜底；极少数两边官方名不同的可在 `OVERRIDES` 里按平台覆盖

### 类型识别

根据 `categories` 字段判定：

| 类型 | 判定条件 |
|------|----------|
| 游戏 | 普通条目 |
| DLC | `categories` 含 `addons`，或有 `mainGameItem` |
| 附加内容 | `categories` 含 `digitalextras` |
| 引擎 | `categories` 含 `engines` |

### 翻译来源

**本地词表为主，可选联网同步。** 优先级从高到低：

1. `user_names.json` —— 你在工具里手动填的（最高优先）
2. 平台专属覆盖（`src/name_aliases.py` 的 `OVERRIDES` / 在线词表里的 `overrides`）
3. 在线同步的 `data/names.json`（`%LOCALAPPDATA%\epic-cn\synced_names.json`，24 小时自动检查一次，可在右上角手动「同步词表」）
4. `src/epic_names_cn.py` + `popular_names.py` —— 内置词表（2427 条，社区通行译名）

在线词表 JSON 含 `names`（英文名 -> 中文名）、`aliases`（跨平台英文名变体 -> 规范英文名）、`overrides`（按平台覆盖译名），由 `python export_names.py` 从仓库源码导出。

## 📁 项目结构

```
epic-cn/
├── src/
│   ├── epiccn_core.py      # 公共层 + Epic 逻辑（词表归一化/别名、读写、类型识别）
│   ├── steam_store.py      # Steam 逻辑（定位库目录、读写 appmanifest、备份还原）
│   ├── epiccn_gui.py       # 图形界面（Epic / Steam 切换）
│   ├── epiccn_update.py    # 更新检查 + 在线词表同步
│   ├── epic_names_cn.py    # 内置词表（2427 条）
│   ├── popular_names.py    # 热门游戏补充词表
│   ├── name_aliases.py     # 跨平台英文名别名 / 平台专属译名覆盖
│   ├── patch_cache.py      # 命令行版写入脚本
│   └── merge_popular.py    # 词表合并工具
├── data/names.json         # 在线词表数据（导出物，客户端同步用）
├── export_names.py         # 导出在线词表脚本
├── assets/
│   ├── gui-screenshot.png  # 界面截图
│   └── epic-library-screenshot.png  # Epic 库汉化效果
├── backups/                # Epic 自动备份目录
├── backups_steam/          # Steam 自动备份目录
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

改完运行 `python export_names.py` 更新 `data/names.json`，提交推送后客户端会自动同步（不用发新版本）。跨平台英文名不一致时在 `src/name_aliases.py` 的 `ALIASES` 里加 `"变体英文名": "规范英文名"`。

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
