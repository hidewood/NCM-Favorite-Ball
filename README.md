# NCM Favorite Ball

<p align="center">
  <img src="assets/floating_cat.png" width="128" alt="NCM Favorite Ball mascot">
</p>

<p align="center">
  <b>一个轻量的 Windows 网易云音乐桌面收藏助手。</b><br>
  网易云运行时自动出现悬浮猫猫，点击即可查看当前歌曲、切歌并一键收藏到自己的歌单。
</p>

<p align="center">
  <a href="https://github.com/hidewood/NCM-Favorite-Ball/releases/latest"><img src="https://img.shields.io/github/v/release/hidewood/NCM-Favorite-Ball?style=flat-square&label=Release" alt="Latest release"></a>
  <a href="https://github.com/hidewood/NCM-Favorite-Ball/actions/workflows/build-windows.yml"><img src="https://img.shields.io/github/actions/workflow/status/hidewood/NCM-Favorite-Ball/build-windows.yml?style=flat-square&label=Windows%20Build" alt="Windows build"></a>
  <img src="https://img.shields.io/badge/Windows-10%20%7C%2011-0078D4?style=flat-square&logo=windows11&logoColor=white" alt="Windows 10 and 11">
  <img src="https://img.shields.io/badge/Python-3.12+-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python 3.12+">
</p>

<p align="center">
  <a href="https://github.com/hidewood/NCM-Favorite-Ball/releases/latest"><b>下载最新 Windows 便携版</b></a>
  ·
  <a href="CHANGELOG.md">更新日志</a>
  ·
  <a href="https://github.com/hidewood/NCM-Favorite-Ball/issues">反馈问题</a>
</p>

> 当前版本：**v1.2.22**<br>
> 平台：**Windows 10 / 11**<br>
> 状态：个人项目，非网易云音乐官方应用

## 目录

- [项目亮点](#项目亮点)
- [界面与主题](#界面与主题)
- [快速开始](#快速开始)
- [使用流程](#使用流程)
- [歌曲识别与封面策略](#歌曲识别与封面策略)
- [歌单与收藏](#歌单与收藏)
- [缓存、日志与隐私](#缓存日志与隐私)
- [常用脚本](#常用脚本)
- [开发与构建](#开发与构建)
- [常见问题](#常见问题)
- [项目结构](#项目结构)

## 项目亮点

| 能力 | 说明 |
| --- | --- |
| 🐱 桌面悬浮球 | 透明异形猫猫悬浮球，可拖动、左键打开、右键管理 |
| 🎵 当前歌曲 | 优先读取网易云客户端精确状态，并提供窗口标题与 Windows 媒体会话回退 |
| ⏮ 播放控制 | 上一首、播放/暂停、下一首，按钮状态与网易云实际播放状态同步 |
| ⏱ 进度跳转 | 实时显示已播放和总时长，支持点击或拖动进度条 |
| 🔊 内部音量 | 调整网易云客户端内部音量和静音，不改变 Windows 系统音量 |
| 🖼 可靠封面 | 优先使用客户端和精确歌曲 ID；候选有歧义时显示占位图，绝不猜图 |
| ❤️ 一键收藏 | 搜索自己的歌单，点击即可把当前歌曲加入目标歌单 |
| ➕ 新建歌单 | 支持名称、描述和自定义封面；不上传图片时沿用网易云默认封面行为 |
| 🎨 三种主题 | 浅色、深色、湖光主题即时切换，并保存上次选择 |
| ✨ 平滑圆角 | 透明顶层画布配合实体圆角内层，保留抗锯齿并关闭矩形系统阴影 |
| 🧹 自动维护 | 自动轮转并脱敏日志，清理停用缓存并限制封面缓存容量 |
| 🔐 本地隐私 | 登录 Cookie 使用 Windows DPAPI 加密，不以明文写入磁盘 |

## 界面与主题

主面板采用 Apple Music MiniPlayer 风格的信息层级：封面和歌曲信息优先，播放控制居中，低频封面操作收纳在 `···` 菜单中，歌单使用紧凑连续列表。

v1.2.22 将弹窗改为透明顶层画布与实体圆角内层的双层结构，并关闭 Windows 为 `Qt.Popup` 添加的矩形系统投影。圆角外侧透明，边缘保留半透明抗锯齿，不会在网页或浅色窗口上露出直角区域。

| 主题 | 视觉方向 | 适用场景 |
| --- | --- | --- |
| 浅色 | 明亮白色表面、清晰深色文字 | 日间与高亮度环境 |
| 深色 | 深灰背景、低眩光控件 | 夜间与暗色桌面 |
| 湖光 | 低饱和蓝灰表面、湖蓝强调色 | 喜欢柔和冷色调的用户 |

主题按钮位于面板右上角，选择会立即生效并写入本地配置。错误状态仍使用语义红色，不会与湖光主题的蓝色强调混淆。

## 快速开始

### 方式一：Windows 便携版（推荐）

1. 打开 [Releases](https://github.com/hidewood/NCM-Favorite-Ball/releases/latest)。
2. 下载当前版本的 `NCMFavoriteBall-v1.2.22-windows-portable.zip`。
3. 解压到一个固定目录。
4. 运行 `NCMFavoriteBall.exe`。

便携版已经包含 GUI、本地 API sidecar 和 Node 运行时，不要求系统预装 Python、Node.js 或 Git。请保留整个解压目录，不要只复制 EXE；程序更新或迁移前建议先备份 `data/`。

### 方式二：源码便携模式

下载源码并解压，在 Windows 上双击：

```text
Start_NCMFavoriteBall.bat
```

第一次启动会在项目目录自动准备：

- 便携 Python 3.12
- Python GUI、网络和 Windows 媒体依赖
- 便携 Node.js 22
- NeteaseCloudMusicApiEnhanced sidecar
- 本地 API 的 Node 依赖

准备完成后会复用本地环境，不要求系统预先安装 Git 或 Node.js。首次准备需要联网下载运行环境和依赖，并会生成被 Git 忽略的 `.runtime/`、`.cache/` 与 `vendor/` 目录。

## 使用流程

```text
启动网易云音乐
      ↓
悬浮猫猫自动出现
      ↓
点击悬浮球打开 MiniPlayer
      ↓
查看歌曲 / 封面 / 进度 / 音量
      ↓
扫码登录网易云（首次收藏时）
      ↓
选择已有歌单，或新建歌单
      ↓
一键收藏当前歌曲
```

悬浮球右下角的状态点表示歌曲识别能力：

- 🟢 绿色：网易云精确歌曲识别与控制通道正常。
- 🟠 橙色：网易云正在运行，但精确通道未开启；部分信息和控制会降级。

右键点击悬浮球可以扫码登录、开关自动精确识别、开关 Windows 登录联动，以及手动重启网易云并启用精确识别。启用登录联动后，工具会静默等待网易云启动，不会在开机时强制打开网易云。

## 歌曲识别与封面策略

### 当前歌曲识别

工具按可靠程度依次尝试：

```text
网易云客户端本地 Chromium 控制通道（精确 ID / 专辑 / 播放状态）
        ↓
网易云窗口标题
        ↓
网易云对应的 Windows 媒体会话
```

要启用最完整的识别、进度跳转和内部音量控制，网易云需要通过本地参数启动：

```text
--remote-debugging-address=127.0.0.1
--remote-debugging-port=9223
```

该控制通道仅绑定 `127.0.0.1`，不会向局域网或公网开放。普通方式启动网易云时，基础识别与收藏仍会尽量工作，但精确控制可能被禁用。

如果不想每次分别启动两个程序，可以先正常运行一次源码版，再执行 `Create_Integrated_CloudMusic_Shortcut.bat`。桌面上的“网易云音乐 + 收藏球”快捷方式会在网易云尚未运行时直接以精确识别参数启动客户端，同时启动收藏球，避免可见的关闭再打开过程。

### 封面来源

```text
网易云客户端可信封面 URL / 媒体会话缩略图
        ↓
精确 netease_id 对应的 /song/detail 封面
        ↓
严格的标题 + 完整歌手组合 + 已知专辑匹配
        ↓
仍无法唯一确定：显示音乐占位图
```

封面策略遵循“宁可没有，也不显示错图”：

- 不使用第三方图片搜索。
- 同名同歌手但不同发行版本若使用不同封面，会判定为歧义。
- 多个候选只有在指向同一封面时才允许显示。
- 有专辑信息时，只接受完整歌手组合和专辑同时匹配的候选。
- 封面缓存按精确歌曲 ID 或规范化源 URL 隔离，不同发行版本不会共用错误缓存。
- “下载原始封面”使用同一套严格解析规则，不会保存猜测图片。

## 歌单与收藏

扫码登录只用于读取账号信息、管理自己的歌单和执行收藏。二维码状态会在界面中显示：等待扫码、等待手机确认、登录成功或失败。

歌单列表支持关键词过滤，并优先显示最近使用的歌单。点击目标歌单即可收藏当前歌曲；当客户端提供的歌曲 ID 不可直接使用时，收藏流程会通过独立的歌曲匹配逻辑尝试校正，不会影响严格封面规则。

新建歌单支持：

- 歌单名称
- 可选描述
- 可选自定义封面
- 不上传图片时保留网易云原生自动封面行为

自定义图片会在本地进行方向校正、居中方形裁剪和 JPEG 转换后上传。若歌单已经创建，但描述或封面更新失败，界面会明确报告部分成功，不会隐藏已经创建的歌单。

## 缓存、日志与隐私

所有用户数据默认保存在程序目录的 `data/` 中：

```text
data/
├─ config.json                 # 普通设置、主题和识别选项
├─ netease_cookie.dpapi        # Windows DPAPI 加密登录 Cookie
├─ covers/                     # 自动管理的封面缓存
├─ downloaded_covers/          # 用户主动下载的原始封面
├─ api.log                     # 本地 API 日志
└─ app_startup.log             # GUI 启动诊断日志
```

自动维护规则：

- 历史 API 日志中的 Cookie 查询值会自动脱敏。
- `api.log` 超过 5 MB 后自动轮转，最多保留 2 份旧日志。
- 已停用的 `_original_v5` 封面缓存会自动删除。
- `_original_v6` 缓存最多保留 160 张或 128 MB，超出后删除最旧文件。
- `downloaded_covers/` 中用户主动保存的封面不会自动删除。

DPAPI 加密内容通常只能由原 Windows 用户在原设备环境中解密。将程序复制到另一台电脑或另一个 Windows 用户后，需要重新扫码登录。

## 常用脚本

| 文件 | 用途 |
| --- | --- |
| `Start_NCMFavoriteBall.bat` | 源码模式启动与首次环境准备 |
| `Restart_After_Update.bat` | 更新文件后重启悬浮球 |
| `Enable_AutoStart.bat` | 开启 Windows 登录后的网易云监听 |
| `Disable_AutoStart.bat` | 关闭开机联动 |
| `Diagnose.bat` | 基础环境、网易云进程、控制通道和登录状态诊断 |
| `Diagnose_CurrentSong.bat` | 当前歌曲和网易云播放器 Store 诊断 |
| `Diagnose_ApiService.bat` | 本地收藏 API 服务诊断 |
| `Diagnose_WindowTitle.bat` | 网易云窗口标题回退识别诊断 |
| `Create_Integrated_CloudMusic_Shortcut.bat` | 创建“网易云音乐 + 收藏球”桌面快捷方式 |
| `Build_Windows_Release.bat` | 构建 Windows 便携 ZIP |

## 开发与构建

### 环境要求

- Windows 10 / 11
- Python 3.12 或更新版本

安装依赖并运行测试：

```powershell
python -m pip install -r requirements.txt
python -m pip install pytest
python -m pytest -q
```

当前 v1.2.22 测试套件包含 57 项测试，覆盖封面解析、歌曲匹配、圆角弹窗结构、歌单创建、播放器控制、媒体会话和运行时维护。

本地构建：

```text
Build_Windows_Release.bat
```

构建产物：

```text
release/NCMFavoriteBall-<version>-win-x64.zip
```

仓库也提供 `Build Windows Portable` GitHub Actions 工作流，可手动触发；推送 `v*` 标签时同样会运行测试并构建 Windows 包。

## 常见问题

<details>
<summary><b>为什么有些歌曲只显示占位图？</b></summary>

通常是当前识别来源没有提供精确歌曲 ID，或网易云搜索返回了同名同歌手的多个发行版本。为了避免显示错误封面，工具在不能唯一确认时会保留占位图。开启绿色的精确识别通道通常能显著改善这种情况。
</details>

<details>
<summary><b>为什么进度条或音量条不可用？</b></summary>

这两个功能控制网易云客户端内部播放器，需要绿色的精确识别通道，并要求当前客户端版本暴露兼容控制动作。不可用时控件会自动禁用，不会退回为系统音量或鼠标模拟。
</details>

<details>
<summary><b>音量调节会改变系统音量吗？</b></summary>

不会。它只调整网易云内部音量，不影响 Windows 主音量和其他应用。
</details>

<details>
<summary><b>不上传歌单图片时会怎样？</b></summary>

工具不会发送封面覆盖请求，会保留网易云客户端的默认行为，由网易云根据歌单内容自动生成封面。
</details>

<details>
<summary><b>移动程序目录后需要做什么？</b></summary>

普通便携使用不需要额外操作。如果启用了开机联动，请先关闭再重新开启，使 Windows 启动项中的路径更新。
</details>

<details>
<summary><b>如何提交故障信息？</b></summary>

先运行 `Diagnose.bat` 或对应的专项诊断脚本，然后在 [Issues](https://github.com/hidewood/NCM-Favorite-Ball/issues) 中说明网易云版本、复现步骤和界面错误信息。分享日志前请再次确认其中不含你不希望公开的数据。
</details>

## 项目结构

```text
NCM-Favorite-Ball/
├─ app/
│  ├─ ui.py                    # 悬浮球、MiniPlayer、主题和歌单 UI
│  ├─ cloudmusic_control.py    # 网易云客户端精确识别与内部控制
│  ├─ media_session.py         # Windows 媒体会话回退
│  ├─ cover_service.py         # 严格封面解析、下载与缓存
│  ├─ netease_api.py           # 登录、歌单与收藏接口
│  ├─ runtime_manager.py       # 本地 sidecar、日志和缓存维护
│  └─ ...
├─ assets/                     # 猫猫素材与应用图标
├─ scripts/                    # 启动、诊断和 Release 构建脚本
├─ tests/                      # 自动化测试
├─ vendor/api-enhanced/        # 源码模式首次启动时下载的本地 API（Git 中排除）
├─ data/                       # 用户数据，Git 中排除
├─ launcher.py
├─ startup_watcher.py
└─ Start_NCMFavoriteBall.bat
```

## 第三方项目与说明

扫码登录、歌单读取和收藏功能使用 [NeteaseCloudMusicApiEnhanced / api-enhanced](https://github.com/NeteaseCloudMusicApiEnhanced/api-enhanced)。第三方许可说明见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。Windows Release 会同时包含相应的第三方许可证文件。

- 本项目不是网易云音乐官方项目。
- 网易云客户端内部控制通道属于兼容方案，客户端升级后可能需要跟随适配。
- 当前仓库尚未选择项目自身的开源许可证；第三方依赖仍遵循各自许可证。

## 更新记录

完整版本历史见 [CHANGELOG.md](CHANGELOG.md)，早期开发记录见 [docs/development-history.md](docs/development-history.md)。

---

<p align="center">
  如果这个小工具对你有帮助，欢迎提交 Issue、改进建议或 Pull Request。
</p>
