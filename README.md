# NCM Favorite Ball

<p align="center">
  <img src="assets/floating_cat.png" width="128" alt="NCM Favorite Ball mascot">
</p>

<p align="center">
  <b>一个轻量的 Windows 网易云音乐桌面收藏助手。</b><br>
  网易云运行时自动出现悬浮猫猫，点击即可查看当前歌曲、切歌并一键收藏到自己的歌单。
</p>

> 当前版本：**v1.2.1**  
> 平台：**Windows 10 / 11**

## ✨ 功能

- 🐱 **透明异形悬浮猫猫**：网易云启动后自动出现，可拖动、左键打开、右键菜单。
- 🎵 **当前歌曲识别**：优先使用窗口标题，必要时回退到 Windows 媒体会话；支持可选 CDP 精确识别。
- 🖼️ **高清封面**：异步加载、内存缓存、磁盘缓存、高 DPI 渲染。
- ❤️ **一键收藏**：扫码登录网易云后，将当前歌曲加入自己创建的歌单。
- 🔎 **歌单搜索**：支持最近使用歌单优先显示，收藏后保持原滚动位置。
- ⏮️ **播放器控制**：上一首 / 播放暂停 / 下一首。
- 🚀 **开机联动**：Windows 登录后静默等待网易云，网易云启动时自动出现悬浮球。
- 🔐 **本地隐私**：网易云 Cookie 使用 Windows DPAPI 加密保存，不以明文存储。

## 📸 界面说明

主面板包含：

```text
当前歌曲封面 + 歌名 / 歌手 + 播放控制
                ↓
             搜索歌单
                ↓
        自建歌单列表 / 最近使用
                ↓
           点击歌单即可收藏
```

悬浮图标素材位于：

```text
assets/floating_cat.png
```

## 🚀 快速开始

### 方式一：直接使用源码便携模式

下载源码并解压，在 Windows 上双击：

```text
Start_NCMFavoriteBall.bat
```

第一次运行会自动在项目目录准备：

- Portable Python
- Portable Node.js
- `api-enhanced`
- Python 依赖

准备完成后，以后再次启动会直接复用这些本地环境。

> `.runtime/`、`.cache/`、`vendor/` 均为运行时生成目录，不需要提交到 Git。

### 方式二：使用 GitHub Actions 生成 Windows 便携包

仓库已经包含：

```text
.github/workflows/build-windows.yml
```

进入 GitHub 仓库：

```text
Actions
→ Build Windows Portable
→ Run workflow
```

构建完成后，从 Artifacts 下载 Windows 便携 ZIP。

也可以通过推送 `v*` tag 触发构建。

## 🧰 本地构建 Windows Release

在 Windows 上安装 Python 3.12 后运行：

```text
Build_Windows_Release.bat
```

脚本会使用 PyInstaller 构建 `onedir` Windows GUI 程序，并准备便携 Node.js 与 `api-enhanced` sidecar。

构建产物：

```text
release/
└─ NCMFavoriteBall-<version>-win-x64.zip
```

解压后的使用入口：

```text
NCMFavoriteBall.exe
```

## 📂 项目结构

```text
NCMFavoriteBall/
├─ app/                         # Python 主程序
│  ├─ ui.py                    # UI / 悬浮球 / 主面板
│  ├─ media_session.py         # 当前歌曲识别与媒体控制
│  ├─ netease_api.py           # 网易云本地 API 封装
│  ├─ cover_service.py         # 封面加载与缓存
│  ├─ autostart.py             # Windows 开机联动
│  └─ ...
├─ assets/
│  ├─ floating_cat.png         # 悬浮猫猫
│  └─ app_icon.ico             # Windows EXE 图标
├─ scripts/
│  ├─ bootstrap.ps1            # 首次运行环境准备
│  ├─ build_release.ps1        # Windows Release 构建
│  └─ ...
├─ tests/
├─ .github/workflows/
│  └─ build-windows.yml
├─ data/                       # 用户本地数据（Git 中保持为空）
├─ launcher.py
├─ startup_watcher.py
├─ Start_NCMFavoriteBall.bat
├─ Build_Windows_Release.bat
├─ requirements.txt
└─ README.md
```

## 🔐 数据与隐私

运行时数据保存在项目目录下的 `data/`：

```text
data/
├─ config.json                 # 普通设置
├─ netease_cookie.dpapi        # DPAPI 加密 Cookie
├─ covers/                     # 封面缓存
├─ api.log                     # 本地 API 日志
└─ app_startup.log             # 启动日志
```

这些文件已通过 `.gitignore` 排除，不应上传到 GitHub。

`netease_cookie.dpapi` 由 Windows DPAPI 加密，通常只能由原 Windows 用户在原设备环境中解密。因此复制程序到另一台电脑后，需要重新扫码登录。

## 🧪 测试

安装 Python 依赖后：

```powershell
python -m pip install -r requirements.txt
python -m pip install pytest
python -m pytest -q
```

## 🛠️ 常用脚本

```text
Start_NCMFavoriteBall.bat      启动程序 / 首次准备运行环境
Restart_After_Update.bat       更新文件后重启收藏工具
Enable_AutoStart.bat           开启 Windows 开机联动
Disable_AutoStart.bat          关闭 Windows 开机联动
Diagnose.bat                   基础诊断
Diagnose_WindowTitle.bat       当前歌曲窗口标题诊断
Diagnose_CurrentSong.bat       CDP / Store 高级诊断
Build_Windows_Release.bat      构建 Windows Release
```

## 📦 第三方依赖

本项目的扫码登录、歌单读取和收藏功能使用：

```text
NeteaseCloudMusicApiEnhanced / api-enhanced
```

第三方说明见：

```text
THIRD_PARTY_NOTICES.md
```

Windows Release 构建脚本会将上游许可证复制到发行包的：

```text
THIRD_PARTY_LICENSES/
```

## ⚠️ 说明

- 本项目不是网易云音乐官方项目。
- 网易云客户端更新后，当前歌曲识别或内部接口可能发生变化。
- 本工具仅作为个人桌面效率工具使用。

## 📜 License

当前仓库**尚未选择项目自身的开源许可证**。

如果准备公开发布，建议在确认代码与图片素材授权后添加 `LICENSE`。如果希望允许他人自由使用、修改与分发，可以考虑 MIT License。

---

如果你觉得这个小工具有用，欢迎提交 Issue / Pull Request。
