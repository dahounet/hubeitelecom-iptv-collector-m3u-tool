# -*- coding: utf-8 -*-
"""单 exe 打包脚本：python build.py（每次打包自动递增版本号）"""
import os
import re
import sys
import shutil
import subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable
CONFIG_PATH = os.path.join(HERE, "config.py")


def bump_version(level="patch"):
    """每次生成新程序时递增版本号，保证版本号随构建自增，不会停在旧值。
    level: patch（默认，修订号+1）/ minor（次版本+1，PATCH 归零）/ major（主版本+1，后两位归零）。
    返回 (旧版本, 新版本)。"""
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        text = f.read()
    m = re.search(r'APP_VERSION\s*=\s*"v(\d+)\.(\d+)\.(\d+)"', text)
    if not m:
        raise RuntimeError("无法在 config.py 中解析 APP_VERSION")
    major, minor, patch = int(m.group(1)), int(m.group(2)), int(m.group(3))
    old = "v%d.%d.%d" % (major, minor, patch)
    if level == "major":
        major, minor, patch = major + 1, 0, 0
    elif level == "minor":
        minor, patch = minor + 1, 0
    else:
        patch += 1
    new = "v%d.%d.%d" % (major, minor, patch)
    text = text[:m.start()] + 'APP_VERSION = "%s"' % new + text[m.end():]
    with open(CONFIG_PATH, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    # 同步前端静态占位（启动画面在桥接就绪前显示，用静态版本号；就绪后由 appInfo 再次注入）
    html_path = os.path.join(HERE, "web", "index.html")
    if os.path.exists(html_path):
        with open(html_path, "r", encoding="utf-8") as f:
            html = f.read()
        html = html.replace(old, new)
        with open(html_path, "w", encoding="utf-8", newline="\n") as f:
            f.write(html)
    return old, new


_level = "patch"
if "--minor" in sys.argv:
    _level = "minor"
elif "--major" in sys.argv:
    _level = "major"
old_v, new_v = bump_version(_level)
print("版本号自动递增 (%s): %s -> %s" % (_level, old_v, new_v))

cmd = [
    PY, "-m", "PyInstaller",
    "--noconfirm",
    "--clean",
    "--onefile",
    "--windowed",
    "--name", "湖北电信IPTV频道采集与生成M3U工具",
    "--icon", os.path.join(HERE, "app.ico"),
    "--add-data", os.path.join(HERE, "web", "index.html") + os.pathsep + os.path.join("web"),
    "--add-data", os.path.join(HERE, "web", "app.js") + os.pathsep + os.path.join("web"),
    "--add-data", os.path.join(HERE, "template.m3u") + os.pathsep + ".",
    "--hidden-import", "webview",
    "--hidden-import", "webview.platforms.edgechromium",
    "--hidden-import", "clr",
    "--hidden-import", "pythonnet",
    "--hidden-import", "pyDes",
    "--hidden-import", "Crypto",
    "--hidden-import", "Crypto.Cipher.DES3",
    "--hidden-import", "Crypto.Util.Padding",
    "--collect-data", "webview",
    os.path.join(HERE, "app.py"),
]

print("执行打包命令:")
print(" ".join(cmd))
subprocess.check_call(cmd, cwd=HERE)

exe_name = "湖北电信IPTV频道采集与生成M3U工具.exe"
src = os.path.join(HERE, "dist", exe_name)
dst = os.path.join(HERE, exe_name)
if os.path.exists(src):
    shutil.copy(src, dst)
    print("打包完成:", dst)
else:
    print("打包完成，产物在 dist/ 目录")
