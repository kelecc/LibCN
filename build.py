# -*- coding: utf-8 -*-
"""
打包脚本：将 Epic 库中文化工具打包成可分发的 zip

运行：python build.py
输出：dist/epic-cn.zip（包含整个程序目录，用户解压后双击 epic-cn.exe 即可）

为什么用 onedir 而不是 onefile：
  onefile 模式需要在临时目录解压，某些环境下会报
  "Could not create temporary directory!" 错误。
  onedir 模式更稳定，且用户解压后直接双击即可运行。
"""
import os
import sys
import subprocess
import shutil
import tempfile
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
os.chdir(HERE)

# Windows 控制台/管道默认编码可能不是 UTF-8，避免打包脚本自身因 emoji 报错
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass

print("=" * 60)
print("Epic 库中文化工具 - 打包脚本")
print("=" * 60)
print()

# 先把最新词表导出成 data/names.json（客户端在线同步用的数据文件）
print("导出在线词表 data/names.json ...")
subprocess.run([sys.executable, os.path.join(HERE, "export_names.py")], check=True)
print()

# 检查 PyInstaller
try:
    import PyInstaller
    print(f"✓ PyInstaller {PyInstaller.__version__} 已安装")
except ImportError:
    print("✗ PyInstaller 未安装，正在安装...")
    subprocess.run([sys.executable, "-m", "pip", "install", "pyinstaller", "-q"])
    import PyInstaller
    print(f"✓ PyInstaller {PyInstaller.__version__} 安装完成")

print()
print("清理旧文件...")
# 用户备份存放在 dist/epic-cn/backups，重新打包前先保存，避免被清理掉
backup_hold = None
old_backups = os.path.join("dist", "epic-cn", "backups")
if os.path.isdir(old_backups):
    backup_hold = tempfile.mkdtemp(prefix="epiccn_backups_")
    shutil.copytree(old_backups, os.path.join(backup_hold, "backups"))
    print(f"已暂存 {len(os.listdir(old_backups))} 个备份目录")
try:
    for d in ["build", "dist"]:
        if os.path.exists(d):
            shutil.rmtree(d)
    for f in os.listdir("."):
        if f.endswith(".spec"):
            os.remove(f)
except Exception as e:
    # 旧版 exe 还在运行、或被 Epic 等进程占用时清理会失败，此时必须把备份放回去
    if backup_hold:
        shutil.copytree(os.path.join(backup_hold, "backups"),
                        old_backups, dirs_exist_ok=True)
        shutil.rmtree(backup_hold, ignore_errors=True)
    print(f"✗ 清理旧文件失败：{e}")
    print("  请先完全退出 epic-cn.exe 和 Epic 客户端后再重新打包")
    sys.exit(1)

print()
print("开始打包（onedir 模式）...")
print()

# PyInstaller 命令
cmd = [
    sys.executable, "-m", "PyInstaller",
    "--onedir",             # 打包成目录（更稳定）
    "--windowed",           # 无控制台窗口
    "--name", "epic-cn",    # 输出目录名
    "--icon", "assets/icon.ico",  # 应用图标
    "--noupx",              # 不使用 UPX 压缩
    "--clean",              # 清理临时文件
    "--noconfirm",          # 不询问确认
    # 包含所有需要的数据文件
    "--add-data", f"src{os.pathsep}src/",
    # 显式导入所有模块
    "--hidden-import", "customtkinter",
    "--hidden-import", "tkinter",
    "--hidden-import", "tkinter.ttk",
    "--hidden-import", "tkinter.messagebox",
    "--hidden-import", "tkinter.filedialog",
    "--hidden-import", "epiccn_core",
    "--hidden-import", "epiccn_update",
    "--hidden-import", "steam_store",
    "--hidden-import", "name_aliases",
    "--hidden-import", "epic_names_cn",
    "--hidden-import", "popular_names",
    # customtkinter 里可选导入的 PIL 用不到，顺带排除被它牵连进来的大包，控制体积
    "--exclude-module", "PIL",
    "--exclude-module", "numpy",
    "--exclude-module", "psutil",
    "--exclude-module", "yaml",
    "--exclude-module", "charset_normalizer",
    # 主程序
    "src/epiccn_gui.py",
]

result = subprocess.run(cmd, capture_output=True, text=True)

def restore_backups():
    """把暂存的用户备份放回 dist（打包失败也要还原）"""
    if backup_hold:
        shutil.copytree(os.path.join(backup_hold, "backups"),
                        os.path.join("dist", "epic-cn", "backups"),
                        dirs_exist_ok=True)
        shutil.rmtree(backup_hold)

if result.returncode != 0:
    print("✗ 打包失败")
    print("STDOUT:", result.stdout[-500:] if result.stdout else "")
    print("STDERR:", result.stderr[-500:] if result.stderr else "")
    restore_backups()
    sys.exit(1)

# 复制 README 和 LICENSE 到输出目录
dist_dir = os.path.join("dist", "epic-cn")
for f in ["README.md", "LICENSE", "user_names.json", "source_map.json"]:
    src = os.path.join(HERE, f)
    if os.path.exists(src):
        shutil.copy2(src, os.path.join(dist_dir, f))

# 创建 zip
zip_name = "epic-cn.zip"
zip_path = os.path.join("dist", zip_name)
print()
print(f"正在创建 {zip_name}...")
with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zf:
    for root, dirs, files in os.walk(dist_dir):
        dirs[:] = [d for d in dirs if d != 'backups']
        for f in files:
            # 原名映射是本机缓存状态，不随分发包给其他用户
            if f == 'source_map.json':
                continue
            full = os.path.join(root, f)
            arcname = os.path.relpath(full, "dist")
            zf.write(full, arcname)

# 在线词表数据文件也放到 dist 根目录，方便作为 Release 资产上传
names_data = os.path.join(HERE, "data", "names.json")
if os.path.exists(names_data):
    shutil.copy2(names_data, os.path.join("dist", "names.json"))

# 还原用户备份（不放进 zip 分发包）
restore_backups()

size_mb = os.path.getsize(zip_path) / (1024 * 1024)
print()
print(f"✓ 打包成功！")
print(f"  输出：{zip_path}")
print(f"  大小：{size_mb:.1f} MB")
print()
print("分发方式：")
print(f"  1. 在 GitHub Release 中上传 {zip_name}")
print(f"  2. 用户下载后解压，双击 epic-cn\\epic-cn.exe 即可运行")
print(f"  3. 无需安装 Python")
print()
print("完成！")
