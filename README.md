[English](#english)

# Skyrocket

![Skyrocket 悬浮窗口](readme-window.png)

**炒股盯盘，从此得心应手**

1. 始终悬浮置顶，手机和股票软件无需来回切换，上涨全程可见；
2. 怕被同事看见？开启“自动隐藏窗口”，有人靠近自动隐藏，人走又自动展开；（快至 0.016 秒）
3. 目标价设好，到价就提醒你；
4. A股、港股、美股、基金、ETF、可转债全支持！

**Skyrocket，不再错过每一毫秒行情**

当前版本：**v1.60.0**。更新日期：2026-12-29。

## 这版改了什么

1. 美股价格不对或过期时改用另一路；分时断了也能从开盘画到现在。
2. 收盘后不再自己频繁醒来，分时图也不再一直重画。
3. 程序坞图标改成白底，打开前后不再换成另一张。
4. 更新下到最后超时，会用已下好的部分接着下。

## 下载与安装

仅 **Apple 芯片**、**macOS 26 或更高版本**。

1. [下载 `Skyrocket-V1.60.0.dmg`](https://skyrocket-downloads.pages.dev/download?version=1.60.0&asset=Skyrocket-V1.60.0.dmg)。不要下载 GitHub 页面底部自动生成的 Source code。打不开时用[官方发行页](https://github.com/1056572031-boop/Skyrocket/releases/tag/%E7%89%88%E6%9C%AC%E6%9B%B4%E6%96%B0)。
2. 打开磁盘，双击「一键安装」。
3. 打开 Skyrocket。若被系统拦住，先看[安装说明](docs/INSTALL.md)，并核对 `Skyrocket-1.60.0-SHA256SUMS.txt`。

**未签名、未公证：本项目没有 Apple Developer ID 开发者签名，也没有 Apple 公证。** 固定签名只用来核对是不是这一版。校验对不上或来源不明时，不要打开。

## 隐私说明

自选和目标价只保存在本机，不连接券商。查行情会把股票代码发给腾讯、新浪、东方财富这些第三方；检查更新会访问 GitHub。诊断资料只有你点「上传反馈」才发送。发送前看一遍自己写的话，不要填写账户，也不要把完整包贴到公开问题里。

## 行情接口使用边界

行情来自第三方，可能延迟或中断，不构成投资建议，也不能当作下单依据。**GPL 对软件代码的授权，不包含行情数据的使用权。**

## 许可证与源码

源码采用 **GPL-3.0-only**，全文见 [LICENSE](LICENSE)。字体和其他组件见 [NOTICE.md](NOTICE.md)。

## 反馈与安全问题

普通问题请到[问题反馈页面](https://github.com/1056572031-boop/Skyrocket/issues)，写上版本和怎么重现。漏洞请按 [SECURITY.md](SECURITY.md) 私下报告。

## 从源码运行

需要 Python 3.14.10。

```sh
uv venv .venv --python 3.14.10
uv pip install --python .venv/bin/python --require-hashes -r requirements.lock
.venv/bin/python stock_float_window.py
QT_QPA_PLATFORM=offscreen ./run_tests.sh
```

参与修改见 [docs/CONTRIBUTING.md](docs/CONTRIBUTING.md)。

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

Current version: **v1.60.0**. Updated: 2026-12-29.

## What changed in this version

1. A bad or old US price uses another source. A broken line still draws.
2. After the close, the app stops waking and redrawing.
3. The Dock icon stays white and does not change on open.
4. A timed-out update continues from parts already saved.
4. An update that runs out of time near the end continues from parts already downloaded.

## Download and install

Apple silicon only, and only macOS 26 or later.

1. Download `Skyrocket-V1.60.0.dmg` from the [download page](https://skyrocket-downloads.pages.dev/). Do not use the Source code archive at the bottom of a GitHub release. If that page will not start, use the [release page](https://github.com/1056572031-boop/Skyrocket/releases/tag/%E7%89%88%E6%9C%AC%E6%9B%B4%E6%96%B0).
2. Open the disk and double-click「一键安装」.
3. Open Skyrocket. If macOS blocks it, read the [install guide](docs/INSTALL.md) and check `Skyrocket-1.60.0-SHA256SUMS.txt`.

**Not signed with an Apple Developer ID, and not notarized.** A fixed signature only checks that this is the right build. If the checksum does not match, or the source is unclear, do not open it.

## Privacy

Your list and target prices stay on this Mac. It does not connect to a broker. A quote lookup sends the code to Tencent, Sina, and East Money. Update checks contact GitHub. A diagnostic package is sent only when you choose to upload feedback. Read your note before sending. Do not include an account, and do not paste the whole package into a public issue.

## Quote-source limits

Quotes come from third parties. They can lag or stop. This is not investment advice, and not a reason to place an order. **The GPL covers the code. It does not give you a right to use the market data.**

## License and source

The source is **GPL-3.0-only**. See [LICENSE](LICENSE). Fonts and other components are in [NOTICE.md](NOTICE.md).

## Feedback and security

For an ordinary bug, open an [issue](https://github.com/1056572031-boop/Skyrocket/issues) with the version and the steps. For a vulnerability, follow [SECURITY.md](SECURITY.md) and report it in private.

## Run from source

Requires Python 3.14.10.

```sh
uv venv .venv --python 3.14.10
uv pip install --python .venv/bin/python --require-hashes -r requirements.lock
.venv/bin/python stock_float_window.py
QT_QPA_PLATFORM=offscreen ./run_tests.sh
```

How to contribute a change is in [docs/CONTRIBUTING.md](docs/CONTRIBUTING.md).
