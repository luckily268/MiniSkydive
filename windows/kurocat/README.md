# Windows 桌宠

用户只需运行 MiniSkydive.exe。主进程启动内部渲染器，关闭主程序时一起退出。
系统需要 WebView2 Runtime 才能显示黑猫。缺少组件、WebGL 初始化失败或渲染进程退出时，语音入口回退为悬浮球。

## 本地构建与验证

在 Windows x64 上准备 PowerShell 7.4+、Git、Python 3.12、Pillow、pytest、Node.js 22、Rust stable MSVC 和 Visual Studio C++ Build Tools。进入仓库根目录。

```powershell
pwsh -File windows/kurocat/build.ps1
node --test windows/kurocat/pose.test.mjs
python -m pytest -q tests/test_pet_protocol.py tests/test_native_pet_bridge.py tests/test_kurocat_runtime.py
python windows/preview_native.py
```

预览使用模拟任务，无需真实麦克风和模型。左键切换语音，右键进入面板，按住拖动调整位置。退出预览前可用 Ctrl+C 结束控制台任务。

## 代码与素材来源

构建脚本从 [KuroCat 5.2.7](https://github.com/qianyiai/KuroCat/tree/2b1081afbb634d9a63bded53bd89a6b95b892764) 读取固定版本的引擎、皮肤、键鼠模型及相关依赖。六款猫使用 3D 引擎，大肥鱼使用上游原生 2D 引擎及 DaFeiYuRenderer，根据配列定位按键，联动手、鼠标和鲸尾。按键动画只使用模拟键位。随包附带 MIT 许可，音频模块使用静音接口。

发布时保留 out 中的 KUROCAT_LICENSE.txt、THREE_LICENSE.txt、THIRD_PARTY.txt 与 WEB_INPUTS.txt。后两项记录 Rust 依赖与可获取的许可文本、前端打包输入。升级上游前需复核输入清单和许可变更。
