[English](#english)

# Skyrocket

![Skyrocket 悬浮窗口](readme-window.png)

**炒股盯盘，从此得心应手**

1. 始终悬浮置顶，手机和股票软件无需来回切换，上涨全程可见；
2. 怕被同事看见？开启“自动隐藏窗口”，有人靠近自动隐藏，人走又自动展开；（快至 0.016 秒）
3. 目标价设好，到价就提醒你；
4. A股、港股、美股、基金、ETF、可转债全支持！

**Skyrocket，不再错过每一毫秒行情**

当前版本：**v1.4.129 Beta**。更新日期：2026-12-24。

本版为 Beta 发行版，安装包、自动更新和对应源码经发布流程同步提供。

## 这版改了什么

1. 从菜单或程序坞退出后，重新打开不会再被当成程序崩溃。
2. 断网或行情过时时，价格会变暗，不再和标题显示不一致。
3. 检查更新如果没完成，会说明停在哪一步。

## 下载与安装

适用于 **Apple 芯片的 Mac**，仅支持 **macOS 26 或更高版本**；不提供 macOS 25 及更早版本、Intel、Windows 或 Linux 安装包。支持范围的依据：装机版实机核验来自 macOS 27 的两台本机；macOS 26 由云端 CI 完成全量回归与原生平台冒烟，尚未做装机实机验收。低于支持范围的系统可能无法安装或运行，遇到问题请先升级系统再复现。

1. [下载 `Skyrocket-V1.4.129.dmg`](https://skyrocket-downloads.pages.dev/download?version=1.4.129&asset=Skyrocket-V1.4.129.dmg)，不要下载页面底部 GitHub 自动生成的 Source code 作为安装包。该链接只做计数与跳转，文件仍由 GitHub 提供；打不开时改用[官方发行页](https://github.com/1056572031-boop/StockFloat-TargetPrice-Releases/releases/tag/%E7%89%88%E6%9C%AC%E6%9B%B4%E6%96%B0)。
2. 双击打开 DMG，再双击磁盘里的「一键安装」。它会将程序安装到「应用程序」，旧版移到废纸篓保留，失败时显示原因。
3. 安装后打开 `Skyrocket`。若被系统拦截，先阅读[完整安装说明](docs/INSTALL.md)，核对来源和文件校验值。

发行页同时提供 `Skyrocket-1.4.129-SHA256SUMS.txt`，列出本版 DMG、应用 ZIP 和源码 ZIP 的 SHA-256。完整安装说明有校验命令；无法确认来源或校验不一致时不要运行。

**未签名、未公证：本项目没有 Apple Developer ID 开发者签名，也没有 Apple 公证。** 本地签名用于完整性与版本身份检查：历史发行包使用临时 ad-hoc，后续固定签名发行包使用项目自签名证书；两者均不代表 Apple 已确认开发者身份或审核程序。首次打开可能出现「身份不明的开发者」或「已损坏」提示；不要因此盲目放行，校验不一致或来源不明时应停止安装。固定签名的摄像头授权延续方案与迁移边界见[专项说明](docs/STABLE_CAMERA_AUTH.md)。

一键安装只处理本程序的下载隔离标记，不会关闭全系统 Gatekeeper，也不使用管理员命令。详细步骤、ZIP 安装方式和打不开的处理方法见[安装说明](docs/INSTALL.md)。

## 日常怎么用

- 在窗口的搜索入口输入股票名称或代码，选中后查看行情。
- 点击铃铛设置目标价；提醒需要 macOS 通知权限，也需要行情源正常和程序持续运行。
- 拖动窗口调整位置，点击收展；右键菜单里可以检查更新、反馈问题、导出诊断包和退出。
- 「自动隐藏窗口」默认关闭。主动开启并允许摄像头后，检测到附近第二个人（看到脸或上半身）会把窗口收起；它不识别身份，也不能保证阻止他人看到屏幕。
- 窗口标注数据滞后或暂缺时，不应把显示的旧价格当成当前价格。集合竞价显示行情源现价，不承诺实时虚拟撮合价。

## 隐私说明

- 自选股票、目标价、窗口位置和缓存保存在本机的 `~/Library/Application Support/StockFloatTargetPrice/`。这个旧目录名为了保留升级前的数据而继续使用。
- 不连接券商账户，也没有内置使用行为遥测。诊断资料只在你主动点击“上传反馈”时发送，不在后台自动上传。
- **会发生网络请求**：查询行情时向腾讯、新浪、东方财富发送所查股票代码或搜索词；检查、下载更新时访问 GitHub 及其下载服务。这些服务会接收到 IP 地址和必要请求信息，并适用各自的隐私规则。这不等于查询完全匿名。
- 网页下载入口会记录版本、文件、通路类别和时间，并用一个 30 天有效的随机匿名标识估算重复访问；统计库不保存 IP 地址、账号、设备信息或浏览历史。程序内自动更新仍直连 GitHub，不经过该统计入口。
- 自动隐藏功能只在本机使用摄像头和 Apple Vision 统计画面里的人数（看到脸或上半身），不识别身份；正常运行不保存或上传画面。摄像头权限可在系统设置中撤销，拒绝不影响行情功能。
- 默认行情接口不访问钥匙串，也不要求登录密码。真正自定义的接口地址才会尝试无交互安全存储；无权读取时保留原配置、记录警告并使用内置默认源，不会连续弹出授权框。旧版错误迁移的默认接口引用会自动恢复为公开默认地址。
- 主动选择“导出诊断包”时，诊断包生成到桌面，不会自动发送；主动点击“上传反馈”时，会发送与导出诊断包相同范围的脱敏资料和你填写的描述，保存在指定私有反馈收件箱。资料可能包含股票代码、目标提醒状态、运行状态、系统版本、错误日志和脱敏配置或崩溃片段；已识别的密码、令牌与身份字段会被脱敏，不采集截图、摄像头画面或音视频。不能保证第三方错误文本或自由描述没有个人信息。发送前请检查描述，不要填写账户或交易明细，也不要直接把完整包贴到公开 Issue。
- 删除应用不会自动删除上述数据目录；卸载后可自行决定保留还是删除。

## 行情接口使用边界

腾讯、新浪、东方财富是第三方数据来源，不是本项目运营的服务。项目没有取得这些供应商的行情授权或转售许可，网页可访问也不表示可以任意使用其数据。

接口可能限流、延迟、暂停或更改，价格和通知均不保证及时、完整、准确。请以有授权的正式行情渠道核实交易所需信息；项目不是交易系统，不构成投资建议，也不能作为唯一交易依据。

个人学习研究也须遵守供应商现行条款、访问限制及适用规则。需要将行情数据用于商业服务、集中部署、批量抓取或转售、再分发时，应先取得相关授权，不能借本项目绕过限制。**GPL 对软件代码的授权，不包含行情数据的使用权。**

## 许可证与源码

本项目源码采用 **GPL-3.0-only**，全文见 [LICENSE](LICENSE)。可以按许可使用、修改和再分发软件；分发修改版或程序时，需要履行对应源码、许可告知等义务。第三方组件和字体按各自许可使用，见 [NOTICE.md](NOTICE.md) 与 [fonts/OFL-D-DIN.txt](fonts/OFL-D-DIN.txt)。

[公开对应源码](https://github.com/1056572031-boop/StockFloat-TargetPrice-Releases/tree/public-source)包含发行版本的程序、测试和构建配置，与本版安装包同步提供。内部个人资料、运行数据和更新签名私钥不随源码提供。

## 反馈与安全问题

普通故障请到[问题反馈页面](https://github.com/1056572031-boop/StockFloat-TargetPrice-Releases/issues)描述版本、系统和复现步骤。不要发布个人信息或完整诊断包。

涉及漏洞、泄露或更新包校验的问题，按 [SECURITY.md](SECURITY.md) 私下报告，不要先发公开 Issue。项目处于 Beta 阶段，不提供固定响应时间或金融服务保障。

## 从源码运行

开发环境需要 Python 3.14.10，所有依赖在工程自己的 `.venv` 中安装，不使用系统 Python 跑回归。

```sh
uv venv .venv --python 3.14.10
uv pip install --python .venv/bin/python --require-hashes -r requirements.lock
.venv/bin/python stock_float_window.py
QT_QPA_PLATFORM=offscreen ./run_tests.sh
```

独立构建和参与修改的注意事项见 [docs/CONTRIBUTING.md](docs/CONTRIBUTING.md)。

<a id="english"></a>

[中文](#skyrocket) | English

# Skyrocket

![Skyrocket window](readme-window.png)

**Watching the market, now second nature.**

1. The window stays on top, so you do not switch between your phone and a trading app. The rise stays visible the whole time.
2. Worried someone nearby will see it? Turn on Auto-hide. It hides when a person comes close and opens again when they leave (as fast as 0.016 seconds).
3. Set a target price, and you are reminded when it is reached.
4. A-shares, Hong Kong stocks, US stocks, funds, ETFs, and convertible bonds are all supported.

**Skyrocket. Don't miss a millisecond of the quote.**

Current version: **v1.4.129 Beta**. Updated: 2026-12-24.

This Beta release provides the installer, automatic updates, and the matching source through the release process.

## What changed in this version

1. Quitting from the menu or Dock counts as a normal exit, not a crash.
2. Offline or old quotes dim the price so it matches the title.
3. A stopped update check says which step it stopped on.

## Download and install

For **Apple silicon Macs** only, and only **macOS 26 or later**. There is no build for macOS 25 or earlier, Intel, Windows, or Linux. Why this range: installed builds were checked on two local Macs running macOS 27. macOS 26 has full regression tests and native platform smoke tests in cloud CI, and has not had an on-device install check. Below this range, install or launch may fail. Upgrade the system before you try to reproduce a problem.

The download page stays in Chinese and lists the sixteen interface languages. Open it with no extra parameters: [https://skyrocket-downloads.pages.dev/](https://skyrocket-downloads.pages.dev/). On that page, download `Skyrocket-V1.4.129.dmg`. Do not use the Source code archives GitHub generates at the bottom of a release as the installer. If the page will not start a download, use the [official release page](https://github.com/1056572031-boop/StockFloat-TargetPrice-Releases/releases/tag/%E7%89%88%E6%9C%AC%E6%9B%B4%E6%96%B0).

1. Open the download page above and get `Skyrocket-V1.4.129.dmg`.
2. Double-click the DMG, then double-click「一键安装」(one-click install) on the volume. It installs the app into Applications, moves the previous copy to the Trash, and shows the reason if it fails.
3. Open `Skyrocket`. If macOS blocks it, read the [install guide](docs/INSTALL.md) (Chinese) and check the source and the checksum.

The release also includes `Skyrocket-1.4.129-SHA256SUMS.txt`, with SHA-256 hashes for this version's DMG, app ZIP, and source ZIP. The install guide has the check command. If you cannot confirm the source, or the checksum does not match, do not run it.

**Not signed with an Apple Developer ID, and not notarized.** This project has no Apple Developer ID signature and no Apple notarization. Local signing only checks integrity and which build this is. Older releases used a temporary ad-hoc signature. Later fixed-signature releases use a certificate created for this project. Neither one means Apple has verified the developer or reviewed the app. The first open may say the developer cannot be identified, or that the app is damaged. Do not bypass that without checking. Stop if the checksum does not match or the source is unclear. How a fixed signature interacts with camera permission, and where that migration stops, is in [this note](docs/STABLE_CAMERA_AUTH.md) (Chinese).

One-click install clears the download quarantine flag on this app only. It does not turn off Gatekeeper for the whole Mac, and it does not use an administrator command. The ZIP method, and what to do if the app will not open, are in the [install guide](docs/INSTALL.md).

## Everyday use

- Type a stock name or code in the window search, pick a result, and read the quote.
- Click the bell to set a target price. An alert needs notification permission, a working quote source, and the app to keep running.
- Drag the window to move it, and click to collapse or expand it. The right-click menu can check for updates, send feedback, export a diagnostic package, and quit.
- Auto-hide is off by default. If you turn it on and allow the camera, the window collapses when a second person is nearby (a face or an upper body). It does not identify that person, and it cannot promise that nobody else can see your screen.
- If the window says the data is delayed or missing, do not treat the old price as the current price. During the call auction it shows the quote source's current price. It does not promise a live indicative match price.

## Privacy

- Your watchlist, target prices, window position, and cache stay on this Mac, in `~/Library/Application Support/StockFloatTargetPrice/`. The old folder name is kept so data from before the rename still loads.
- It does not connect to a broker account, and it has no built-in usage telemetry. A diagnostic package is sent only when you choose「上传反馈」. Nothing is uploaded in the background.
- **It does make network requests.** A quote lookup sends the code or the search text to Tencent, Sina, and East Money. Update checks and downloads contact GitHub and GitHub's download service. Those services see your IP address and the request data they require, under their own privacy rules. A lookup is not fully anonymous.
- The download page records the version, the file, the route category, and the time. It uses a random anonymous id, valid for 30 days, to estimate repeat visits. That store does not keep IP addresses, accounts, device details, or browsing history. In-app updates go straight to GitHub and do not pass through that page.
- Auto-hide uses the camera and Apple Vision on this Mac only, to count people in the frame (a face or an upper body). It does not identify them. Normal use does not save or upload the picture. You can turn camera permission off in System Settings. Refusing it does not affect quotes.
- The default quote endpoints do not use the Keychain and do not ask for a password. Only a quote address you actually customized tries silent secure storage. If that read is not allowed, the app keeps the previous configuration, logs a warning, and uses the built-in default sources. It will not keep asking for permission. A default endpoint that an older version stored by mistake is put back to the public default address.
- 「导出诊断包」writes a package on the Desktop and does not send it.「上传反馈」sends that same redacted scope, plus the note you typed, to a private feedback inbox. It may include stock codes, target-alert state, runtime state, the system version, error logs, and redacted configuration or crash fragments. Recognized passwords, tokens, and identity fields are removed. It does not collect screenshots, camera frames, or audio and video. Text from a third-party error, or from your own note, can still contain personal information. Read the note before you send it. Do not include account or trade details, and do not paste the full package into a public issue.
- Deleting the app does not delete that folder. After you uninstall, you decide whether to keep it.

## Quote-source limits

Tencent, Sina, and East Money are third-party data sources. This project does not run them. It does not have a market-data license or a resale license from those vendors. A page you can open in a browser is not permission to use the data for any purpose.

Those endpoints can throttle, lag, stop, or change. Prices and notifications are not promised to be timely, complete, or accurate. For a trade, check a licensed market-data service. This is not a trading system, not investment advice, and not a sufficient basis for a trade.

Personal study still has to follow the vendors' current terms, access limits, and any rule that applies. Commercial use, a shared deployment, bulk collection, resale, or redistribution needs a license of its own. This project is not a way around those limits. **The GPL covers the code. It does not give you a right to use the market data.**

## License and source

The source is **GPL-3.0-only**. The full text is [LICENSE](LICENSE). You may use, modify, and redistribute the software under that license. If you distribute a modified version or the program, you have to provide the corresponding source, the license notices, and the other GPL obligations. Other components and fonts keep their own licenses. See [NOTICE.md](NOTICE.md) and [fonts/OFL-D-DIN.txt](fonts/OFL-D-DIN.txt).

The [public corresponding source](https://github.com/1056572031-boop/StockFloat-TargetPrice-Releases/tree/public-source) has the program, tests, and build configuration for the released version, and ships with this installer. Private notes, runtime data, and the update-signing private key are not included.

## Feedback and security

For an ordinary bug, open an [issue](https://github.com/1056572031-boop/StockFloat-TargetPrice-Releases/issues). Include the app version, the macOS version, and steps. Do not post personal information or a full diagnostic package.

For a vulnerability, a leak, or a failed update-package check, follow [SECURITY.md](SECURITY.md) and report it in private. Do not open a public issue first. This is a Beta. There is no promised response time and no financial-service commitment.

## Run from source

Development needs Python 3.14.10. Install dependencies in this project's `.venv`. Do not run the tests with the system Python.

```sh
uv venv .venv --python 3.14.10
uv pip install --python .venv/bin/python --require-hashes -r requirements.lock
.venv/bin/python stock_float_window.py
QT_QPA_PLATFORM=offscreen ./run_tests.sh
```

How to build a standalone app, and how to contribute a change, is in [docs/CONTRIBUTING.md](docs/CONTRIBUTING.md) (Chinese).
