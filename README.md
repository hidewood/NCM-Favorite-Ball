# NCM Favorite Ball

<p align="center">
  <img src="assets/floating_cat.png" width="128" alt="NCM Favorite Ball mascot">
</p>

<p align="center">
  <b>一个轻量的 Windows 网易云音乐桌面收藏助手。</b><br>
  网易云运行时自动出现悬浮猫猫，点击即可查看当前歌曲、控制播放并一键收藏到自己的歌单。
</p>

> 当前版本：**v1.2.21**  
> 平台：**Windows 10 / 11**

## 功能

- Apple Music MiniPlayer 风格的紧凑播放面板
- 浅色、深色、湖光三种主题，主题选择会持久保存
- 当前歌曲识别：网易云客户端本地控制通道、窗口标题、Windows 媒体会话逐级回退
- 播放/暂停、上一首、下一首、进度拖动和网易云内部音量调节
- 网易云客户端直接提供的歌曲封面优先显示
- 严格封面匹配：精确歌曲 ID、专辑和完整歌手组合优先；无法唯一确定时显示占位图，不猜测图片
- 封面缓存按精确歌曲 ID 或规范化源 URL 隔离，使用 `_original_v6` 代次
- 搜索并收藏到自己的歌单
- 新建歌单：支持名称、描述和自定义封面；不上传图片时沿用网易云自动封面
- 原始封面下载，保留源文件格式
- 开机联动、单实例启动和本地 API 服务自动恢复
- 自动脱敏/轮转 API 日志，自动清理停用的旧封面缓存和超额缓存

## 快速开始

### 源码模式

在 Windows 上双击：

```text
Start_NCMFavoriteBall.bat
```

首次启动会在项目目录准备便携 Python、Node.js、网易云 API sidecar 及 Python 依赖。以后启动会复用这些内容。

### Windows 便携包

从 GitHub Releases 下载 `NCMFavoriteBall-v<version>-windows-portable.zip`，解压后直接运行：

```text
NCMFavoriteBall.exe
```

请保留整个解压目录。用户配置、加密登录凭据、封面缓存和日志写入 `data/`。

## 当前歌曲与封面

如果网易云客户端本身暴露了本地 Chromium 控制通道，工具可以读取精确歌曲 ID、专辑和客户端封面。推荐使用带以下参数的网易云启动方式：

```text
--remote-debugging-address=127.0.0.1
--remote-debugging-port=9223
```

工具只绑定 localhost，不向局域网或公网开放。普通方式启动网易云时，悬浮球仍会尝试读取窗口标题和 Windows 媒体会话；这些来源可能没有精确 ID，因此封面会在无法可靠确认时保留占位图。

封面来源顺序：

```text
网易云客户端可信封面 URL / 缩略图
        ↓
精确网易云歌曲 ID 的 /song/detail
        ↓
严格的标题 + 完整歌手组合 + 专辑搜索匹配
```

同名、同歌手但属于不同发行版本的候选若使用不同封面，会被判定为歧义，不会错误显示其他版本的图片。第三方图片搜索不会参与封面获取。

## 播放控制

进度条和音量条控制的是网易云客户端内部状态，不会改变 Windows 系统音量。它们依赖精确的本地控制通道；通道不可用或客户端未暴露兼容动作时，控件会自动禁用，不会用鼠标模拟或误控制其他播放器。

## 数据与隐私

```text
data/
├─ config.json                 # 普通设置与主题选择
├─ netease_cookie.dpapi        # Windows DPAPI 加密 Cookie
├─ covers/                     # 封面缓存
├─ downloaded_covers/          # 用户主动下载的原始封面
├─ api.log                     # 本地 API 日志
└─ app_startup.log             # 启动诊断日志
```

Cookie 不以明文保存，复制到其他 Windows 用户或设备后通常需要重新扫码登录。自动维护只处理 `data/covers` 和 API 日志；用户主动下载到 `data/downloaded_covers` 的文件不会被自动删除。

## 诊断与开发

常用脚本：

```text
Diagnose.bat                       基础环境、CDP、登录和日志诊断
Diagnose_CurrentSong.bat           当前歌曲与播放器 Store 诊断
Diagnose_ApiService.bat            本地 API 服务诊断
Enable_AutoStart.bat               开启开机联动
Disable_AutoStart.bat              关闭开机联动
Restart_After_Update.bat            更新后重启悬浮球
Build_Windows_Release.bat           构建 Windows 便携 ZIP
```

运行测试：

```powershell
python -m pip install -r requirements.txt
python -m pip install pytest
python -m pytest -q
```

项目使用 [NeteaseCloudMusicApiEnhanced](https://github.com/NeteaseCloudMusicApiEnhanced/api-enhanced) 提供本地网易云接口。该项目不是网易云音乐官方项目，网易云客户端更新后本地控制通道可能需要适配。

更多版本记录见 [CHANGELOG.md](CHANGELOG.md)。
