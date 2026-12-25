# MiniSkydive Windows 10/11 (x64) 使用指南

## Windows v0.3.3

从 [本仓库的最新正式版](https://github.com/luckily268/MiniSkydive/releases/latest) 下载 `MiniSkydive-Windows-x64-Setup.exe`，或完整解压 `MiniSkydive-Windows-x64.zip` 后双击 `MiniSkydive.exe`。首次运行需联网安装 Python 和依赖。安装包包含本地语音识别和语音检测模型。安装新版前请先退出旧客户端。

### MCP 技能

右键打开 **设置 → 技能**，选择可信技能并确认启用。可先试「统计字数 Hello 世界」。要翻译英文段落，请在主屏幕完整显示目标文字，启用「英文段落框选翻译」，说「框选翻译第二段」。本机 OCR 识别文字后，候选段落和请求会发送给配置的模型，可能产生费用。

第三方技能以当前用户权限运行，没有沙箱隔离。点击「示例」查看[技能开发说明](../plugin/windows-skills/README.md)，新增技能后点击「刷新」。文件变更后请重新确认。

### 语音唤醒

唤醒词只用于从悬浮球进入语音条。默认使用本地识别和视觉 HTTP，启用“你好，奶龙”。**悬浮球亮绿点时，麦克风正在本地待机**。未匹配唤醒词的待机语音不会进入对话，也不会交给云端模型。语音识别依靠本机 SenseVoice 对完整语句的转写，口音或噪声可能导致漏识别。

| 想做什么 | 操作 |
| --- | --- |
| 唤醒 | 说“你好，奶龙”或左键点球。也可以说“你好，奶龙，打开记事本”直接执行第一条指令。 |
| 连续对话 | 声波展开期间，直接说“打开计算器”“调高音量”等指令。没有倒计时，也无需再次说唤醒词。 |
| 收回语音条 | 左键点声波。启用唤醒词时回到待机，关闭唤醒词时释放麦克风。 |
| 彻底关麦 | 右键打开面板，点击顶部 **关麦**。连按两次 Esc 还会停止当前任务。关麦后需点球重新开启。 |
| 关闭自动待机 | 在 **设置 → 语音与控制** 关闭唤醒词，点击 **保存并应用**。以后只在左键点球时开启麦克风。 |

文字输入始终无需唤醒。远程语音识别、实时语音协议及远程后端不支持本地唤醒待机。更新前请退出所有旧客户端及旧后端，防止新客户端复用旧后端。

### 只听我的声音（Windows 声纹绑定）

1. 退出旧版本的客户端。右键点击悬浮球或声波，打开 **设置 → 语音与控制 → 只听我的声音 · 绑定**。进入页面会暂停普通语音指令和唤醒监听。
2. 在安静环境中逐句点击录入。看到“正在录音”再读屏幕上的句子，每次录制 6 秒。三句声音一致才会保存，取消重新录入会保留旧声纹。
3. 绑定后立即启用，无需另点保存。点击 **试说验证** 可检查匹配，试说不会执行指令。返回并收起面板，左键点击小球开麦。若已开启唤醒词，再点声波可回到唤醒待机。选择 **删除声纹 → 确认删除** 可恢复接受所有人的语音。

**离线使用**　录入与日常验证均优先检查项目或安装目录下的 `models/voiceprint/3dspeaker_speech_eres2net_base_sv_zh-cn_3dspeaker_16k.onnx`，再检查 `%LOCALAPPDATA%\MiniSkydive\models` 里的同名缓存。只有录入或试说时两处都没有可用模型，才会尝试下载约 38 MB 的 [3D-Speaker 中文声纹模型](https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models/3dspeaker_speech_eres2net_base_sv_zh-cn_3dspeaker_16k.onnx)。可手动放入离线目录，客户端会核对文件大小和 SHA-256。

Windows 客户端先在本机检测停顿，再比对每段语音，只有通过的片段才发送给后端。唤醒、连续对话、远程识别和实时模式都经过这一步。实时模式会增加等待时间。短于约半秒的声音会被丢弃，建议用完整短句。绑定不影响打字、网页控制台和其他设备的输入。

录入和试说不保存原始音频。声纹特征由 Windows 当前用户的 DPAPI 加密，存放在 `%LOCALAPPDATA%\MiniSkydive\voiceprint.dat`。已绑定但模型缺失、声纹损坏或比对异常时，客户端会关闭麦克风。正常通过的语音仍按所选服务处理。回放、相似声音、同时说话或噪声会导致误判，敏感操作仍需人工确认。

### 检查更新

1. 右键打开面板，点击右上角 **检查更新**。正式版默认在启动时检查一次，只查询版本。可以在 **设置 → 通用** 关闭。离线预览不联网检查。
2. 点击 **下载更新**，面板显示下载进度。客户端从本仓库对应版本的 GitHub Release 下载安装包，使用同版本的 SHA-256 校验文件检查完整性。下载中断会自动重试，失败后可再点下载。安装包缓存在 `%LOCALAPPDATA%\MiniSkydive\updates`。
3. 完成任务、保存设置并关闭其他客户端后，从主实例点击 **安装并重启**。安装程序会等待旧后端退出，在原目录替换程序文件并重新启动。现有 `config.toml`、用户设置、历史和运行记录会保留。如果文件替换或启动程序创建失败，安装器会尝试还原旧文件。

安装版和 ZIP 版均支持从正常权限的 `MiniSkydive.exe` 启动后原地更新。源码、远程后端或管理员模式下只提供下载和打开下载目录，避免覆盖开发文件或以管理员权限运行更新。v0.3.1 及更早版本需要按上方说明手动升级一次。

## WIN-001 · 悬浮球离线预览

在仓库根目录运行一条命令，也可以双击 `windows\preview.bat`。

```powershell
.\windows\preview.bat
```

预览需要带 Tkinter 的 Python 3.10 以上版本和项目依赖 NumPy、Pillow。它优先使用项目的 `.venv`，找不到时使用 PATH 中的 Python。预览模拟任务进度和回复，不启动后端，不采集屏幕或麦克风，也不访问模型和已保存的密钥，不会执行桌面操作。预览中的设置仅在当前窗口生效。

**麦克风交互**　左键点球展开声波，左键点声波收回。拖动小球可以调整停靠位置。下方动图和离线预览使用模拟音量，正式版按麦克风输入的音量调整波幅，停顿时回落。

![悬浮球与底部声波切换演示](WIN-001-wave.gif)

1. 右键点击小球或声波打开主面板。右键不会切换麦克风。在“对话”中输入“整理今天的待办”并发送。点击“停止”，再输入“帮我给待办排个序”并发送。
2. 执行中点击右上角横线收起，球旁会显示当前动作和停止按钮。任务结束时播放一次提示音，气泡显示最新回复，约 6.5 秒后收回。鼠标移到球上可以重看。手动停止不响铃。
3. 在预览中发送“失败”可查看“不好意思，我没听清。”的提示。点击“历史”可回看本次打开后的最近 50 轮，选择记录可将原指令填回输入框，需自行确认发送。此列表只存在于内存中，正式版后端仍沿用原有的会话存储。
4. 在“设置 → 模型”选择思考模式，填写接口地址、模型名和密钥。“语音与控制”用于选择本地或远程语音、控制目标和虚拟光标。“画面”用于调整截图长边和 JPEG 质量。“通用”用于管理完成提示音和退出。点击“保存并应用”生效。正式版密钥留空沿用已有值，填写的密钥按原有方式明文保存在本机。

[观看中文输入、停止、重新提交及设置演示](WIN-001.mp4)（旧版录屏，当前请用右键进入面板）

## 正式运行

Windows 客户端会向本机后端发送初始屏幕帧。唤醒待机时不进行主动屏幕推理。展开语音条后，说话或执行任务时可更新屏幕内容。语音输入期间不显示中间转写。下文的旧版发布包界面可能与当前分支不同。

MiniSkydive 原生支持 Windows 10 / 11（x64），无 Electron 臃肿依赖，提供底部悬浮条、全屏鼠标穿透透明墨迹 / 字幕 / **虚拟 AI 鼠标光标（Virtual AI Cursor）**画布（`WS_EX_LAYERED | WS_EX_TRANSPARENT`，在 Win10 2004+ / Win11 上自动开启截图自排除以防光标遮挡视觉识别）、高分屏 Per-Monitor DPI v2 零偏移坐标映射、Win32 `SendInput` 中文/Emoji 直接输入、原生全双工 **OpenAI Realtime** 与 **Google Gemini Live** 实时流式接口（自动兼容 Clash / v2rayN 系统代理），以及内置离线 `SenseVoice-Small int8` 本地流式语音识别。

## 方式一 · 单文件安装包（`.exe`）

1. 前往 [GitHub Releases](https://github.com/MiG-NJU/MiniSkydive/releases/latest) 下载 [**`MiniSkydive-Windows-x64-Setup.exe`**](https://github.com/MiG-NJU/MiniSkydive/releases/latest/download/MiniSkydive-Windows-x64-Setup.exe)（或免安装绿色包 [**`MiniSkydive-Windows-x64.zip`**](https://github.com/MiG-NJU/MiniSkydive/releases/latest/download/MiniSkydive-Windows-x64.zip)）。
2. 双击运行 **`MiniSkydive-Windows-x64-Setup.exe`**：
   - 自动解压安装至 `%LOCALAPPDATA%\Programs\MiniSkydive` 并创建桌面与开始菜单快捷方式；
   - 首次启动自动准备独立 Python 3.12 运行环境（无需提前安装 Python），并内置离线 `silero_vad.onnx` 与 `SenseVoice-Small int8`；
   - 自动拉起无黑框原生 `MiniSkydive.exe` 悬浮栏。
3. 点击底部悬浮栏右侧 **`⚙`** 设置按钮：
   - 一键选择 **`HTTP VLM`**、**`OpenAI Realtime`**（自动填充 `wss://api.openai.com/v1/realtime` 与 `gpt-4o-realtime-preview`）或 **`Gemini Live`**（自动填充 `BidiGenerateContent` 与 `gemini-2.0-flash-live-001`），填入对应 API Key；
   - 按需开启或关闭 **`↖ Virtual AI Cursor ON / OFF`** 虚拟鼠标平滑滑行指示器；
   - 可按需设置 **`Capture max edge`**（640–3840）与 **`Capture JPEG quality`**（30–95）调整抓帧分辨率 / JPEG 质量（同一组值保存在 `config.toml` 的 `[agent] watch_max_edge` / `jpeg_quality`，Windows 客户端每次连接 / 重连会从 `/v1/config` 同步）；
   - 点击 **`Save & Apply`** 即可免重启实时生效。
4. 直接开口或输入指令控制电脑；随时开口或按 **`Esc`** 打断，连按两次 **`Esc × 2`** 暂停监听。

## 方式二 · 从源码在 Windows 上运行

```bat
git clone https://github.com/MiG-NJU/MiniSkydive.git
cd MiniSkydive
windows\install_windows.bat
windows\start_windows.bat
```

### 本地常用指令

Windows 目标默认启用本地执行。收到完整文字或普通语音识别的最终结果后，只有单条、明确匹配的指令会直接交给 Windows。成功时悬浮窗显示“本地执行”。这一轮无需请求视觉模型，也无需等待操作复核。打开应用只表示系统已接受启动请求，窗口可能还在加载。

| 用途 | 可以试说 |
| --- | --- |
| 启动应用 | 打开记事本、打开计算器、打开文件资源管理器、打开 VS Code、打开微信 |
| 系统工具 | 打开系统设置、打开控制面板、打开任务管理器 |
| 常用网站 | 打开 GitHub、打开百度、打开 B 站、打开 Google、打开 YouTube |
| 音量和播放 | 调高音量、调低音量、切换静音、切换播放暂停、下一首、上一首 |

“打开浏览器”默认使用 Edge。音量每次调一档。“打开记事本然后写一封邮件”等复合请求仍由 AI 处理。本地启动失败时会提示检查安装或权限，不会自动再让模型执行一次。将 `config.toml` 中 `[agent]` 的 `windows_local_commands` 设为 `false` 并重启后端可关闭本地执行。

实时语音协议直接传输音频，不经过上述本地语音匹配。独立的屏幕观察、远程语音识别以及后续 AI 任务仍可能访问网络，后续对话上下文也会包含本地操作记录。

### 思考模式

右键点击悬浮球或声波，打开 **设置 → 模型 → 思考模式**，选好后点 **保存并应用**。下次模型请求生效，Windows 客户端重连时恢复已保存的选择。该选项适用于 DeepSeek 官方接口和支持相应思考参数的 HTTP 模型。OpenAI Realtime 和 Gemini Live 下会提示当前协议不支持此设置。

![离线预览中的模型设置与思考模式](windows-thinking-mode.png)

| 选项 | 生成操作 | 复核操作结果 | `[llm] thinking_mode` |
| --- | --- | --- | --- |
| 自动（默认） | 关闭思考 | 开启思考 | `"auto"` |
| 开启 | 开启思考 | 开启思考 | `"on"` |
| 关闭 | 关闭思考 | 关闭思考 | `"off"` |

如果希望优先降低等待时间，可选“关闭”。复核仍按原来的策略执行。本地常用指令不受思考模式影响。若收到 HTTP 401 提示，请在设置中核对服务地址和该服务对应的 API Key，再保存并应用。

### 源码版启动与退出

在 VS Code 的 PowerShell 终端中运行 `.\windows\start_windows.bat`。启动时按唤醒词设置决定是否待机。传入 `--paused` 可在本次启动时彻底关麦。若希望连接后立即展开语音条并持续更新屏幕，请运行 `.\windows\start_windows.bat --live`。启动器检查本机后端，最多等待 30 秒。再次启动可打开另一个悬浮窗，并复用同一端口上兼容的 Windows 后端。

- **端口冲突**　默认使用 `127.0.0.1:8790`。如果其他程序占用该端口，在当前 PowerShell 中运行 `$env:PORT_BRAIN = '8791'` 再启动。关闭该终端后设置失效。
- **退出**　右键点击悬浮球或声波，在 **设置 → 通用** 中点击 **退出 MiniSkydive**。自己启动的后端在无其他会话时会退出。先关闭创建后端的窗口时，其他会话会继续使用该服务。最后关闭复用窗口时服务会保留，下次启动可以复用。
- **启动失败**　先看终端提示，再到项目的 `runs` 目录查看 `launcher.log`、`brain.log` 和 `client.log`。这三份日志记录启动决策、进程号和退出状态，不保存原始会话输出。
- **缺少语音检测模型**　旧环境请重新运行 `.\windows\install_windows.bat`。源码版使用 Silero 包中的 ONNX 文件，安装时按项目约定跳过 PyTorch 依赖。因此 `pip check` 可能提示缺少 `torch`。可用 `.\.venv\Scripts\python.exe -c "from skydive_agent.audio.vad import make_vad; print(make_vad().backend_name)"` 验证，预期输出为 `silero`。
