# NCM Favorite Ball 1.0

Windows 下的网易云音乐“收藏悬浮球”。

目标交互：

```text
双击 Start_NCMFavoriteBall.bat
        ↓
首次自动下载全部依赖
        ↓
自动启动网易云（若能找到安装位置）
        ↓
网易云运行时显示悬浮球
        ↓
点击悬浮球
        ↓
显示当前歌曲 + 自建歌单
        ↓
点击歌单
        ↓
收藏成功
```

## 现在只需要一个启动入口

正常使用只双击：

```text
Start_NCMFavoriteBall.bat
```

第一次会自动准备：

- 便携 Python 3.12（项目内 `.runtime/python`）
- Python GUI/网络依赖
- 便携 Node.js 22（项目内 `.runtime/node`）
- 项目内 pnpm
- `NeteaseCloudMusicApiEnhanced`
- API Node 依赖

不需要你手动执行 `setup.ps1`、`start_ncm_api.ps1`，也不要求系统提前安装 Git。

以后再次双击时会复用已下载内容，启动速度会快很多。

## 数据位置

项目采用便携式目录：

```text
NCMFavoriteBall_1.0\
├─ .runtime\              # Python / Node / pnpm
├─ .cache\                # 下载与 pnpm 缓存
├─ vendor\api-enhanced\   # 网易云 API
├─ data\
│  ├─ config.json
│  ├─ netease_cookie.dpapi
│  └─ api.log
├─ app\
└─ Start_NCMFavoriteBall.bat
```

普通配置不会写入 `%APPDATA%`。

网易云登录 Cookie 使用 Windows DPAPI 加密后保存到：

```text
data\netease_cookie.dpapi
```

它不是明文 Cookie。把目录复制到另一台电脑/另一 Windows 用户后，通常需要重新扫码。

## 当前歌曲识别

1. 优先使用网易云 Windows 客户端本地 Chromium 控制通道（`127.0.0.1:9223`）。
2. 失败时再尝试 Windows 系统媒体会话。

为了让第一种方式可用，网易云要以如下本地参数启动：

```text
--remote-debugging-address=127.0.0.1
--remote-debugging-port=9223
```

本工具只绑定 localhost，不对局域网或公网开放。

如果你已经普通方式打开了网易云，悬浮球会出现橙色状态点。点击后会显示：

```text
重启并启用识别
```

点击它并确认后，工具会重启网易云；以后从本工具启动时会自动带上识别参数。

## 扫码登录

扫码登录只用于“读取自己的歌单 + 把歌曲加入歌单”。

二维码流程会保持同一个 HTTP Session 并持续轮询：

```text
801 等待扫码
802 已扫码，等待手机确认
803 登录成功
```

登录成功后 Cookie 使用 DPAPI 加密保存在项目目录。

## UI

点击悬浮球后会显示一个紧凑面板：

- 当前歌曲卡片
- 当前歌手 / 专辑
- 重新读取
- 搜索歌单
- 最近使用歌单优先
- 一键收藏
- 收藏成功后自动收起

悬浮球右下角的小点：

- 绿色：网易云歌曲识别通道正常
- 橙色：网易云正在运行，但精确歌曲识别通道未开启

## 故障诊断

双击：

```text
Diagnose.bat
```

它会输出：

- 网易云安装路径
- 网易云是否运行
- 9223 控制通道状态
- 是否已保存登录凭据
- 当前歌曲读取结果
- API 最近日志

## 重要说明

收藏功能依赖第三方开源项目 `NeteaseCloudMusicApiEnhanced`，不是网易云官方公共 API。
网易云客户端内部控制通道也属于针对当前 Windows 客户端行为的兼容方案，网易云未来更新客户端后可能需要跟随调整。


## 1.0.2 启动修复

1.0/1.0.1 的便携 Python `_pth` 漏掉了项目根目录。Python Embeddable
Distribution 会以 `python.exe` 所在目录解析 `_pth`，不是以当前工作目录解析，
因此 GUI 可能在“依赖已就绪”后静默退出。

1.0.2 会自动修复现有环境中的：

```text
.runtime\python\python312._pth
```

加入：

```text
..\..
```

并通过根目录 `launcher.py` 启动应用。

如果 Python GUI 启动失败，traceback 会保存到：

```text
data\app_startup.log
```

所以不需要删除 `.runtime` 或重新下载环境。


## 1.0.3：GUI 启动握手与单实例

1.0.2 仍通过“启动后的 pythonw 进程是否快速退出”推断 GUI 是否正常。
这在 Windows 上并不足够可靠。

1.0.3 改为显式握手：

```text
Start_NCMFavoriteBall.bat
        ↓
启动 launcher.py
        ↓
Qt 真正进入事件循环
        ↓
写入 data\app.ready
        ↓
bootstrap 收到 app.ready
        ↓
判定 GUI 启动成功
```

程序退出时会删除 `data\app.ready`。

同时使用 Windows Named Mutex 防止重复启动多个悬浮球。
如果已经有一个实例运行，再次双击启动器只会复用现有实例。


## 1.0.4：当前歌曲识别连接修复

如果 UI 出现：

```text
<urlopen error timed out>
```

1.0.4 会从两层处理：

1. 对 `127.0.0.1` 的 Chromium DevTools HTTP/WebSocket 请求显式绕过系统代理/VPN；
2. 如果保存的 CDP 端口被别的程序占用，自动从 `9223-9255` 中选择空闲端口并写回 `data/config.json`。

同时，歌曲详情 HTTPS 请求只用于补全标题/歌手，不再因为外部网络请求超时而让“当前歌曲识别”整体失败。

`Diagnose.bat` 现在会输出：

```text
cdp = {
  'port': ...,
  'tcp_open': ...,
  'cdp_ready': ...,
  'target_url': ...,
  'error': ...
}
```


## 1.0.5：修复残留 `app.ready` 导致的假启动/闪退

旧版 `data/app.ready` 只表示“曾经启动成功过”。如果程序被强制结束，
这个文件可能残留，下一次启动器会误认为 GUI 仍在运行。

1.0.5 的 `app.ready` 改为 JSON：

```json
{
  "pid": 12345,
  "python": "...pythonw.exe",
  "started_at": 1234567890
}
```

启动器会同时验证：

1. ready 文件存在；
2. PID 当前仍存在；
3. PID 对应进程是 `pythonw`。

任何一项失败都会自动删除残留的 `data/app.ready` 并正常重新启动。


## 1.0.6：修复网易云自动重启没有可靠带上识别参数

实机验证表明，网易云 `3.1.38.205386` 可以正常接受：

```text
--remote-debugging-address=127.0.0.1
--remote-debugging-port=9224
```

并建立本地监听。因此问题位于工具自身的自动启动链路。

1.0.6：

- 所有后台 `FunctionWorker` 都保留强引用直到执行结束；
- 工具启动时若网易云已运行但 CDP 未开启，会自动完整退出并带参数重启；
- 强制结束后继续等待所有 CloudMusic 进程真正清空；
- 新进程创建后增加稳定等待，再验证 CDP 端口真正可用；
- 自动重启失败时附带检测到的主进程命令行，方便定位。

正常使用仍然只需要：

```text
Start_NCMFavoriteBall.bat
```


## 1.0.7：适配网易云 3.1.38 的动态播放器 Store 查找

原始参考实现把播放器状态写死为：

```text
webpack require module 12 -> export a -> getStore()
```

这在其测试版本 `3.1.24.204791` 可用，但模块数字 ID 属于打包产物，
客户端升级后不应视为稳定接口。

1.0.7 改为：

```text
捕获 webpack require
  ↓
先尝试旧 module 12
  ↓
扫描 require.c 中已加载模块
  ↓
查找具有 getStore() 的导出
  ↓
验证返回对象是否包含 playing 状态
  ↓
读取 playing.curPlaying
```

因此可以容忍模块 ID 和导出键发生变化。

另外，内部读取错误现在始终显示在悬浮球面板里。

若仍无法识别，可双击：

```text
Diagnose_CurrentSong.bat
```

它只检查 CDP 和播放器 Store，不涉及扫码登录或收藏 API。


## 1.0.8：收藏可靠性修复

已确认当前歌曲识别能够在网易云 `3.1.38.205386` 上工作。

本版本解决两个收藏阶段错误：

### “歌曲不存在”

不再无条件把客户端 `curPlaying.resourceId` 当作网易云歌曲 ID。

现在流程为：

```text
curPlaying.resourceId
    ↓
/song/detail 验证
    ├─ 有效 → 直接收藏
    └─ 无效 → 用“歌曲名 + 歌手”执行 cloudsearch
                  ↓
              相似度匹配
                  ↓
              得到标准歌曲 ID
```

### “无权操作歌单”

歌单列表改为使用 Enhanced API 专门的：

```text
/user/playlist/create
```

只展示当前账号创建的歌单，而不是从普通 `/user/playlist` 中自行猜测。

执行收藏前还会再次通过 `/playlist/detail` 检查歌单 owner。


## 1.0.9：修复 1.0.8 API 类缩进错误 + 歌单兼容加载

1.0.8 自动生成补丁时，`playlists()`、`_song_exists()`、
`add_to_playlist()` 等函数错误地掉出了 `NeteaseApi` 类作用域。

1.0.9 不再局部拼接这些函数，而是完整重写 `NeteaseApi` 类，并做结构检查。

歌单加载使用：

```text
/user/playlist/create
    ↓ 失败/空/包装结构不兼容
/user/playlist
    ↓
creator.userId / userId == 当前登录 uid
```

收藏前仍通过 `/playlist/detail` 二次确认歌单 owner。

当前歌曲 ID 同样先通过 `/song/detail` 验证；若添加时仍提示歌曲不存在，
会自动再用“歌曲名 + 歌手”搜索标准歌曲 ID 并重试一次。


## 1.0.10：修复“点击歌单没有反应”

网易云歌单 ID 可能超过 32 位有符号整数范围。

旧版 UI 使用：

```python
playlist_selected = Signal(int, str)
```

PySide/Qt 的 `int` 对应 32 位整数。较大的网易云歌单 ID 在发射信号时可能
发生溢出，导致点击回调在 GUI 线程中止；由于程序使用 `pythonw.exe`，
用户侧表现为“点击歌单完全没有反应”。

1.0.10 改为：

```python
playlist_selected = Signal(object, str)
```

以 Python `int` 原样传递 64 位歌单 ID，并在 Controller 边界显式执行
`int()` 校验。

此外，按钮点击后会立即显示：

```text
准备收藏到「歌单名」…
```

随后进入：

```text
正在收藏到「歌单名」…
```

因此可以明确区分“按钮没有触发”和“网络收藏正在执行”。


## 1.1.0：居中大面板、歌曲封面与开机联动

### 居中大面板

点击悬浮球后，歌单选择器会显示在悬浮球所在显示器的可用桌面区域中央。

窗口会根据屏幕大小自适应，典型 1080p 屏幕约为：

```text
620 × 740
```

歌单滚动区改为主要内容区，可以一次看到更多歌单；搜索框始终位于列表上方。

### 歌曲封面

封面来源按优先级：

```text
网易云客户端当前 Track 的 album.picUrl
    ↓ 没有
本地 api-enhanced /song/detail
    ↓
下载并缓存到 data/covers/
```

封面获取失败不会影响歌曲识别和收藏，会继续显示红色音乐占位图。

### 开机联动

右键悬浮球可以切换：

```text
开启：开机后自动等待网易云
```

开启后会向当前 Windows 用户的 Run 启动项注册一个隐藏 watcher。

下次登录 Windows：

```text
startup_watcher.py 静默运行
    ↓
等待 cloudmusic.exe
    ↓
你用原来的网易云快捷方式打开网易云
    ↓
自动启动 NCM Favorite Ball
    ↓
watcher 自己退出
```

不会因为登录 Windows 就主动打开网易云。

也可以直接使用：

```text
Enable_AutoStart.bat
Disable_AutoStart.bat
```

如果移动了整个工具目录，请重新关闭并开启一次开机联动，使注册表中的路径更新。


## 1.1.2：修复开机联动导致网易云被自动关闭

旧版流程在“普通快捷方式启动网易云”后，会由 startup watcher 启动收藏球，
随后收藏球为了补上 CDP 参数自动终止并重启 CloudMusic，因此视觉上像网易云
打开几秒后突然闪退。

1.1.2 的开机 watcher 进入**安全模式**：

```text
Windows 登录
  ↓
watcher 静默等待
  ↓
你正常打开网易云
  ↓
启动收藏球
  ↓
绝不自动终止/重启已经运行的网易云
```

如果普通快捷方式启动的网易云没有 CDP，悬浮球仍会出现，但精确歌曲识别可能
需要你手动选择“重启网易云并启用歌曲识别”。

### 推荐：集成快捷方式

为了同时做到“一次点击 + 不闪退 + 精确歌曲识别”，运行：

```text
Create_Integrated_CloudMusic_Shortcut.bat
```

桌面会创建：

```text
网易云音乐 + 收藏球
```

这个快捷方式会在 CloudMusic **第一次启动时就带上识别参数**，然后启动收藏球，
因此不会经历先普通启动、再被工具关闭重开的过程。

建议以后把这个快捷方式固定到任务栏/开始菜单，作为主要网易云入口。


## 1.1.3：Watcher First

推荐使用方式恢复为：

```text
Windows 登录
  ↓
startup watcher 静默等待
  ↓
你照常使用原来的网易云快捷方式
  ↓
检测到 cloudmusic.exe
  ↓
悬浮球自动出现
```

程序不会为了获取 CDP 自动关闭或重启已经打开的网易云。

当前歌曲读取顺序：

```text
已有 CDP（若恰好存在）
  ↓
网易云窗口标题（歌曲 - 歌手）
  ↓
Windows GSMTC
```

窗口标题模式无需特殊启动参数。收藏时仍使用歌曲名和歌手搜索标准网易云
歌曲 ID，因此可以继续正常收藏；封面也会用该搜索结果自动获取。

原“网易云音乐 + 收藏球”集成快捷方式模式已弃用。


## 1.1.4：歌曲读取速度与高清封面

### 打开面板更快

1.1.3 的普通启动路径虽然最终会读取网易云窗口标题，但仍然会先尝试 CDP。
普通快捷方式没有 CDP 时，这一步可能产生无意义的本地超时。

1.1.4 改为：

```text
检查 922x TCP 端口（约几十毫秒上限）
    ├─ 没监听 → 立即读取网易云窗口标题
    └─ 有监听 → 才进入 CDP 精确读取
```

封面始终在歌曲文字显示后异步加载，不参与“当前歌曲”首屏等待。

### 封面更清晰

旧版本可能同时受到两种模糊来源影响：

1. 网易云客户端 Track 中的 picUrl 可能已经是缩略图；
2. Qt 在 Windows 125% / 150% / 200% DPI 下，把固定 86×86 物理像素再次
   放大到高 DPI 显示区域。

现在：

```text
/song/detail 原始专辑图
  ↓
NetEase CDN 显式请求 512×512
  ↓
data/covers/*_hq512.img 新缓存
  ↓
按 devicePixelRatioF() 以实际设备像素渲染
```

因此不会复用旧的低清缓存，同时在高 DPI 屏幕上也不会因为二次放大而发糊。

封面请求失败依旧只显示占位图，不影响收藏。


## 1.1.5：封面预加载 + 猫猫悬浮图标

### 封面进一步提速

窗口标题模式以前通常是：

```text
cloudsearch
  ↓
song/detail
  ↓
下载封面
```

现在直接复用 cloudsearch 最佳匹配中的 `al.picUrl / album.picUrl`：

```text
cloudsearch
  ↓
直接下载 320px 封面
```

并加入：

- 持久 `requests.Session`；
- 最近 24 张封面的内存 LRU；
- `data/covers` 磁盘缓存；
- 空闲时预读取当前歌曲并预加载封面。

因此歌曲播放一两秒后再点击悬浮球时，通常可以直接显示歌曲与封面。

### 猫猫悬浮球

用户提供的图片被处理为：

```text
assets/floating_cat.png
```

保持原悬浮球 `58×58` 大小。为了小尺寸辨识度，保留猫脸和耳机主体，
去除白色背景；拖动、左键打开、右键菜单和状态点全部保留。


## 1.1.6：使用用户提供的透明猫猫图标

本版本不再使用自动抠图素材。

直接采用用户提供的透明 PNG，并进行：

```text
透明边界紧裁
  ↓
少量透明留白
  ↓
整理为 512×512 正方形素材
  ↓
作为 58×58 悬浮球绘制
```

文件：

```text
assets/floating_cat.png
```

保留完整的猫、耳机、麦克风、鼠标和笔记本轮廓。

悬浮球逻辑不变：

- 左键打开收藏面板
- 可拖动
- 右键菜单
- 绿色 / 橙色状态点
- 原 58×58 尺寸


## 1.1.7：累计猫猫悬浮球修复

### 为什么 1.1.6 覆盖后图标可能不变

1.1.6 的小补丁假设 UI 已经升级到 1.1.5。若从 1.1.4 直接覆盖，
只有 `assets/floating_cat.png` 会更新，而旧版 `app/ui.py` 仍会继续绘制
红色音乐圆球。

1.1.7 的补丁改为累计补丁，直接包含：

```text
assets/floating_cat.png
app/ui.py
app/netease_api.py
app/cover_service.py
```

因此从 1.1.4 / 1.1.5 / 1.1.6 任意一个版本覆盖都可以。

### 58px 图标重新设计

完整猫猫人物在 58×58 中细节过多。新悬浮图标只保留：

```text
猫脸 + 耳机 + 麦克风
```

并放大主体占比，仍维持原来的 58×58 窗口尺寸。

### 更新后重启

覆盖文件后可以直接双击：

```text
Restart_After_Update.bat
```

它只会结束当前目录的 NCM Favorite Ball Python 进程，
清理旧的 `data/app.ready`，然后重新启动工具。

这样可以避免旧进程继续显示旧图标。


## 1.1.8：完整猫猫 + 非圆形 + 72×72

本版本按新的视觉方向调整悬浮球：

```text
完整猫猫图（含笔记本/鼠标）
+ 透明背景
+ 非圆形显示
+ 72×72 尺寸
```

### 变化

1. **不再裁成只剩猫脸**
   - 保留完整人物轮廓。

2. **不要求圆形**
   - 直接以 PNG 透明轮廓显示。

3. **尺寸从 58×58 提升到 72×72**
   - 完整猫猫在桌面上更清楚。

4. **轮廓点击**
   - 使用 PNG alpha 生成窗口 mask；
   - 大幅减少点击到透明角落的情况；
   - 仍保留一个右下角小热点，保证拖动和点击手感。

### 更新后重启

覆盖后请运行：

```text
Restart_After_Update.bat
```

确保旧的悬浮球进程完全退出，再重新看到新图标。
