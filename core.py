# -*- coding: utf-8 -*-
"""
IPTV 鉴权与 M3U 生成内核
移植自 iptv_standalone/iptv_auth_simulator.py：
保留 6 步鉴权、3DES 加密、频道解析与 M3U 生成的原有逻辑，
仅将硬编码参数改为配置注入，并将输出改为回调，供 GUI 实时展示。
"""
import os
import re
import time
import json
import random
import binascii
import urllib.parse
import threading

import requests
from Crypto.Cipher import DES3
from Crypto.Util.Padding import pad

from config import ensure_template, render_dates, output_m3u_name
from groups import group_of


STEPS = [
    ("初始请求", "logo / upgrade"),
    ("登录请求", "解析鉴权参数"),
    ("获取令牌", "多 IP 自动回退"),
    ("功能鉴权", "funcportalauth"),
    ("认证升级", "iptvToken"),
    ("频道构建", "写出 M3U"),
]


def split_filter_ips(raw):
    """配置里的过滤 IP 每行一个，不用逗号分隔。"""
    return [x.strip() for x in (raw or "").replace("\r", "\n").split("\n") if x.strip()]


def normalize_catchup_params(raw):
    """配置里每行一个回看参数，输出时统一用 & 连接。兼容旧的 & 写法。"""
    parts = (raw or "").replace("\r", "\n").split("\n")
    return "&".join(p.strip().strip("&").strip() for p in parts if p.strip("& "))


def parse_channel_info_names(text):
    """解析 top.jsSetChannelInfo(...)，建立 videoID / ChannelID -> 权威频道名 的映射。

    频道号信息里的名称是权威值（如 CCTV-5HD / CCTV-5+HD），且可能含 \\uXXXX 转义。
    名称做标准化：Unicode 解码 + 去横杠，使其与 jsSetConfig('Channel') 的
    ChannelName 风格一致（CCTV-5+HD -> CCTV5+HD）。
    这样即使采集源把两个不同频道都错标成 CCTV5HD，也能按 videoID 还原真实名称。
    """
    mapping = {}
    pattern = re.compile(r"jsSetChannelInfo\((.*?)\)\s*;", re.DOTALL)
    for body in pattern.findall(text or ""):
        parts = re.findall(r"'([^']*)'", body)
        if len(parts) < 15:
            continue
        channel_id = parts[4]
        raw_name = parts[5]
        video_id = parts[14]
        try:
            name = json.loads('"%s"' % raw_name.replace('"', '\\"'))
        except Exception:
            name = raw_name
        name_norm = name.replace("-", "").replace("－", "").strip()
        if not name_norm:
            continue
        for key in (video_id, channel_id):
            if key:
                mapping[key] = name_norm
    return mapping


def extract_media_id(*texts):
    """从 rtsp / igmp 地址中按顺序提取 videoid / programid / contentid。"""
    for t in texts:
        if not t:
            continue
        m = re.search(r"[?&](?:videoid|programid|contentid)=([A-Za-z0-9]+)", t, re.IGNORECASE)
        if m:
            return m.group(1)
    return None


class AuthError(Exception):
    """鉴权/采集未成功，携带可直接展示给用户的明确原因。"""
    pass


class IPTVAuthenticator:
    def __init__(self, config, workdir, log_cb=None, step_cb=None, stop_event=None):
        cfg = config
        acc = cfg["account"]
        ep = cfg["endpoints"]
        self.rules = cfg["rules"]
        self.workdir = workdir
        self.log_cb = log_cb or (lambda msg, level="info": None)
        self.step_cb = step_cb or (lambda idx, status: None)
        self.stop_event = stop_event or threading.Event()

        self.session = requests.Session()
        self.session.timeout = 30
        self.user_id = acc["user_id"]
        self.password = acc["password"]
        self.mac = acc["mac"]
        self.stb_id = acc["stb_id"]
        self.ip = acc["ip"]

        self.ep_initial = ep["initial"]
        self.ep_login = ep["login"]
        self.ep_token = ep["token_urls"]
        self.ep_function = ep["function"]
        self.ep_auth = ep["auth_upgrade"]
        self.ep_frameset = ep["frameset"]

        self.headers = {
            "User-Agent": "Mozilla/5.0 (X11; Linux x86_64; SkyworthBrowser) AppleWebKit/534.24 (KHTML, like Gecko) Safari/534.24 SkWebKit-HB-CTC",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
            "Accept-Encoding": "gzip,deflate",
            "Accept-Language": "zh-cn,en-us,en",
            "Connection": "keep-alive",
        }
        self.session.headers.update(self.headers)

        self.log_dir = os.path.join(workdir, "log")
        os.makedirs(self.log_dir, exist_ok=True)
        self.log_file = os.path.join(self.log_dir, "iptv_auth_log_%d.txt" % int(time.time()))

        self.collected_ips = {}
        self.token_ip_records = {}
        self._load_token_ip_records()

        self.stats = {
            "channels_sdp": 0,
            "channels_out": 0,
            "added": [],
            "removed": [],
            "filtered": [],
            "no_igmp": [],
            "sdp_fallback": [],
            "name_corrected": [],
            "token_ip": None,
            "ip_count": 0,
            "log_file": os.path.basename(self.log_file),
        }

    # ---------- 回调 ----------
    def log(self, msg, level="info"):
        self.log_cb(msg, level)

    def step(self, idx, status):
        self.step_cb(idx, status)

    def check_stop(self):
        if self.stop_event.is_set():
            raise InterruptedError("用户已停止")

    # ---------- 令牌服务器 IP 历史 ----------
    def _load_token_ip_records(self):
        path = os.path.join(self.log_dir, "token_server_ips.txt")
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line or line.startswith("#"):
                        continue
                    parts = line.split("\t", 1)
                    if len(parts) == 2:
                        self.token_ip_records[parts[0]] = parts[1]

    def _save_token_ip_records(self):
        path = os.path.join(self.log_dir, "token_server_ips.txt")
        with open(path, "w", encoding="utf-8") as f:
            f.write("# token_server_ips.txt - IPTV 获取用户令牌环节的服务器IP历史记录\n")
            f.write("# 格式: IP地址\t首次获取到的时间\n")
            for ip in sorted(self.token_ip_records):
                f.write("%s\t%s\n" % (ip, self.token_ip_records[ip]))

    # ---------- 请求日志 ----------
    def log_request(self, name, response):
        import time as _t
        ts = _t.strftime("%Y-%m-%d %H:%M:%S")
        body = "[%s] %s 请求日志:\n" % (ts, name)
        body += "状态码: %s\n" % response.status_code
        req_url = response.request.url
        for ip in re.findall(r"https?://(\d+\.\d+\.\d+\.\d+)", req_url):
            self.collected_ips.setdefault(ip, set()).add(name)
        body += "请求URL: %s\n" % req_url
        body += "请求头部:\n"
        for k, v in response.request.headers.items():
            body += "  %s: %s\n" % (k, v)
        body += "返回头部:\n"
        for k, v in response.headers.items():
            body += "  %s: %s\n" % (k, v)
        body += "返回内容:\n"
        body += response.text
        body += "\n" + "=" * 50 + "\n"
        with open(self.log_file, "a", encoding="utf-8") as f:
            f.write(body)
        self.log("%s 状态码: %s" % (name, response.status_code),
                 "ok" if response.status_code == 200 else "warn")

    # ---------- 3DES 鉴权（原逻辑） ----------
    def CTCGetAuthInfo(self, param):
        return self.GetAuthInfo(param, "$CTC")

    def GetAuthInfo(self, paramString1, paramString2):
        l = random.randint(0, 99999999)
        str5 = "%s$%s" % (l, paramString1)
        str6 = "%s$%s" % (str5, self.user_id)
        str7 = "%s$%s" % (str6, self.stb_id)
        str8 = "%s$%s" % (str7, self.ip)
        str9 = "%s$%s" % (str8, self.mac)
        str10 = "%s$%s" % (str9, paramString2)
        return self.SkCommon_Union3DesEncrypt(str10, self.password)

    def GetHuaWeiMD5(self, password, date):
        import hashlib
        m = hashlib.md5()
        m.update(("%s%s" % (password, date)).encode("utf-8"))
        return m.hexdigest()

    def GetGDMD5(self, password):
        import hashlib
        m = hashlib.md5()
        m.update(password.encode("utf-8"))
        return m.hexdigest()

    def SkCommon_Union3DesEncrypt(self, plaintext, key):
        key = key[:24] if len(key) > 24 else key.ljust(24, "0")
        try:
            cipher = DES3.new(key.encode("ASCII"), DES3.MODE_ECB)
            data = cipher.encrypt(pad(plaintext.encode("ASCII"), DES3.block_size))
        except ValueError:
            from Crypto.Cipher import DES
            cipher = DES.new(key[:8].encode("ASCII"), DES.MODE_ECB)
            data = cipher.encrypt(pad(plaintext.encode("ASCII"), DES.block_size))
        return binascii.hexlify(data).decode("ASCII").upper()

    # ---------- 步骤 1 初始请求 ----------
    def initial_request(self):
        self.step(0, "running")
        params = {"sk_action": "logo", "type": "E900-S", "Mac": self.mac, "UserID": self.user_id}
        headers = {"User-Agent": "Dalvik/1.6.0 (Linux; U; Android 4.4.2; E900-S Build/00100300000090001117)"}
        resp = self.session.get(self.ep_initial, params=params, headers=headers, timeout=15)
        self.log_request("初始请求", resp)
        self.step(0, "done")
        return resp

    # ---------- 步骤 2 登录请求 ----------
    def login_request(self):
        self.step(1, "running")
        params = {"UserID": self.user_id, "Action": "Login", "Mode": "MENU"}
        resp = self.session.get(self.ep_login, params=params, timeout=15)
        self.log_request("登录请求", resp)
        html = resp.text
        m = re.search(r"Authentication\.CTCGetAuthInfo\('(.*?)'\)", html, re.DOTALL)
        if m:
            self.auth_info_param = m.group(1)
            self.log("获取到 Authentication.CTCGetAuthInfo 参数")
        else:
            self.auth_info_param = "@@202604071058593025205500000000"
            self.log("未找到鉴权参数，使用默认值", "warn")

        action = None
        m = re.search(r"<form action=\"(.*?)\"", html, re.DOTALL)
        if m:
            action = m.group(1)
        else:
            m = re.search(r"<form action='(.*?)'", html, re.DOTALL)
            if m:
                action = m.group(1)
        if action:
            self.get_user_token_url = action
            self.log("获取到 form action: %s" % action)
        else:
            self.get_user_token_url = self.ep_token[0]
            self.log("未找到 form action，使用配置的首个令牌地址", "warn")
        self.step(1, "done")
        return resp

    # ---------- 令牌响应有效性判定 ----------
    def _token_response_ok(self, response):
        """判定令牌响应是否为真正的鉴权成功页。
        返回 (是否有效, 原因)。成功需满足 HTTP 200 且拿到 UserToken 或跳转链，
        并且不含 errcode 错误标志。"""
        if response.status_code != 200:
            return False, "HTTP %d" % response.status_code
        html = response.text or ""
        # 明确的鉴权失败错误码（如本次的 errcode = 2）
        m = re.search(r"\berrcode\s*=\s*(\d+)", html)
        if m and m.group(1) != "0" and m.group(1) != "200":
            return False, "errcode=%s" % m.group(1)
        if "error handler" in html.lower() or "错误码0300" in html or "errorHandler" in html:
            return False, "服务端错误页"
        # 成功标志：会话 Cookie 拿到 UserToken，或页面给出 CTCSetConfig / 跳转链
        token = self.session.cookies.get("UserToken")
        has_set = bool(re.search(r"CTCSetConfig\(['\"]UserToken['\"]", html))
        has_jump = bool(re.search(r"document\.location\s*=", html))
        if token:
            self.user_token = token
            return True, "ok"
        if has_set or has_jump:
            return True, "ok"
        return False, "无令牌且无跳转（可能为鉴权失败页）"

    # ---------- 步骤 3 获取用户令牌 ----------
    def get_user_token(self):
        self.step(2, "running")
        urls_to_try = [self.get_user_token_url] + [u for u in self.ep_token if u != self.get_user_token_url]
        param = getattr(self, "auth_info_param", "@@202604071058593025205500000000")
        authenticator = self.CTCGetAuthInfo(param)
        data = {"UserID": self.user_id, "Authenticator": authenticator}
        headers = {
            "Origin": self.ep_login.rsplit("/", 1)[0],
            "Referer": self.ep_login,
            "Content-Type": "application/x-www-form-urlencoded",
        }
        response = None
        for url in urls_to_try:
            self.check_stop()
            ip_m = re.search(r"https?://(\d+\.\d+\.\d+\.\d+)", url)
            ip = ip_m.group(1) if ip_m else None
            if ip and ip not in self.token_ip_records:
                self.token_ip_records[ip] = time.strftime("%Y-%m-%d %H:%M:%S")
                self.log("新令牌服务器IP: %s" % ip)
            try:
                response = self.session.post(url, data=data, headers=headers, timeout=10)
                self.log_request("获取用户令牌", response)
                # 只有拿到真正的令牌成功页才算成功；errcode 错误页必须继续回退
                ok, reason = self._token_response_ok(response)
                if ok:
                    self.stats["token_ip"] = ip
                    self.log("令牌获取成功（使用: %s）" % url, "ok")
                    break
                self.log("令牌服务器 %s 返回无效响应（%s），尝试下一个 IP" % (ip, reason), "warn")
                if ip:
                    self.collected_ips.setdefault(ip, set()).add("获取用户令牌（无效响应）")
                self.last_token_error = reason
            except Exception:
                self.log("令牌请求超时（当前 IP: %s 不可用），即将自动尝试下一个令牌服务器" % ip, "warn")
                if ip:
                    self.collected_ips.setdefault(ip, set()).add("获取用户令牌（fallback失败）")
                self.last_token_error = "请求超时"
                continue
        if not getattr(self, "user_token", None):
            detail = getattr(self, "last_token_error", "无有效令牌")
            self.log("鉴权失败：所有令牌服务器均未返回有效令牌（%s）。请检查账号密码、IP/MAC/STBID 绑定或账号状态。" % detail, "danger")
            self.step(2, "error")
            return None

        html = response.text
        m = re.search(r"document.location='(.*?)'", html)
        if m:
            location_url = m.group(1)
            self.log("获取到 document.location")
            channel_resp = self.session.get(location_url, headers={"Referer": self.ep_token[0]}, timeout=15)
            self.log_request("频道列表请求", channel_resp)
            m2 = re.search(r"document.location='(.*?)'", channel_resp.text)
            if m2:
                new_url = m2.group(1)
                service_resp = self.session.get(new_url, headers={"Referer": location_url}, timeout=15)
                self.log_request("服务入口请求", service_resp)
                token = self.session.cookies.get("UserToken")
                if token:
                    self.user_token = token
                    self.log("获取到 UserToken 与 UserIP", "ok")
                m3 = re.search(r"top.document.location='(.*?)'", service_resp.text)
                if m3:
                    loc = m3.group(1).strip()
                    q = urllib.parse.parse_qs(urllib.parse.urlparse(loc).query)
                    if "UserIP" in q:
                        self.ip = q["UserIP"][0]
                        self.log("更新 UserIP: %s" % self.ip)
        self.step(2, "done")
        return response

    # ---------- 步骤 4 功能页面请求 ----------
    def function_request(self):
        self.step(3, "running")
        params = {
            "UserGroupNMB": "67", "EPGGroupNMB": "0",
            "UserToken": getattr(self, "user_token", None) or self.session.cookies.get("UserToken"),
            "UserID": self.user_id, "STBID": self.stb_id, "DynamicAuthIP": "172.168.10.28",
        }
        resp = self.session.get(self.ep_function, params=params, timeout=15)
        self.log_request("功能页面请求", resp)
        m = re.search(r"top\.document\.location\s*=\s*'([^']+)'", resp.text, re.DOTALL)
        if m:
            raw = m.group(1).strip()
            parsed = urllib.parse.urlparse(raw)
            q = urllib.parse.parse_qs(parsed.query, keep_blank_values=True)
            fixed = urllib.parse.urlunparse(parsed._replace(query=urllib.parse.urlencode(q, doseq=True)))
            bal = self.session.get(fixed, headers={"Referer": self.ep_function}, timeout=15)
            self.log_request("平衡 EPG 请求", bal)
            js = bal.cookies.get("JSESSIONID")
            if js:
                self.session.cookies.set("JSESSIONID", js)
            html = bal.text
            form = {}
            for name in ("UserToken", "UserID", "STBID", "stbinfo", "prmid", "stbtype", "drmsupplier"):
                fm = re.search(r'<input type="hidden" name="%s" value="([^"]+)"' % name, html)
                if fm:
                    form[name] = fm.group(1)
            for name in ("easip", "networkid"):
                fm = re.search(r'<input type="hidden" name="%s" value=([^">]+)' % name, html)
                if fm:
                    form[name] = fm.group(1)
            func_url = "http://121.60.129.220:8080/iptvepg/function/funcportalauth.jsp"
            headers = {"Origin": "http://121.60.129.220:8080", "Referer": fixed,
                       "Content-Type": "application/x-www-form-urlencoded"}
            far = self.session.post(func_url, data=form, headers=headers, timeout=15)
            self.log_request("funcportalauth 请求", far)
        self.step(3, "done")
        return resp

    # ---------- 步骤 5 认证升级 ----------
    def auth_upgrade(self):
        self.step(4, "running")
        url = "%s/%s" % (self.ep_auth.rstrip("/"), self.user_id)
        resp = self.session.get(url, headers={"Referer": "http://121.60.129.220:8080/iptvepg/frame234/authBySecond.jsp"}, timeout=15)
        self.log_request("认证升级", resp)
        try:
            data = resp.json()
            if "iptvToken" in data:
                self.session.cookies.set("iptvToken", data["iptvToken"])
                self.log("保存 iptvToken", "ok")
        except Exception:
            m = re.search(r"iptvToken=([^&]+)", resp.text)
            if m:
                self.session.cookies.set("iptvToken", m.group(1))
                self.log("保存 iptvToken", "ok")
        self.step(4, "done")
        return resp

    # ---------- 步骤 6 框架构建 + M3U 生成 ----------
    def frameset_builder(self):
        self.step(5, "running")
        data = {"MAIN_WIN_SRC": "/iptvepg/frame234/portal.jsp", "NEED_UPDATE_STB": "1",
                "BUILD_ACTION": "FRAMESET_BUILDER", "hdmistatus": "undefined"}
        headers = {"Origin": "http://121.60.129.220:8080",
                    "Referer": "http://121.60.129.220:8080/iptvepg/function/frameset_judger.jsp",
                    "Content-Type": "application/x-www-form-urlencoded"}
        resp = self.session.post(self.ep_frameset, data=data, headers=headers, timeout=15)
        self.log_request("框架构建请求", resp)

        with open(os.path.join(self.workdir, "frameset_builder.html"), "w", encoding="utf-8") as f:
            f.write(resp.text)

        # 逐条解析 jsSetConfig('Channel','...')，不能只抓 ChannelName/ChannelURL/TimeShiftURL：
        # 对配置 filter_ip 命中的 IGMP 频道，需要从 ChannelSDP 的 `|rtsp://...` 中取直播源。
        record_pattern = re.compile(r"jsSetConfig\(\s*'Channel'\s*,\s*'(.*?)'\s*\)\s*;", re.DOTALL)

        def attr(block, key):
            m = re.search(r'\b%s\s*=\s*"([^"]*)"' % re.escape(key), block)
            return m.group(1) if m else ""

        def rtsp_from_sdp(sdp):
            m = re.search(r"\|(rtsp://[^|]+)", sdp or "", re.IGNORECASE)
            return m.group(1).strip() if m else ""

        # 频道号信息表：videoID/programID -> 权威频道名，用来纠正同名频道（如两个 CCTV5HD）
        info_names = parse_channel_info_names(resp.text)
        channels = []
        filter_ips = split_filter_ips(self.rules.get("filter_ip"))
        for block in record_pattern.findall(resp.text):
            name = attr(block, "ChannelName")
            url = attr(block, "ChannelURL")
            shift = attr(block, "TimeShiftURL")
            sdp = attr(block, "ChannelSDP")
            if not name or not url:
                continue
            # 用频道号信息表按 videoID 纠正频道名：同名但真实身份不同的频道（CCTV5HD/CCTV5+HD）
            media_id = extract_media_id(sdp, shift, url)
            if media_id and media_id in info_names:
                authoritative = info_names[media_id]
                if authoritative and authoritative != name:
                    self.log("频道名纠正：%s → %s（依据频道号 %s 的权威名称）" % (name, authoritative, media_id), "warn")
                    self.stats["name_corrected"].append("%s → %s" % (name, authoritative))
                    name = authoritative
            if filter_ips and url.strip().lower().startswith("igmp://"):
                im = re.search(r"(\d+\.\d+\.\d+\.\d+)(?::\d+)?", url)
                matched_ip = im.group(1) if im else ""
                if matched_ip in filter_ips:
                    rtsp = rtsp_from_sdp(sdp)
                    if rtsp:
                        self.log("频道 %s 的 IGMP 地址 %s 命中过滤规则，已从 ChannelSDP 取 RTSP 地址作为直播源。" % (name, matched_ip), "ok")
                        self.stats["sdp_fallback"].append(name)
                        url = rtsp
            channels.append((name, url, shift))
        self.stats["channels_sdp"] = len(channels)

        # 关键保护：解析不到频道说明鉴权未通过（返回的是错误页），
        # 此时绝不写出空的 sdp / M3U，避免覆盖上一次的成功结果。
        if not channels:
            self.log("未解析到任何频道：服务端返回的不是频道页，鉴权未通过。已保留原有数据文件。", "danger")
            self.step(5, "error")
            raise AuthError("采集到 0 个频道：服务端返回的不是频道列表（可能鉴权未通过或账号/绑定参数异常）。原有数据已保留，请检查日志后重试。")

        self.log("已保存 %d 个频道到 channel_sdp.txt" % len(channels), "ok")
        sdp_path = os.path.join(self.workdir, "channel_sdp.txt")
        with open(sdp_path, "w", encoding="utf-8") as f:
            for name, url, shift in channels:
                f.write("%s\t%s\t%s\n" % (name, url, shift))

        self._update_m3u(channels)
        self.step(5, "done")
        return resp

    def _update_m3u(self, channels):
        r = self.rules
        tpl = r.get("template_m3u", "template.m3u")
        out_name = output_m3u_name({"rules": r})
        use_epg = r.get("epg", True)
        epg_url = r.get("epg_url", "http://epg.51zmt.top:8000/e1.xml.gz")
        gateway = r.get("gateway", "http://192.168.100.1:4022").rstrip("/")
        fcc = r.get("fcc", "121.60.255.120:15970")
        filter_ips = split_filter_ips(r.get("filter_ip"))
        use_group = r.get("group_title", True)
        use_catchup = r.get("catchup", True)
        catchup_params = normalize_catchup_params(r.get("catchup_params"))
        use_fcc = r.get("fcc_param", True)

        tpl_path = os.path.join(self.workdir, tpl)
        if not os.path.exists(tpl_path):
            self.log("配置的模板文件「%s」不存在，已自动回退使用内置默认模板 template.m3u，请检查「参数配置 → 模板 M3U」的路径是否正确。" % tpl, "warn")
            ensure_template()
            tpl_path = os.path.join(self.workdir, "template.m3u")
        with open(tpl_path, "r", encoding="utf-8") as f:
            content = f.read()

        # 将 M3U 头部（#EXTM3U 行）日期改为当天，并按配置写入/移除 x-tvg-url
        content_lines = content.split("\n")
        for ci, cline in enumerate(content_lines):
            if cline.strip().startswith("#EXTM3U"):
                head = render_dates(cline)
                head = re.sub(r'\s*x-tvg-url="[^"]*"', '', head)
                if use_epg and epg_url and str(epg_url).strip():
                    head = head.rstrip() + ' x-tvg-url="%s"' % str(epg_url).strip()
                content_lines[ci] = head
                break
        content = "\n".join(content_lines)

        channel_dict = {}
        for name, url, shift in channels:
            im = re.search(r"(\d+\.\d+\.\d+\.\d+):(\d+)", url)
            if not im:
                self.stats["no_igmp"].append(name)
                continue
            ip, port = im.group(1), im.group(2)
            if ip in filter_ips:
                self.stats["filtered"].append(name)
                continue
            channel_dict[name] = (ip, port, url, shift)

        lines = content.split("\n")
        orig_names = []
        i = 0
        while i < len(lines):
            line = lines[i].strip()
            if line.startswith("#EXTINF:"):
                orig_names.append(line.split(",")[-1])
                i += 2
            else:
                i += 1

        self.stats["removed"] = [n for n in orig_names if n not in channel_dict]
        self.stats["added"] = [n for n in channel_dict if n not in orig_names]

        def tvg_name(n):
            # 4K 频道专用规则：卫视 4K 与 CCTV 4K 各有去尾逻辑
            if "4K" in n:
                # 规则1：含“卫视”且以 4K 结尾 → 去掉末尾 4K
                if "卫视" in n and n.endswith("4K"):
                    return n[:-2]
                # 规则2：含“CCTV”且含 4K
                if "CCTV" in n:
                    if n.endswith("4K"):
                        # 2.1 4K 在末尾：除 CCTV 与 4K 外还有其他文字则去 4K；
                        # 没有其它文字（如 CCTV4K）则保留完整名称
                        rest = n.replace("CCTV", "", 1).replace("4K", "", 1)
                        return n[:-2] if rest else n
                    # 2.2 4K 不在末尾：除 CCTV 与 4K 外只剩“(测试)”则去掉它
                    if "(测试)" in n:
                        return n.replace("(测试)", "")
                    return n
            # 默认：仅去掉末尾 HD
            return n[:-2] if n.endswith("HD") else n

        def rtsp_path(shift):
            # 回看地址只能来自 TimeShiftURL(第3列)。直播 ChannelURL 即便本身是 rtsp，
            # 也不是回看，绝不能用它来判断回看，否则 rtsp 直播频道会被误标为"有回看"。
            shift = (shift or "").strip()
            idx = shift.find("|rtsp://")
            if idx == -1:
                idx = shift.find("rtsp://")
            if idx == -1:
                return None
            part = shift[idx:].lstrip("|")
            part = part[len("rtsp://"):] if part.startswith("rtsp://") else part
            a = part.find("?AuthInfo=")
            if a != -1:
                amp = part.find("&", a)
                return part[:amp] if amp != -1 else part
            return part or None

        def extinf(n, shift):
            tvg = tvg_name(n)
            parts = ['#EXTINF:-1 tvg-name="%s"' % tvg]
            if use_group:
                g = group_of(n)
                if g:
                    parts.append('group-title="%s"' % g)
            if use_catchup:
                rp = rtsp_path(shift)
                if rp:
                    extra = ("&" + catchup_params) if catchup_params else ""
                    src = "%s/rtsp/%s%s" % (gateway, rp, extra)
                    parts.append('catchup="default"')
                    parts.append('catchup-source="%s"' % src)
            parts.append(n)
            return " ".join(parts[:-1]) + "," + parts[-1]

        def play_url(ip, port, url):
            # ChannelURL 本身是 rtsp:// 的频道（如 贵州卫视4K），直播地址走网关
            # /rtsp/ 中转：网关 + /rtsp/ + 去掉协议头的完整 ChannelURL（保留全部参数）。
            # 网关取自配置 gateway，不写死；igmp 频道仍走网关 /rtp/ 组播转发。
            if url and url.strip().lower().startswith("rtsp://"):
                raw = url.strip()
                return "%s/rtsp/%s" % (gateway, raw[len("rtsp://"):])
            u = "%s/rtp/%s:%s" % (gateway, ip, port)
            if use_fcc and fcc:
                u += "?fcc=%s" % fcc
            return u

        updated = []
        i = 0
        while i < len(lines):
            line = lines[i]
            stripped = line.strip()
            if stripped.startswith("#EXTINF:"):
                name = stripped.split(",")[-1]
                if name in channel_dict:
                    ip, port, url, shift = channel_dict[name]
                    updated.append(extinf(name, shift))
                    if i + 1 < len(lines):
                        updated.append(play_url(ip, port, url))
                        i += 2
                    else:
                        i += 1
                    continue
                else:
                    # 模板中已不在采集结果里的频道：连同其 URL 行一起移除
                    i += 2
                    continue
            updated.append(line)
            i += 1

        def channel_name_from_line(line):
            return line.strip().split(",", 1)[-1]

        def group_tags(g):
            return set(x for x in (g or "").split(";") if x)

        for name in self.stats["added"]:
            ip, port, url, shift = channel_dict[name]
            new_lines = [extinf(name, shift), play_url(ip, port, url)]
            insert_at = len(updated)
            if use_group:
                g = group_of(name)
                tags = group_tags(g)
                if tags:
                    # 优先插入标签完全相同的频道块末尾；没有同标签块时按主标签并入同类频道块
                    exact_at = -1
                    primary_at = -1
                    primary = g.split(";", 1)[0]
                    for i, line in enumerate(updated):
                        if not line.strip().startswith("#EXTINF:"):
                            continue
                        old_tags = group_tags(group_of(channel_name_from_line(line)))
                        if old_tags == tags:
                            exact_at = i
                        if primary in old_tags:
                            primary_at = i
                    if exact_at >= 0:
                        insert_at = exact_at + 2
                    elif primary_at >= 0:
                        insert_at = primary_at + 2
            updated[insert_at:insert_at] = new_lines

        out_path = os.path.join(self.workdir, out_name)
        with open(out_path, "w", encoding="utf-8") as f:
            f.write("\n".join(updated))
        self.stats["channels_out"] = len(channel_dict)
        self.log("已生成 M3U 文件：%s（共 %d 个频道，路径：%s）" % (out_name, len(channel_dict), out_path), "ok")
        self.stats["output_file"] = out_name

        log_path = os.path.join(self.workdir, "channel_update_log.txt")
        with open(log_path, "w", encoding="utf-8") as f:
            f.write("频道更新日志:\n")
            f.write("m3u 文件原始频道总数: %d\n" % len(orig_names))
            f.write("m3u 文件最新频道总数: %d\n" % self.stats["channels_out"])
            f.write("channel_sdp.txt 获取到的总共频道数: %d\n" % len(channels))
            f.write("因 IGMP 地址 %s 被剔除的频道（%d 个）:\n" % (", ".join(filter_ips) or "未配置", len(self.stats["filtered"])))
            for n in self.stats["filtered"]:
                f.write("  - %s\n" % n)
            f.write("未找到 IGMP 地址的频道（%d 个）:\n" % len(self.stats["no_igmp"]))
            for n in self.stats["no_igmp"]:
                f.write("  - %s\n" % n)
            f.write("从 ChannelSDP 回退为 RTSP 地址的频道（%d 个）:\n" % len(self.stats["sdp_fallback"]))
            for n in self.stats["sdp_fallback"]:
                f.write("  - %s\n" % n)
            f.write("依据频道号纠正的频道名（%d 个）:\n" % len(self.stats["name_corrected"]))
            for n in self.stats["name_corrected"]:
                f.write("  - %s\n" % n)
            f.write("删除的频道: %s\n" % repr(self.stats["removed"]))
            f.write("新增的频道: %s\n" % repr(self.stats["added"]))
        self.log("新增 %d 个频道，移除 %d 个频道" % (len(self.stats["added"]), len(self.stats["removed"])), "ok")

    def _write_collected_ips(self):
        path = self.log_file
        with open(path, "a", encoding="utf-8") as f:
            f.write("\n[%s] 执行过程中涉及的IP地址汇总:\n" % time.strftime("%Y-%m-%d %H:%M:%S"))
            for ip in sorted(self.collected_ips):
                f.write("  %s  [%s]\n" % (ip, "、".join(sorted(self.collected_ips[ip]))))
            f.write("=" * 50 + "\n")
        self.stats["ip_count"] = len(self.collected_ips)

    def run(self):
        started = time.time()
        self.log("开始执行 IPTV 认证流程...", "info")
        try:
            self.initial_request()
            self.check_stop()
            self.login_request()
            self.check_stop()
            if self.get_user_token() is None:
                detail = getattr(self, "last_token_error", "无有效令牌")
                self.log("获取用户令牌失败，终止流程（%s）" % detail, "danger")
                return {"ok": False, "error": "鉴权失败：未获取到有效令牌（%s）。请检查账号密码、IP/MAC/STBID 绑定或账号状态。" % detail, "elapsed": int(time.time() - started), "stats": self.stats}
            self.check_stop()
            self.function_request()
            self.check_stop()
            self.auth_upgrade()
            self.check_stop()
            self.frameset_builder()
            self._write_collected_ips()
            self._save_token_ip_records()
            elapsed = int(time.time() - started)
            self.log("流程执行完成! 用时 %ds" % elapsed, "ok")
            return {"ok": True, "elapsed": elapsed, "stats": self.stats}
        except InterruptedError:
            self.log("流程已停止", "warn")
            return {"ok": False, "error": "已停止", "elapsed": int(time.time() - started), "stats": self.stats}
        except AuthError as e:
            return {"ok": False, "error": str(e), "elapsed": int(time.time() - started), "stats": self.stats}
        except Exception as e:
            self.log("执行出错: %s: %s" % (type(e).__name__, e), "danger")
            return {"ok": False, "error": "%s: %s" % (type(e).__name__, e), "elapsed": int(time.time() - started), "stats": self.stats}
