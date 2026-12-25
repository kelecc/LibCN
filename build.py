# -*- coding: utf-8 -*-
"""
打包脚本：将 LibCN 库译打包成可分发的 zip

运行：python build.py
输出：dist/LibCN-v<版本号>.zip（包含整个程序目录，用户解压后双击 LibCN.exe 即可）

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

# 版本号统一取自 src/libcn_update.py 的 APP_VERSION，避免打包文件名和程序内版本不一致
sys.path.insert(0, os.path.join(HERE, "src"))
from libcn_update import APP_VERSION

# Windows 控制台/管道默认编码可能不是 UTF-8，避免打包脚本自身因 emoji 报错
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass

print("=" * 60)
print("LibCN 库译 - 打包脚本")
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
# 用户备份/手动译名/原始英文名记录存放在 dist/LibCN 下，重新打包前先保存，
# 避免被清理或覆盖。
old_app_dir = os.path.join("dist", "LibCN")
USER_DATA_DIRS = ["backups", "backups_steam"]
USER_DATA_FILES = ["user_names.json", "steam_sources.json", "source_map.json"]
data_hold = tempfile.mkdtemp(prefix="libcn_data_")
held_any = False
for d in USER_DATA_DIRS:
    src = os.path.join(old_app_dir, d)
    if os.path.isdir(src):
        shutil.copytree(src, os.path.join(data_hold, d))
        held_any = True
        if d == "backups":
            print(f"已暂存 {len(os.listdir(src))} 个 Epic 备份目录")
for f in USER_DATA_FILES:
    src = os.path.join(old_app_dir, f)
    if os.path.isfile(src):
        shutil.copy2(src, os.path.join(data_hold, f))
        held_any = True


def restore_user_data():
    """把暂存的用户数据放回 dist/LibCN（打包失败也要还原）"""
    if not held_any:
        return
    dst_dir = os.path.join("dist", "LibCN")
    os.makedirs(dst_dir, exist_ok=True)
    for d in USER_DATA_DIRS:
        src = os.path.join(data_hold, d)
        if os.path.isdir(src):
            shutil.copytree(src, os.path.join(dst_dir, d), dirs_exist_ok=True)
    for f in USER_DATA_FILES:
        src = os.path.join(data_hold, f)
        if os.path.isfile(src):
            shutil.copy2(src, os.path.join(dst_dir, f))
    shutil.rmtree(data_hold, ignore_errors=True)


try:
    for d in ["build", "dist"]:
        if os.path.exists(d):
            shutil.rmtree(d)
    for f in os.listdir("."):
        if f.endswith(".spec"):
            os.remove(f)
except Exception as e:
    restore_user_data()
    print(f"✗ 清理旧文件失败：{e}")
    print("  请先完全退出 LibCN.exe 和 Steam / Epic 客户端后再重新打包")
    sys.exit(1)

print()
print("开始打包（onedir 模式）...")
print()

# PyInstaller 命令
cmd = [
    sys.executable, "-m", "PyInstaller",
    "--onedir",             # 打包成目录（更稳定）
    "--windowed",           # 无控制台窗口
    "--name", "LibCN",      # 输出目录名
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
    "--hidden-import", "libcn_core",
    "--hidden-import", "libcn_guard",
    "--hidden-import", "libcn_update",
    "--hidden-import", "steam_store",
    "--hidden-import", "steam_appinfo",
    "--hidden-import", "steam_appid_cn",
    "--hidden-import", "name_aliases",
    "--hidden-import", "libcn_names_cn",
    "--hidden-import", "popular_names",
    # customtkinter 里可选导入的 PIL 用不到，顺带排除被它牵连进来的大包，控制体积
    "--exclude-module", "PIL",
    "--exclude-module", "numpy",
    "--exclude-module", "psutil",
    "--exclude-module", "yaml",
    "--exclude-module", "charset_normalizer",
    # 主程序
    "src/libcn_gui.py",
]

result = subprocess.run(cmd, capture_output=True, text=True)

if result.returncode != 0:
    print("✗ 打包失败")
    print("STDOUT:", result.stdout[-500:] if result.stdout else "")
    print("STDERR:", result.stderr[-500:] if result.stderr else "")
    restore_user_data()
    sys.exit(1)

# 复制 README 和 LICENSE 到输出目录
# 注意：user_names.json / source_map.json / steam_sources.json 是用户本机数据，
# 绝不能放进分发包，否则用户解压覆盖时会冲掉自己手动保存的译名。
dist_dir = os.path.join("dist", "LibCN")
for f in ["README.md", "LICENSE"]:
    src = os.path.join(HERE, f)
    if os.path.exists(src):
        shutil.copy2(src, os.path.join(dist_dir, f))

# 创建 zip（文件名带版本号，避免不同版本混淆）
zip_name = f"LibCN-v{APP_VERSION}.zip"
zip_path = os.path.join("dist", zip_name)
print()
print(f"正在创建 {zip_name}...")
with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zf:
    for root, dirs, files in os.walk(dist_dir):
        dirs[:] = [d for d in dirs if d not in ('backups', 'backups_steam')]
        for f in files:
            # 用户本机记录不随分发包给其他用户（user_names.json 也在此列）
            if f in USER_DATA_FILES:
                continue
            full = os.path.join(root, f)
            arcname = os.path.relpath(full, "dist")
            zf.write(full, arcname)

# 在线词表数据文件也放到 dist 根目录，方便作为 Release 资产上传
names_data = os.path.join(HERE, "data", "names.json")
if os.path.exists(names_data):
    shutil.copy2(names_data, os.path.join("dist", "names.json"))

# 还原用户数据（不放进 zip 分发包）
restore_user_data()

size_mb = os.path.getsize(zip_path) / (1024 * 1024)
print()
print(f"✓ 打包成功！")
print(f"  输出：{zip_path}")
print(f"  大小：{size_mb:.1f} MB")
print()
print("分发方式：")
print(f"  1. 在 GitHub Release 中上传 {zip_name}")
print(f"  2. 用户下载后解压，双击 LibCN\\LibCN.exe 即可运行")
print(f"  3. 无需安装 Python")
print()
print("完成！")
