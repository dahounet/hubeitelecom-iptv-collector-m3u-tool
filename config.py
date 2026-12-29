# -*- coding: utf-8 -*-
"""配置管理：默认值、读写 config.json、工作目录定位。"""
import os
import sys
import json
import copy
import re
import time

APP_NAME = "湖北电信IPTV频道采集与生成M3U工具"
# 版本号是唯一来源：exe 标题栏、启动画面、关于/方案说明、前端 appInfo() 全部读取这里。
# 每次发布前按「语义化版本」手动递增：主版本.次版本.修订号
#   - 主版本：不兼容的重大重构
#   - 次版本：新增功能 / 界面改版（本次 UI 全面改版 → v1.1.0）
#   - 修订号：bug 修复
# 变更记录见项目根目录 CHANGELOG.md
APP_VERSION = "v1.2.28"

DEFAULT_CONFIG = {
    "account": {
        "user_id": "",
        "password": "",
        "mac": "",
        "stb_id": "",
        "ip": "10.201.17.199",
    },
    "endpoints": {
        "initial": "http://116.210.255.59:7082/skyworth/upgrade.php",
        "login": "http://121.60.255.6:8080/iptvepg/platform/index.jsp",
        "token_urls": [
            "http://121.60.255.50:4338/GetUserToken",
            "http://121.60.255.51:4338/GetUserToken",
            "http://121.60.255.52:4338/GetUserToken",
        ],
        "function": "http://121.60.255.4:8080/iptvepg/function/index.jsp",
        "auth_upgrade": "http://116.210.254.81:8080/authZX/",
        "frameset": "http://121.60.129.220:8080/iptvepg/function/frameset_builder.jsp",
    },
    "rules": {
        "template_m3u": "template.m3u",
        "output_m3u": "iptv-2026.04.07_updated.m3u",
        "epg_url": "http://epg.51zmt.top:8000/e1.xml.gz",
        "epg": True,
        "gateway": "",
        "fcc": "121.60.255.120:15970",
        "filter_ip": "239.69.1.37",
        "group_title": True,
        "catchup": True,
        "catchup_params": "Playseek={utc:YmdHMS}-{utcend:YmdHMS}\nplaytype=1",
        "fcc_param": True,
    },
}


def workdir():
    """工作目录：打包后为 exe 所在目录，开发时为脚本所在目录。"""
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def resource_dir():
    """只读资源目录：打包后为 PyInstaller 解压目录，开发时为脚本目录。"""
    if getattr(sys, "frozen", False):
        return getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(sys.executable)))
    return os.path.dirname(os.path.abspath(__file__))


def config_path():
    return os.path.join(workdir(), "config.json")


def load_config():
    path = config_path()
    cfg = copy.deepcopy(DEFAULT_CONFIG)
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                saved = json.load(f)
            for section in ("account", "endpoints", "rules"):
                if isinstance(saved.get(section), dict):
                    cfg[section].update(saved[section])
        except Exception:
            pass
    return cfg


def save_config(cfg):
    path = config_path()
    merged = copy.deepcopy(DEFAULT_CONFIG)
    for section in ("account", "endpoints", "rules"):
        if isinstance(cfg.get(section), dict):
            merged[section].update(cfg[section])
    with open(path, "w", encoding="utf-8") as f:
        json.dump(merged, f, ensure_ascii=False, indent=2)
    return path


def default_config():
    return copy.deepcopy(DEFAULT_CONFIG)


def today_dotted():
    """当天日期，点分格式 YYYY.MM.DD。"""
    return time.strftime("%Y.%m.%d")


def render_dates(text):
    """把文本中出现的 YYYY.MM.DD 日期统一替换为当天日期。"""
    return re.sub(r"\d{4}\.\d{2}\.\d{2}", today_dotted(), text or "")


def output_m3u_name(cfg=None):
    """返回带当天日期的输出 M3U 文件名。"""
    if cfg is None:
        cfg = load_config()
    name = cfg.get("rules", {}).get("output_m3u", "iptv_updated.m3u")
    name = render_dates(name)
    if not re.search(r"\d{4}\.\d{2}\.\d{2}", name):
        base, ext = os.path.splitext(name)
        if base.endswith("_updated"):
            base = base[:-len("_updated")]
        name = "%s-%s_updated%s" % (base, today_dotted(), ext or ".m3u")
    return name


def ensure_template():
    """首次运行时把内置模板复制到工作目录，返回实际路径。"""
    dst = os.path.join(workdir(), "template.m3u")
    if not os.path.exists(dst):
        src = os.path.join(resource_dir(), "template.m3u")
        if os.path.exists(src):
            with open(src, "rb") as f:
                data = f.read()
            with open(dst, "wb") as f:
                f.write(data)
    return dst
