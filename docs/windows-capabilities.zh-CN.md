# MiniSkydive Windows 的能力设计

用户关心的是小猫能否交付一份可信的结果。以“五款 5000 元内的电脑，每款都配网页截图，保存到桌面 Excel，全程可见”为例，打开浏览器、看到商品、截到图片、写入工作簿、重新打开后仍有正确的五行，是五种不同的证据。一次点击成功只能证明操作已发出。

## 已接入的设计

| 环节 | 复用对象 | 本仓库中的选择 |
| --- | --- | --- |
| 观察 | [Playwright MCP 的可访问性快照](https://github.com/microsoft/playwright-mcp)、[Windows MCP](https://github.com/CursorTouch/Windows-MCP)、[Python UIAutomation](https://github.com/yinkaisheng/Python-UIAutomation-for-Windows) | 通过已有 UIAutomation 依赖读取用户正在看的浏览器，复用现有前台浏览器识别。无需调试端口和独立登录。 |
| 执行 | 原有 WindowsExecutor、浏览器截图和 Windows 截图工具 | 用户要求全程可见时，界面变化后重新取帧。规划器可选择已审核的只读观察与核验工具，后台写入型 MCP 不进入候选列表。 |
| 验证 | [openpyxl 图片与锚点](https://openpyxl.readthedocs.io/en/stable/images.html) | 从磁盘重新读取工作簿，检查数据行、价格和图片。已有 Excel MCP 负责制作表格时也可独立核对。 |
| 恢复 | [LangGraph 持久化设计](https://langchain-ai.github.io/langgraph/concepts/persistence/) | 继续使用 TaskShelf 和 SQLite。核验报告与最近六条工具消息分开保存，模型的成功判定不能覆盖未解决的核验失败。 |

独立浏览器使用微软的 [Playwright MCP](https://github.com/microsoft/playwright-mcp) 和 [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk)。Windows MCP 和 LangGraph 仅作设计参考。任务管理、检查点和本地工具继续使用已有实现。

## 用法与局限

在设置的技能页分别启用「浏览器可见控件」和「Excel 交付核验」。两者默认关闭，每次使用需确认。组合任务中返回的结果会提供给模型。

- 在当前浏览器前台说「读取网页控件 价格」，或输入 `/viewpage 价格`。不带关键词时最多取 30 个可见元素样本。跳过密码和编辑框，不提取 Cookie。其他网页文字仍可能涉及隐私。坐标是桌面物理像素，多屏和缩放下不能直接当成模型截图坐标。页面滚动后需要重新观察。画布、图片或没有可访问性信息的网页仍需截图或 OCR。
- 输入 `/checkxlsx 电脑.xlsx|5|5000|配图`。参数依次为文件名、数据行数、最高单价、是否需要配图。后三项可省略或留空。只接受桌面或应用 workbooks 目录中的唯一文件，限制 24 MB，首表首行为表头。用户明确要求理由时，规划任务才检查理由列的完整性。Excel 单元格内图片、公式生成的图片和浮动图片不同，当前只认能读取的嵌入图片，按左上角锚点所在行核对。相同图片按文件内容查重。缺少缓存的公式价格无法核实。
- 核验的范围由参数决定。只有实际调用核验工具后才会产生报告。失败后按原参数复查，补充要求后按新条件重查。直接核验已有文件时，工具执行完成与表格通过检查是两回事。工具不会自动改写表格。结构通过也不能证明价格、来源或截图内容真实。

## 任务规划与验收

只有启用「Excel 交付核验」后，技能才会为匹配的工作簿制作任务提供验收条件。任务页显示从需求中识别出的条件，补充条件或恢复任务后重新核验。缺少匹配报告时，即使模型声称成功也会暂停。可展开暂存任务的执行记录，查看最近 12 个操作和核验问题。查看记录不会发送请求或重做操作。

要求逐步展示时，仍使用前台操作。读取控件后，若已有屏幕观察能力，规划器会尝试用新画面对照控件。手工截图只能核对工作簿结构、图片锚点和重复图片。

## 可选的独立 Chrome

在 Windows 安装 Chrome 和 Node.js 20 或更高版本，更新项目 Python 依赖后运行 `windows/install_browser.ps1`。它用 npm ci 按锁文件安装到项目虚拟环境。手动在技能页启用「Playwright 独立浏览器」，选择深度模式，输入「独立浏览器 打开 https://example.org」。每次操作都需要确认。仅开放打开、快照、按本次快照引用点击、截图。任务内共用一个独立配置的浏览器，停止后关闭，恢复后需重新定位。独立配置仍能联网，请核对访问目标和点击操作。

截图保存在运行目录的 evidence 子目录。工作簿需逐行插入原始 PNG，在来源列填完整 URL。采集记录保留时间、去掉查询与片段的网址、完整 URL 摘要和图片摘要。任务及工具原始输入仍可能包含网址参数，请避免传入秘密链接。

有独立截图记录且要求配图时，按图片摘要和完整网址摘要核对，最多 20 行。有预算时还会比对截图前后快照中都出现的人民币金额，仅识别前 24 个可用控件里的部分金额格式。网页有多个价格时无法证明具体配置与报价的对应关系。Excel 压缩图片、短链跳转、动态价格均可能导致核验暂停。

## 本地实验

```powershell
$env:MINISKYDIVE_BROWSER_TEST = '1'
.venv/Scripts/python.exe -m pytest tests/test_browser_delivery.py tests/test_capabilities.py -q
```

实验启动本机临时网页和隔离 Chrome，连续点击五页并截图，用 openpyxl 生成测试工作簿。检查错误来源、预算内错误价格、超预算、失效引用、用户拒绝以及断点恢复。未设置环境变量时跳过真实 Chrome 用例。实验不涉及真实购物网站、付费模型或 Excel 图形界面。
