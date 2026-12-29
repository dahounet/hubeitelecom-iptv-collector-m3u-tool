# -*- coding: utf-8 -*-
"""GUI 启动入口与 pywebview 桥接层。"""
import os
import sys
import re
import time
import json
import threading
import traceback

import webview

import config as cfgmod
from config import APP_NAME, APP_VERSION, workdir, resource_dir
from core import IPTVAuthenticator, STEPS
from groups import group_list

CFG = cfgmod.load_config()
WD = workdir()

# 运行状态
state = {
    "running": False,
    "steps": [{"name": n, "sub": s, "status": "idle"} for n, s in STEPS],
    "logs": [],
    "result": None,
    "started_at": None,
}
state_lock = threading.Lock()
stop_event = threading.Event()
worker = None


def push_log(msg, level="info"):
    with state_lock:
        state["logs"].append({
            "time": time.strftime("%H:%M:%S"),
            "msg": msg,
            "level": level,
        })
        if len(state["logs"]) > 500:
            state["logs"] = state["logs"][-500:]


def push_step(idx, status):
    with state_lock:
        if 0 <= idx < len(state["steps"]):
            state["steps"][idx]["status"] = status


def read_text(path, default=""):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            return f.read()
    except Exception:
        return default


def file_info(path):
    try:
        st = os.stat(path)
        return {"name": os.path.basename(path), "size": st.st_size,
                "mtime": time.strftime("%m-%d %H:%M", time.localtime(st.st_mtime))}
    except Exception:
        return None


def parse_sdp_channels():
    """解析 channel_sdp.txt 得到频道列表，顺序与生成的 M3U 文件保持一致。"""
    path = os.path.join(WD, "channel_sdp.txt")
    text = read_text(path)
    rows = []
    for line in text.splitlines():
        parts = line.split("\t")
        if len(parts) < 2 or not parts[0].strip():
            continue
        name = parts[0].strip()
        url = parts[1].strip()
        # 第三列才是回看地址（TimeShiftURL）
        shift = parts[2].strip() if len(parts) > 2 else ""
        im = None
        import re
        m = re.search(r"(\d+\.\d+\.\d+\.\d+):(\d+)", url)
        if m:
            im = (m.group(1), m.group(2))
        # 频道地址：第二列完整原样（igmp://... 或 rtsp://...），协议类型用于区分/筛选
        full_addr = url
        addr_type = "rtsp" if url.lower().startswith("rtsp://") else "igmp"
        has_rtsp = "rtsp://" in shift
        # 提取回看路径到 AuthInfo 参数为止（与 M3U 生成一致），便于界面查看实际参数
        catchup_path = ""
        catchup_params = ""
        if has_rtsp:
            rp = shift[shift.find("rtsp://") + len("rtsp://"):]
            a = rp.find("?AuthInfo=")
            if a != -1:
                catchup_path = rp[:rp.find("&", a)] if "&" in rp[a:] else rp
                tail = rp[rp.find("&", a) + 1:] if "&" in rp[a:] else ""
                catchup_params = tail
            else:
                catchup_path = rp
        groups = group_list(name)
        notes = ";".join(groups) if groups else "未分组"
        rows.append({
            "name": name,
            "group": groups,
            "groupText": notes,
            "ip": im[0] if im else "",
            "port": im[1] if im else "",
            "address": full_addr,
            "addrType": addr_type,
            "catchup": has_rtsp,
            "catchupUrl": shift,
            "catchupPath": catchup_path,
            "catchupParams": catchup_params,
        })

    # 频道查看的显示顺序与生成的 M3U 文件完全一致：
    # 按 M3U 中 #EXTINF 出现的先后排列；M3U 中不存在的频道保持原有相对顺序放在末尾。
    out_path = os.path.join(WD, cfgmod.output_m3u_name(CFG))
    if os.path.exists(out_path):
        order = {}
        idx = 0
        for line in read_text(out_path).splitlines():
            s = line.strip()
            if s.startswith("#EXTINF:"):
                m3u_name = s.split(",", 1)[-1]
                if m3u_name not in order:
                    order[m3u_name] = idx
                idx += 1
        if order:
            tail = len(order)
            rows.sort(key=lambda r: order.get(r["name"], tail))
    return rows


def parse_m3u_names(path):
    text = read_text(path)
    names = []
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("#EXTINF:"):
            names.append(line.split(",")[-1])
    return names


class Api:
    """暴露给前端 JS 的桥接对象。pywebview 会自动代理其公开方法。"""

    # ---- 应用信息 ----
    def appInfo(self):
        return {"name": APP_NAME, "version": APP_VERSION, "workdir": WD}

    # ---- 配置 ----
    def getConfig(self):
        # 输出文件名由程序内部按当天日期自动生成，不作为用户可配置项下发
        return cfgmod.load_config()

    def saveConfig(self, cfg):
        try:
            global CFG
            acc = cfg.get("account", {}) if isinstance(cfg, dict) else {}
            mac = str(acc.get("mac", "") or "").strip()
            stb = str(acc.get("stb_id", "") or "").strip()
            if mac and not re.fullmatch(r"[0-9A-F]{2}(:[0-9A-F]{2}){5}", mac):
                return {"ok": False, "error": "MAC 地址格式应为 00:1A:2B:3C:4D:5E（大写十六进制，冒号分隔）"}
            if stb and not re.fullmatch(r"[0-9A-Z]+", stb):
                return {"ok": False, "error": "STB ID 只能包含大写字母和数字"}
            path = cfgmod.save_config(cfg)
            CFG = cfgmod.load_config()
            push_log("配置已保存到 config.json", "ok")
            return {"ok": True, "path": path}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def resetConfig(self):
        """只返回默认配置供界面填充，不写 config.json；须由用户点击保存才落盘。"""
        try:
            # 输出文件名由程序内部按当天日期管理：恢复默认时保留当前值，不重置
            current = cfgmod.load_config()
            keep_out = current["rules"].get("output_m3u")
            default = cfgmod.default_config()
            if keep_out:
                default["rules"]["output_m3u"] = keep_out
            return {"ok": True, "config": default}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    # ---- 运行采集 ----
    def startRun(self):
        global worker, stop_event
        with state_lock:
            if state["running"]:
                return {"ok": False, "error": "采集正在进行中"}
            state["running"] = True
            state["logs"] = []
            state["result"] = None
            state["started_at"] = time.time()
            for s in state["steps"]:
                s["status"] = "idle"
        stop_event = threading.Event()
        worker = threading.Thread(target=self._run_worker, daemon=True)
        worker.start()
        return {"ok": True}

    def _run_worker(self):
        auth = IPTVAuthenticator(
            cfgmod.load_config(), WD,
            log_cb=push_log, step_cb=push_step, stop_event=stop_event,
        )
        result = auth.run()
        with state_lock:
            state["result"] = result
            state["running"] = False

    def stopRun(self):
        stop_event.set()
        push_log("正在停止采集...", "warn")
        return {"ok": True}

    def getProgress(self):
        with state_lock:
            return {
                "running": state["running"],
                "steps": [dict(s) for s in state["steps"]],
                "logs": [dict(l) for l in state["logs"]],
                "result": state["result"],
                "elapsed": int(time.time() - state["started_at"]) if state["started_at"] else 0,
                "output_file": cfgmod.output_m3u_name(CFG),
            }

    def clearOutput(self):
        with state_lock:
            state["logs"] = []
        return {"ok": True}

    # ---- 数据视图 ----
    def getOverview(self):
        files = []
        out_name = cfgmod.output_m3u_name(CFG)
        for name in (out_name, "channel_sdp.txt",
                     "channel_update_log.txt", "frameset_builder.html"):
            info = file_info(os.path.join(WD, name))
            if info:
                files.append(info)
        token_ips = self.getTokenIps()
        out_names = parse_m3u_names(os.path.join(WD, out_name))
        update_log = read_text(os.path.join(WD, "channel_update_log.txt"))
        updated, removed = [], []
        for line in update_log.splitlines():
            if line.startswith("新增的频道:"):
                try:
                    updated = json.loads(line.split(":", 1)[1].strip().replace("'", '"'))
                except Exception:
                    updated = []
            if line.startswith("删除的频道:"):
                try:
                    removed = json.loads(line.split(":", 1)[1].strip().replace("'", '"'))
                except Exception:
                    removed = []
        logs = []
        if os.path.isdir(os.path.join(WD, "log")):
            for fn in sorted(os.listdir(os.path.join(WD, "log"))):
                if fn.startswith("iptv_auth_log_"):
                    info = file_info(os.path.join(WD, "log", fn))
                    if info:
                        logs.append(info)
            logs.reverse()
        return {
            "files": files,
            "channelCount": len(out_names),
            "added": len(updated),
            "removed": len(removed),
            "tokenIpCount": len(token_ips),
            "runLogs": logs[:6],
            "hasResult": os.path.exists(os.path.join(WD, out_name)),
        }

    def getChannels(self):
        return {"channels": parse_sdp_channels()}

    def getM3u(self):
        tpl = os.path.join(WD, CFG["rules"]["template_m3u"])
        out = os.path.join(WD, cfgmod.output_m3u_name(CFG))
        return {
            "originalName": os.path.basename(tpl),
            "outputName": os.path.basename(out),
            "original": read_text(tpl),
            "generated": read_text(out),
            "stats": dict(state["result"]["stats"]) if state["result"] and state["result"].get("stats") else None,
        }

    def getLogFiles(self):
        files = []
        d = os.path.join(WD, "log")
        if os.path.isdir(d):
            for fn in sorted(os.listdir(d)):
                if fn.startswith("iptv_auth_log_"):
                    info = file_info(os.path.join(d, fn))
                    if info:
                        files.append(info)
            files.reverse()
        return files

    def readLog(self, name):
        if "/" in name or "\\" in name or ".." in name:
            return ""
        return read_text(os.path.join(WD, "log", name))

    def getTokenIps(self):
        path = os.path.join(WD, "log", "token_server_ips.txt")
        rows = []
        for line in read_text(path).splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            parts = line.split("\t", 1)
            if len(parts) == 2:
                rows.append({"ip": parts[0], "first": parts[1]})
        return rows

    # ---- 文件操作 ----
    def openWorkdir(self):
        try:
            os.startfile(WD)
            return {"ok": True}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def openFile(self, name):
        if "/" in name or "\\" in name or ".." in name:
            return {"ok": False, "error": "非法文件名"}
        path = os.path.join(WD, name)
        if not os.path.exists(path):
            return {"ok": False, "error": "文件不存在"}
        try:
            os.startfile(path)
            return {"ok": True}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def copyText(self, text):
        """把文本写入 Windows 剪贴板（pywebview 当前版本没有 clipboard_write）。"""
        text = "" if text is None else str(text)
        try:
            import ctypes
            from ctypes import wintypes

            CF_UNICODETEXT = 13
            GMEM_MOVEABLE = 0x0002
            user32 = ctypes.WinDLL("user32", use_last_error=True)
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

            user32.OpenClipboard.argtypes = [wintypes.HWND]
            user32.OpenClipboard.restype = wintypes.BOOL
            user32.EmptyClipboard.argtypes = []
            user32.EmptyClipboard.restype = wintypes.BOOL
            user32.SetClipboardData.argtypes = [wintypes.UINT, ctypes.c_void_p]
            user32.SetClipboardData.restype = ctypes.c_void_p
            user32.CloseClipboard.argtypes = []
            user32.CloseClipboard.restype = wintypes.BOOL
            kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
            kernel32.GlobalAlloc.restype = ctypes.c_void_p
            kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
            kernel32.GlobalLock.restype = ctypes.c_void_p
            kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
            kernel32.GlobalUnlock.restype = wintypes.BOOL
            kernel32.GlobalFree.argtypes = [ctypes.c_void_p]
            kernel32.GlobalFree.restype = ctypes.c_void_p

            for _ in range(10):
                if user32.OpenClipboard(None):
                    break
                time.sleep(0.03)
            else:
                return {"ok": False, "error": "无法打开剪贴板"}

            try:
                user32.EmptyClipboard()
                data = (text + "\x00").encode("utf-16le")
                handle = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(data))
                if not handle:
                    return {"ok": False, "error": "剪贴板内存分配失败"}
                ptr = kernel32.GlobalLock(handle)
                if not ptr:
                    kernel32.GlobalFree(handle)
                    return {"ok": False, "error": "剪贴板内存锁定失败"}
                ctypes.memmove(ptr, data, len(data))
                kernel32.GlobalUnlock(handle)
                if not user32.SetClipboardData(CF_UNICODETEXT, handle):
                    kernel32.GlobalFree(handle)
                    return {"ok": False, "error": "写入剪贴板失败"}
                return {"ok": True}
            finally:
                user32.CloseClipboard()
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def exportChannels(self):
        try:
            rows = parse_sdp_channels()
            path = os.path.join(WD, "channel_export.txt")
            with open(path, "w", encoding="utf-8") as f:
                f.write("频道名称\t分组\t频道地址\t回看\t回看地址\n")
                for r in rows:
                    f.write("%s\t%s\t%s\t%s\t%s\n" % (
                        r["name"], r["groupText"], r["address"],
                        "有" if r["catchup"] else "无", r.get("catchupUrl", "")))
            return {"ok": True, "path": path}
        except Exception as e:
            return {"ok": False, "error": str(e)}


def main():
    cfgmod.ensure_template()
    html = os.path.join(resource_dir(), "web", "index.html")
    # 直接显示窗口：启动遮罩已内置在页面中，背景色与遮罩一致，既不会白屏，也能看到“正在初始化”
    window = webview.create_window(
        "%s %s" % (APP_NAME, APP_VERSION),
        html,
        js_api=Api(),
        width=1280,
        height=820,
        min_size=(1024, 680),
        hidden=False,
        background_color="#0a0f1c",
        text_select=True,
    )
    webview.start(gui="edgechromium", debug=False)


if __name__ == "__main__":
    main()
