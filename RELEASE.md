# 发布说明

## 最新版本：v1.2.28

**发布日期：** 2026-12-29　·　**适用平台：** Windows 10 / 11 x64

### 下载

下载地址：<https://github.com/dahounet/hubeitelecom-iptv-collector-m3u-tool/releases/latest>

| 文件 | 大小 | SHA-256 |
|---|---|---|
| `hubeitelecom-iptv-collector-m3u-tool-v1.2.28.exe` | 15,234,969 字节（约 14.5 MB） | `da416d99301269307415c7da16a6ad831997ab2d36fa23ff153dd843bb9aaf0b` |

> 附件采用 ASCII 文件名（GitHub 上传时会过滤中文文件名）。程序自身的名称为 `湖北电信IPTV频道采集与生成M3U工具.exe`，下载后可按需重命名，不影响运行。

校验方法（PowerShell）：

```powershell
Get-FileHash ".\hubeitelecom-iptv-collector-m3u-tool-v1.2.28.exe" -Algorithm SHA256
```

### 本版更新（v1.2.28，首个公开版本）

- 新增「工具说明」页：包含**使用前提条件**（网络接入条件、服务端点可达条件）与频道生成规则说明。
- 频道查看页：「回看」（有/无徽章）与「回看地址」合并为单列「回看地址」；有回看地址显示完整地址，没有显示 `—`。
- 频道地址列与回看地址列等宽；筛选浮窗标题「地址协议」改为「频道地址协议」。
- 分组筛选浮窗的每个分组按钮复用表格同款彩色标签，颜色与实际分组标签一致。
- 参数配置「IPTV 转发服务器」提示简化为 `rtp2httpd`。
- 其他：左侧导航「方案说明」改为「工具说明」；界面「程序」字样统一为「工具」。

### 首个公开版本包含的主要能力

- 6 步 IPTV 鉴权，实时展示步骤进度与完整日志；令牌服务支持多 IP 回退。
- 频道采集、智能分组与 M3U 生成（模板重建、当天日期文件名、0 频道保护）。
- IGMP / RTSP 地址经转发网关（`rtp2httpd`）中转，支持 FCC 参数与回看（`TimeShiftURL` → `catchup-source`）。
- EPG 节目表地址写入 `x-tvg-url`（可开关）；模板缺失时仅警告并回退内置模板。
- 频道查看（搜索、分组筛选、频道地址协议筛选、排序、复制、导出）与 M3U 文本查看。
- 参数配置分页编辑、必填校验、MAC / STB ID 格式校验、恢复默认（不落盘）、明暗主题。

### 使用前提条件（摘要）

本工具仅在**能访问湖北电信 IPTV 内网**的环境下可用：

- IPTV 网络由光猫的 IPTV 网口接入，需经 IPTV PPPoE 账号拨号；
- 电脑不要求直连光猫 IPTV 网口，只要能访问该拨号后的网络（例如经路由器接入，或通过指向 IPTV 网段的静态路由）；
- **不能**通过一般宽带上网网络访问；须能访问「参数配置 · 服务端点」中涉及的各类地址，令牌服务任意一个地址可达即可。

网络接入与地址可达性问题需由用户自行解决。详见仓库 [README.md](README.md) 与程序内「工具说明」页。

### 升级说明

1. 退出正在运行的旧版本。
2. 将新版 exe 下载到原程序所在目录并替换旧 exe（同目录的 `config.json`、`template.m3u` 保留不变）。
3. 启动新版本，顶栏版本号应显示 `v1.2.28`。

首次使用：将 exe 放到空目录双击运行，在「参数配置」中填写账号信息、服务端点与生成规则并保存，然后到「频道采集」点击「开始采集」。

### 已知限制

- 仅支持 Windows 10 / 11 x64，需要 Microsoft Edge WebView2 Runtime（Windows 11 通常自带）。
- 仅适用于湖北电信 IPTV 鉴权流程；其他省份或运营商的鉴权方式不保证兼容。
- 界面中 IPTV 密码以明文显示（便于核对），请在共享电脑或录屏时注意遮挡。
- 本工具不提供网络接入、账号获取或地址可达性方面的任何配置或修复。

---

# 发布流程（维护者）

每次发布新版本按以下步骤执行：

1. **更新变更记录**：在 `CHANGELOG.md` 顶部新增 `## vX.Y.Z — YYYY-MM-DD` 条目。
2. **打包**（在仓库根目录）：
   ```bash
   py -3.14 build.py          # 修订号 +1
   py -3.14 build.py --minor  # 新功能 / 界面改版
   py -3.14 build.py --major  # 不兼容变更
   ```
   脚本自动递增 `config.py` 的 `APP_VERSION` 并同步 `web/index.html` 静态版本，产物 `湖北电信IPTV频道采集与生成M3U工具.exe` 位于仓库根目录。
3. **自检**：启动新 exe 确认版本号、关键页面与采集流程正常；计算 exe 大小与 SHA-256。
4. **更新本文件**：修改顶部「最新版本」区块（版本、日期、下载表、更新内容、升级说明）。
5. **提交并打标签**：
   ```bash
   git add -A
   git commit -m "chore(release): vX.Y.Z"
   git tag vX.Y.Z
   git push origin main --tags
   ```
6. **创建 GitHub Release**（将本文件顶部「发布说明」部分作为说明文本；GitHub 会过滤附件名中的中文，上传前先复制为 ASCII 文件名）：
   ```bash
   cp "湖北电信IPTV频道采集与生成M3U工具.exe" "hubeitelecom-iptv-collector-m3u-tool-vX.Y.Z.exe"
   gh release create vX.Y.Z "hubeitelecom-iptv-collector-m3u-tool-vX.Y.Z.exe" \
     --title "vX.Y.Z" --notes-file release-notes.md --verify-tag
   rm -f "hubeitelecom-iptv-collector-m3u-tool-vX.Y.Z.exe"
   ```
7. **复核**：在 Releases 页确认 exe 附件可下载、大小与 SHA-256 与本节一致。
