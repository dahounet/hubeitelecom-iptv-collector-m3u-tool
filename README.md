# 湖北电信 IPTV 频道采集与生成 M3U 工具

![License](https://img.shields.io/badge/license-MIT-green)
![Platform](https://img.shields.io/badge/platform-Windows%2010%20%7C%2011-blue)
![Python](https://img.shields.io/badge/python-3.14-blue)

一个运行在 Windows 上的单文件 GUI 工具：自动完成湖北电信 IPTV 的 **6 步鉴权**，采集频道列表，按规则自动分组，并生成可直接用于播放器的 **M3U 播放列表**（含回看地址、EPG、FCC 等）。

> 说明：本项目仅供学习与个人使用，不对 IPTV 网络接入、账号获取或运营商服务作任何保证。

---

## 功能特性

- **一键采集**：按顺序执行 6 步鉴权（初始请求 → 登录请求 → 获取令牌 → 功能鉴权 → 认证升级 → 频道构建），实时展示每一步状态与完整日志。
- **多 IP 令牌回退**：令牌服务支持逐行填写多个地址，失败时自动尝试下一个，并在「日志与 IP」页记录历史令牌服务器。
- **频道智能分组**：按频道名称自动打标签（央视、卫视、湖北、4K、CGTN、中国教育、广播、凤凰卫视及湖北各地市），多标签以英文分号 `;` 分隔。
- **地址转换**：IGMP 组播转换为 `http://<转发服务器>/rtp/<IP>:<Port>`（可附带 FCC 参数）；RTSP 与回看地址转换为 `http://<转发服务器>/rtsp/...`，由 `rtp2httpd` 等网关转发播放。
- **回看支持**：从 `TimeShiftURL` 提取回看地址，写入 `catchup="default"` 与 `catchup-source`，支持附加参数（如 `Playseek=...`）。
- **EPG**：可将 EPG 节目表地址写入 M3U 头部 `x-tvg-url`（可开关）。
- **模板机制**：基于 `template.m3u` 重建输出；模板文件缺失时只输出警告日志并回退内置模板，不中断采集。
- **安全写入**：生成前严格校验频道数，**0 个频道时不会覆盖旧文件**；输出文件名自动带上当天日期。
- **频道查看**：搜索、分组筛选、按频道地址协议筛选、排序、复制单行地址、导出频道列表。
- **M3U 查看**：直接查看生成的 M3U 文本并一键复制。
- **参数配置**：账号信息、服务端点、生成规则分页编辑；MAC 地址与 STB ID 有格式校验与即时规范化；支持「恢复默认」（只填界面，保存后才落盘）。
- **界面**：深色 / 浅色主题，单文件 exe 免安装。

---

## 使用前提条件（重要）

本工具依赖湖北电信 IPTV 服务，**不是普通宽带环境下就能使用的工具**。开始采集前，请确认以下条件均已满足：

### 一、网络接入条件

- IPTV 网络由**光猫的 IPTV 网口**接入，需用 **IPTV PPPoE 账号**拨号。
- 电脑**不要求**直接接在光猫 IPTV 网口上，只要能访问到该拨号后的网络即可（例如经路由器接入，或通过指向 IPTV 网段的**静态路由**访问）。
- 须通过该 IPTV 内网访问服务端点，**不能**通过一般宽带上网网络访问。普通宽带无法访问内网服务，会导致鉴权失败、采集不到频道。

### 二、服务端点可达条件

运行本工具的电脑必须能访问「参数配置 · 服务端点」中涉及的各类地址：

| 端点 | 说明 |
|---|---|
| 初始请求 | 鉴权第一步访问的入口地址 |
| 登录入口 | 登录页面，用于解析鉴权参数 |
| 令牌服务 | 逐行填写，**任意一个**地址可达即可，失败会自动尝试下一个 |
| 功能页面 | IPTV 功能门户页面 |
| 认证升级 | 认证升级入口 |
| 框架构建 | 频道框架构建页面 |

> 上述网络接入与服务端点的访问问题**需由用户自行解决**（如正确接入 IPTV 网络并完成 PPPoE 拨号、确认所需地址可访问）。本工具不提供网络接入与地址可达性方面的配置或修复。

---

## 下载与运行

1. 前往 [Releases](https://github.com/dahounet/hubeitelecom-iptv-collector-m3u-tool/releases/latest) 下载最新版本的 `hubeitelecom-iptv-collector-m3u-tool-v1.2.28.exe`（附件采用 ASCII 文件名；程序自身名称为「湖北电信IPTV频道采集与生成M3U工具」，下载后可按需重命名，不影响运行）。
2. 将 exe 放到一个空目录中，双击运行（无需安装）。
3. 系统要求：Windows 10 / 11 x64，需要 **Microsoft Edge WebView2 Runtime**（Windows 11 通常自带；Windows 10 如缺失请从微软官网安装 Evergreen Runtime）。
4. 首次运行会在 exe 同目录生成 `config.json`（不含任何账号信息，需要自行填写）。

---

## 快速开始

1. 打开左侧 **参数配置**，按下方「参数配置说明」填写账号信息、服务端点与生成规则。
2. 点击 **保存配置**（界面会校验必填项与 MAC / STB ID 格式）。
3. 进入 **频道采集**，点击 **开始采集**，等待 6 步执行完成；右侧实时输出会显示每一步结果及生成的 M3U 文件名。
4. 进入 **频道查看** 浏览、筛选频道；进入 **M3U 文件** 查看并复制最终结果。
5. 生成的 M3U 文件保存在 exe 所在目录，文件名形如 `iptv-YYYY.MM.DD_updated.m3u`。

---

## 参数配置说明

### 账号信息

| 字段 | 说明 |
|---|---|
| IPTV 账号 | IPTV 宽带账号 |
| IPTV 密码 | IPTV 账号密码（界面明文显示，便于核对） |
| MAC 地址 | 机顶盒 MAC，格式 `XX:XX:XX:XX:XX:XX`（输入时自动转大写、补冒号） |
| STB ID | 机顶盒 STB ID，仅允许大写字母与数字 |
| 机顶盒 IP | 参与 3DES 鉴权串，若不知道可保持默认值 |

### 服务端点

按鉴权顺序排列：初始请求、登录入口、令牌服务、功能页面、认证升级、框架构建。令牌服务一行一个地址。

### 生成规则

| 字段 | 说明 |
|---|---|
| 模板 M3U | 模板文件名，找不到时仅警告并回退内置 `template.m3u` |
| EPG 节目表地址 | 写入 M3U 头部 `x-tvg-url` |
| IPTV 转发服务器 | 如 `rtp2httpd` 网关地址，用于拼接 `/rtp/`、`/rtsp/` 播放地址 |
| FCC 地址 | 如 `IP:端口`，用于组播快速切换 |
| 过滤 IGMP | 每行一个 IP；命中后尝试从 ChannelSDP 取 RTSP 回退 |
| 回看附加参数 | 每行一个参数，写入 M3U 时用 `&` 连接 |
| 输出选项 | 包含 EPG 节目表 / 包含频道分组 / 包含回看地址 / 包含 FCC 地址 |

示例配置见 [`config.example.json`](config.example.json)（账号字段为空，`gateway` 为示例值，请按实际环境修改）。

---

## 鉴权流程（6 步）

| 步骤 | 子项 | 说明 |
|---|---|---|
| 1. 初始请求 | logo / upgrade | 访问初始入口，建立会话 |
| 2. 登录请求 | 解析鉴权参数 | 请求登录页并解析后续鉴权所需参数 |
| 3. 获取令牌 | 多 IP 自动回退 | 调用令牌服务获取用户令牌，多个地址按行回退 |
| 4. 功能鉴权 | funcportalauth | 进入功能页并完成鉴权 |
| 5. 认证升级 | iptvToken | 换取 IPTV 认证令牌 |
| 6. 频道构建 | 写出 M3U | 获取频道列表与 ChannelSDP，按模板生成 M3U |

---

## M3U 生成规则

- **输出文件名**：按当天日期生成（`iptv-YYYY.MM.DD_updated.m3u`），采集日志会明确显示「已生成 M3U 文件…」。
- **0 频道保护**：若解析结果为 0 个频道，直接中止并保留旧文件，不会覆盖。
- **头部**：`#EXTM3U name=... x-tvg-url=...`，勾选「包含 EPG 节目表」时重写 `x-tvg-url`。
- **频道地址**：
  - IGMP（`igmp://IP:Port`）→ `http://<转发服务器>/rtp/<IP>:<Port>?fcc=<FCC 地址>`（勾选包含 FCC 地址时）
  - RTSP / 回看 → `http://<转发服务器>/rtsp/...`
- **回看**：只取 `TimeShiftURL`，写入 `catchup="default"` 与 `catchup-source`，附加参数用 `&` 连接。
- **分组**：`group-title` 可包含多个标签，以英文分号 `;` 分隔（例如 `央视;4K`）；「湖北地市」等仅用于界面查看分类。

---

## 从源码运行

环境要求：Windows 10 / 11 x64、Python 3.14（其他 3.x 版本需自行验证依赖兼容性）。

```bash
py -3.14 -m pip install -r requirements.txt
py -3.14 app.py
```

依赖：`requests`、`pyDes`、`pycryptodome`、`pywebview`、`pythonnet`、`pyinstaller`。

## 打包为单文件 exe

```bash
py -3.14 build.py           # 默认：修订号 +1（v1.2.28 → v1.2.29）
py -3.14 build.py --minor   # 次版本 +1，修订号归零
py -3.14 build.py --major   # 主版本 +1，后两位归零
```

脚本会：自动递增 `config.py` 的 `APP_VERSION` 并同步前端静态版本 → 调用 PyInstaller 打包 → 将 exe 复制到项目根目录。

---

## 目录结构

```
.
├── app.py                # GUI 入口与 pywebview 桥接层
├── core.py               # 6 步鉴权与 M3U 生成内核
├── config.py             # 默认配置与版本号（APP_VERSION 唯一来源）
├── groups.py             # 频道分组与湖北行政区划规则
├── build.py              # 单 exe 打包脚本（自动递增版本）
├── make_icon.py          # 图标生成脚本
├── template.m3u          # 内置 M3U 模板
├── app.ico / app_icon.png
├── requirements.txt
├── config.example.json   # 脱敏配置示例（不含账号）
├── web/
│   ├── index.html        # 界面结构、样式与图标
│   └── app.js            # 界面逻辑与 pywebview 桥接调用
├── CHANGELOG.md          # 版本变更记录
├── RELEASE.md            # 当前版本发布说明与发版流程
├── LICENSE
└── README.md
```

运行时生成（已在 `.gitignore` 中排除）：`config.json`、`log/`、`channel_sdp.txt`、`channel_export.txt`、`channel_update_log.txt`、`frameset_builder.html`、`iptv-*.m3u`。

---

## 版本管理

- 版本号唯一来源：`config.py` 中的 `APP_VERSION`，界面各处均动态读取，不硬编码。
- 每次打包由 `build.py` 自动递增，并同步前端静态占位。
- 历史变更见 [`CHANGELOG.md`](CHANGELOG.md)。

## 隐私与安全

- 仓库**不包含**任何真实 IPTV 账号、密码、MAC、STB ID；`config.json` 仅保存在你本地，已通过 `.gitignore` 排除。
- 运行日志与频道数据（`log/`、`channel_*.txt`、`iptv-*.m3u`）均只写入本地目录，不会被上传。
- 界面中 IPTV 密码以明文显示，便于核对，请在共享电脑或录屏时注意遮挡。

## 免责声明

本项目仅供学习与个人研究使用，请确保你拥有合法的 IPTV 账号与相应的访问权限。使用者应自行遵守当地法律法规及运营商服务条款；因使用本工具产生的一切后果由使用者自行承担。

## 许可证

[MIT](LICENSE) © 2026 dahounet
