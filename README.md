# LibCN 库译

以 **Steam** 为主、同时支持 **Epic** 的游戏库中文名管理工具：把游戏库里的英文名换成中文，两个平台共用一个工具和一份词表，支持手动编辑、批量汉化、备份还原。
## Steam和Epic客户端更新同步会覆盖掉已汉化的文件，没招，只能再次点击一键汉化再汉化一次！
![GitHub release](https://img.shields.io/github/v/release/kelecc/LibCN)
![GitHub stars](https://img.shields.io/github/stars/kelecc/LibCN?style=social)
![GitHub downloads](https://img.shields.io/github/downloads/kelecc/LibCN/total)
![License](https://img.shields.io/github/license/kelecc/LibCN)
![Python](https://img.shields.io/badge/python-3.8+-blue)

## 📸 界面预览

![工具界面](assets/gui-screenshot.png)

## ✅ 实际效果

### Steam 库汉化效果

![Steam 库汉化效果](assets/steam-screenshot.png)

### Epic 库汉化效果

![Epic 库汉化效果](assets/epic-library-screenshot.png)

## ✨ 特性

- **支持 Steam + Epic（以 Steam 为主）**：打开默认就是 Steam，可在右上角一键切换到 Epic；Steam 读取整个游戏库（已安装 + 未安装 + 家庭库共享），自动扫描多库目录
- **共用一份词表**：5200+ 条游戏译名，跨平台英文名差异通过名称归一化（去商标符号 / 版本后缀 / 品牌前缀）+ 别名映射自动匹配，少数平台官方译名不同可单独覆盖
- **智能识别**：自动区分游戏、DLC、附加内容、引擎
- **三态显示**：已汉化（绿）、中英混写（黄）、纯英文（红）
- **手动编辑**：双击任意条目即可修改中文名
- **一键汉化**：自动关闭对应平台 → 写入缓存/清单 → 重新启动，写入前自动备份
- **备份还原**：每次写入自动备份，随时可还原
- **自动守护（可选）**：设置里手动开启，开机自启后在后台轻量检测并自动修复被平台同步回英文的名字；支持常驻守护 / 计划任务轻量巡检，以及 Steam / Epic 启动后校验并自动二次修复（默认关闭，不开启时行为与旧版一致）
- **在线同步词表**：自动从仓库同步最新 `data/names.json`，不发新版本也能更新译名（也可手动点「同步词表」）
- **自动检查并一键更新**：启动时检测 GitHub 新 Release，弹窗展示更新说明，点「立即更新」自动下载、替换程序文件并重启；更新包优先从蓝奏云镜像下载（失败或校验不通过自动回退 GitHub），`user_names.json`、原始英文名记录、备份等用户数据自动保留（也可手动点「检查更新」）
- **持久化**：直接修改 Steam / Epic 本地缓存与清单文件，重启电脑后依然有效
- **零依赖**：提供打包好的 exe，无需安装 Python

## 📥 下载

### 方式一：直接下载 exe（推荐）

前往 [Releases](https://github.com/kelecc/LibCN/releases) 页面下载最新版本：

- `LibCN-v<版本号>.zip`，例如 `LibCN-v1.0.10.zip`（解压后双击 `LibCN.exe`）
- **无需安装 Python**

### 方式二：从源码运行

```bash
# 克隆仓库
git clone https://github.com/kelecc/LibCN.git
cd LibCN

# 运行（需要 Python 3.8+）
python src/libcn_gui.py
```

### 方式三：自己打包

```bash
# 安装依赖
pip install pyinstaller customtkinter

# 打包成 exe（会顺带导出 data/names.json 在线词表）
python build.py
```

输出：`dist/LibCN/LibCN.exe` 与 `dist/LibCN-v<版本号>.zip`

## 🚀 快速开始

### 使用 exe 版本

1. 下载 `LibCN-v<版本号>.zip`，解压后双击 `LibCN\LibCN.exe`
2. 默认进入 **Steam**，也可以点击右上角切换到 **Epic**
3. 点击 **"一键汉化并重启 Steam / Epic"**
4. 等待自动完成
5. 打开对应平台查看效果

### 使用源码版本

```bash
python src/libcn_gui.py
```

### 使用命令行

```bash
# Steam
python src/patch_steam.py --apply --launch

# Epic
python src/patch_cache.py --apply
```

### 使用 Windows 快捷方式

- Steam：双击 `一键汉化Steam.bat` 或 `启动Steam并汉化.bat`
- Epic：双击 `一键汉化Epic.bat` 或 `启动Epic并汉化.bat`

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
5. 点击 **"一键汉化并重启 Steam"**（或切换到 Epic 后写入）

### 导出未汉化清单

点击 **"导出清单"**，生成 `.txt` 文件，格式如下：

```python
    "游戏英文名": "",
    "另一个游戏": "",
```

填上中文名后，贴进 `src/libcn_names_cn.py` 即可扩充词表。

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

Steam 游戏名来自两处（写入前都会备份，Steam 需先退出）：
- **已安装游戏**：各库目录 `steamapps\appmanifest_<appid>.acf` 的 `"name"` 字段（库目录从 `libraryfolders.vdf` 读取）
- **未安装 / 家庭库游戏**：`appcache\appinfo\appinfo_XX.vdf` 分片缓存里 `common.name` 字段（新版 0x0756442a 二进制格式，工具会按原格式重建分片并更新校验和；只改 Game 类型条目的名字）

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
3. 在线同步的 `data/names.json`（`%LOCALAPPDATA%\LibCN\synced_names.json`，24 小时自动检查一次，可在右上角手动「同步词表」）
4. `src/libcn_names_cn.py` + `popular_names.py` —— 内置词表（5371 条，社区通行译名）

在线词表 JSON 含 `names`（英文名 -> 中文名）、`aliases`（跨平台英文名变体 -> 规范英文名）、`overrides`（按平台覆盖译名），由 `python export_names.py` 从仓库源码导出。

## 📁 项目结构

```
LibCN/
├── src/
│   ├── libcn_core.py       # 公共层 + Epic 逻辑（词表归一化/别名、读写、类型识别）
│   ├── steam_store.py      # Steam 逻辑（定位库目录、读写 appmanifest、备份还原）
│   ├── steam_appinfo.py    # Steam appinfo 分片缓存解析/重建（未安装与家庭库游戏名）
│   ├── steam_appid_cn.py   # Steam 官方/社区中文名补充（appid -> 中文名）
│   ├── libcn_gui.py        # 图形界面（默认 Steam，可切换 Epic）
│   ├── libcn_update.py     # 更新检查 + 在线词表同步
│   ├── libcn_names_cn.py   # 内置词表（5371 条）
│   ├── popular_names.py    # 热门游戏补充词表
│   ├── name_aliases.py     # 跨平台英文名别名 / 平台专属译名覆盖
│   ├── patch_steam.py      # Steam 命令行版写入脚本
│   ├── patch_cache.py      # Epic 命令行版写入脚本
│   └── merge_popular.py    # 词表合并工具
├── data/names.json         # 在线词表数据（导出物，客户端同步用）
├── export_names.py         # 导出在线词表脚本
├── assets/
│   ├── gui-screenshot.png       # 界面截图
│   ├── steam-screenshot.png     # Steam 库汉化效果
│   └── epic-library-screenshot.png  # Epic 库汉化效果
├── backups/                # Epic 自动备份目录
├── backups_steam/          # Steam 自动备份目录（清单 + appinfo 分片）
├── steam_sources.json      # Steam 原始英文名记录（appid -> 英文名）
├── user_names.json         # 用户手动填写的译名
├── 一键汉化Steam.bat       # Steam 快捷启动
├── 启动Steam并汉化.bat     # Steam 快捷启动（启动后提示）
├── 一键汉化Epic.bat        # Epic 快捷启动
├── 启动Epic并汉化.bat      # Epic 快捷启动（启动后提示）
├── LICENSE                 # MIT 许可证
└── README.md               # 本文件
```

## 🤝 贡献

欢迎提交 PR 扩充词表！

### 添加新游戏译名

编辑 `src/libcn_names_cn.py`，按格式添加：

```python
    "游戏英文名": "中文名",
```

改完运行 `python export_names.py` 更新 `data/names.json`，提交推送后客户端会自动同步（不用发新版本）。跨平台英文名不一致时在 `src/name_aliases.py` 的 `ALIASES` 里加 `"变体英文名": "规范英文名"`。

### 报告问题

如果发现有游戏译名不准确，欢迎提 Issue。

## ⚠️ 注意事项

- **必须完全退出 Steam / Epic**：写入前工具会自动关闭对应平台，如果失败请手动退出
- **Steam 元数据同步**：Steam 全量同步元数据时可能把个别名字冲回英文，重新点一次写入即可
- **必须完全退出 Epic**：写入前工具会自动关闭 Epic，如果失败请手动退出
- **联网同步可能覆盖**：Epic 联网同步 catalog 时可能把缓存覆盖回英文，再跑一次工具即可
- **换账号需重新运行**：`catalog-cache.json` 是全局文件，换账号后 Epic 会重新拉取，需要再跑一次工具
- **仅修改本地缓存**：不会影响你的 Epic 账号、游戏存档、云同步等

## 📝 更新日志

### v1.0.13 (2026-12-30)

- 修复自动更新解压到固定 `staging` 目录时被杀毒软件短暂占用或残留文件导致 `Permission denied` 的问题：每次解压使用独立临时目录，写入失败自动清理并退避重试，替换更新包和准备更新助手目录也增加重试并清理残留；替换程序文件时未变化的运行库改用硬链接、其余文件逐个重试复制
- 修复蓝奏云页面 JS 变量名变化导致镜像解析失败、自动更新始终回退 GitHub 的问题：改为从页面动态读取变量名；蓝奏云下载改为单连接，避免多线程 Range 请求把蓝奏云下载次数重复累计几十次
- 自动守护的启动后校验改为名称文件监测：Steam / Epic 启动后只轻量监测保存游戏名的文件，取消 Epic 固定等 30 秒的延迟；检测到文件变化并稳定 3 秒后确认名字被改回，确认后自动关闭平台、修复并重启，监测最长 3 分钟停止（到点前刚发生的变更会处理完），一次启动链最多自动重启一次
- 启动记录同时保存汉化后的名称文件签名作为基线，避免平台在守护轮询前就覆盖缓存导致漏检；Steam 仍以登录成功作为允许重启的门槛
- 修复 `启动Epic并汉化.bat`、`一键汉化Epic.bat` 直接启动 Epic 不写启动记录，导致启动后自动校验不生效的问题
- 词表扩充到 5371 条：根据反馈补充 140 条缺失游戏词条（如《赦免者》《皇牌空战7：未知空域》《王冠战争：黑太子》《崛起：罗马之子》《盗贼之海》《瘟疫公司：进化》《虐杀原形 2》《勿忘我》《撞车嘉年华》《生化危机：逆转》《心跳妖怪》《光暗包围战》《你画我猜 2》《城堡破坏者》《尼尔：人工生命》《皇牌空战 ZERO：贝尔卡战争》等），并修正《格莉斯的旅程》《深入》《智慧之海》《古堡迷踪》《极限国度》《新鬼泣》《警戒》等译名
- 18 条中英混写标题统一为纯中文写法（如 `Riders 共和国` → `极限国度`、`DmC：鬼泣` → `新鬼泣`、`WARNO 警戒` → `警戒`），Steam、Epic 与自动守护均支持按词表直接清理
- 没有合适中文译名的游戏保持英文原名（如 `DRACU-RIOT!`、`NBA 2K26`、`R.E.P.O.`），并清理 6 条与英文同名的无效词条，不再写入大小写变体
- 修复旧版在线词表缓存覆盖新版内置词表的问题：在线词表版本更新时才覆盖内置词表，旧缓存不会把已修正的译名改回去

### v1.0.12 (2026-12-26)

- 更新包下载优先走蓝奏云镜像（`LibCN-v<版本号>.zip`），实测 15MB 包从 4 分钟以上降到 3 秒左右；找不到对应版本、解析失败或 sha256 校验不通过时自动回退 GitHub
- 多线程分段下载优化：分块重试不再重复累加字节，修复下载进度显示超过 100% 的问题
- Steam 启动后校验改为等登录成功再执行：读取 `connection_log.txt` 确认登录完成后再校验 appinfo，避免登录过程中缓存还没写入导致漏修（读不到日志时最多等 120 秒兜底）
- 更新时自动保留 `user_names.json`、`source_map.json`、`steam_sources.json` 及 `backups/`、`backups_steam/` 等用户数据
- 词表扩充到 5220 条，新增 91 条常见游戏译名；支持剥离 `(2013)`、`(Classic)`、`Legacy Mode`、`Deathinitive/Warmastered Edition` 等年份/版本后缀
- 新增中英混写清理：如 `纪念碑谷 (Monument Valley)`、`Wallpaper Engine：壁纸引擎` 会清理为纯中文，Steam 与 Epic 均支持
- 清理 110 条与英文同名的无效词条；修复自动修复时闪黑窗口、180 秒冷却导致漏修的问题，并完善守护日志
- 新增独立词表维护工具（位于 `tools/`，不随发布包分发）

### v1.0.11 (2026-12-25)

- 新增程序一键自动更新：检测到新版本后弹窗展示更新说明，点「立即更新」自动下载、校验、原地替换程序文件并重启，更新时自动保留 `user_names.json`、`source_map.json`、`steam_sources.json` 及 `backups/`、`backups_steam/` 等用户数据
- 分发包不再包含 `user_names.json` 等用户数据，避免用户解压覆盖时冲掉自己的手动译名
- 打包产物 zip 文件名带版本号（如 `LibCN-v1.0.11.zip`）

### v1.0.10 (2026-12-25)

- 自动守护新增 Epic 开关：「Epic 启动后校验并自动二次修复」及二级开关「手动启动 Epic 时也自动二次修复」，规则与 Steam 一致：仅常驻守护模式可用；默认只对 LibCN 自己启动的 Epic 生效，发现名字被同步改回且没有 Epic 游戏运行时才自动关闭 Epic、修复再启动；正在玩 Epic 游戏时绝不重启，等 Epic 退出后修复；开启计划任务轻量巡检时自动取消并禁用
- 设置窗口优化：一级 / 二级勾选框配色区分（可选择深灰、禁止选择浅灰），精简说明文字并自适应窗口高度
- 词表新增《星之海：日落版》（Sea of Stars: Sunset Edition），并清理 110 条中文名与英文原名相同的无效词条
- 根据用户反馈补充 90 条常见游戏词条（暗黑血统、王国保卫战、行尸走肉、火炬之光等，共 5220 条），并支持剥离末尾 `(2013)`、`(Classic)`、`Legacy Mode`、`Deathinitive/Warmastered Edition` 等年份/版本后缀

### v1.0.9 (2026-12-22)

- 新增「设置」：可选开启自动守护（开机自启），默认关闭，不开启时行为与旧版一致
  - 常驻守护：后台轻量守护进程（内存约 20–30MB），平台退出后自动修复被改回的名字
  - 计划任务轻量巡检：登录时 + 每 10 分钟静默检查一次，不常驻进程，资源占用几乎为 0
  - Steam 启动后校验：仅对 LibCN 自己启动的 Steam（「启动Steam并汉化」/ 一键汉化）且当前没有游戏运行时，发现名字被同步改回才自动关闭 Steam 重新修复再启动；手动打开的 Steam 或正在玩游戏时绝不打断，等 Steam 退出后再自动修复（仅常驻守护模式可用，勾选计划任务巡检时会自动取消并禁用）
- 界面新增「刷新数据」按钮（快捷键 F5），数据变化后无需重启软件即可重新读取
- 修复一键汉化后 Steam 重启闪退：改为优先正常关闭 Steam，等待其子进程完全退出后再启动
- 继续扩充共享词表至 5200+ 条

### v1.0.8 (2026-12-18)

- Steam 显示名改为与客户端一致：优先读取 `name_localized.schinese`，已安装游戏也以 appinfo 实际显示名为准
- 修复已安装清单与 appinfo 中文名不一致的问题（如《奥日与黑暗森林：终极版》被缩写）
- 修复 Steam 元数据同步覆盖后工具误判或个别游戏变回英文的问题（重新写入即可恢复）
- 每次启动软件都会主动检查一次更新（不再受 24 小时节流限制）

### v1.0.7 (2026-12-18)

- 界面页脚新增作者信息（可乐 / QQ：22256514）和仓库地址（https://github.com/kelecc/LibCN）

### v1.0.6 (2026-12-18)

- 项目更名：**LibCN 库译**（英文名 LibCN，中文名 库译）
- 默认进入 Steam，平台切换改为 Steam 在左、Epic 在右
- Steam 支持整个游戏库：已安装 + 未安装 + 家庭库共享（解析 appinfo 分片缓存）
- 修复 appinfo 写入缺少 sortas / name_localized.schinese 及 CRC32 导致 Steam 不生效的问题
- 修复手动译名对已有中文名/工具类应用（如 Godot Engine）不生效的问题
- 补充 Steam 官方/社区中文名（按 appid 兜底），升级图标资源
- 新增 Steam 命令行脚本与 `一键汉化Steam.bat` / `启动Steam并汉化.bat`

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

**作者**：可乐　**QQ**：22256514　**仓库**：https://github.com/kelecc/LibCN  
**最后更新**：2026-12-30
