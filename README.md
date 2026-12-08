# Milky 弹幕姬

MilkyDanmaku 是连接 DMJ 后端的 Windows 弹幕客户端。主播浮窗和 OBS 推流窗口共用一条接收连接，可以从 Gemini、DSH、Claude、GPT 四套网页预设中切换，新安装默认使用 Gemini。原客户端作者为小禾苗（Nae）。

[日本語](README.ja.md)

## 连接直播间

1. 在 Windows 测试版的 Assets 中下载文件名含 `windows-x64-test` 的 ZIP，完整解压后运行 `MilkyDanmaku.exe`。[下载测试版](https://github.com/humerus-sketch/MilkyDanmaku/releases)
2. 进入「设置 → 连接 → DMJ 连接」。测试环境的默认地址为 `ws://vnpayapi.yldyd.xyz/dmj/v1/events`。
3. 在「主播房间申请」填写正式房号和主播身份码，点击「提交申请」。客户端会显示申请 ID，获批且令牌就绪后自动连接，重启后继续查询已申请的房间。已有接收令牌的用户也可在「手动接收令牌」中粘贴并点击「保存并连接」。
4. 「DMJ 已连接，B 站上游在线」表示服务已经连上该房间的上游。主播是否开播由单独的开播、下播事件表示。

## 页面与 OBS

在「设置 → 页面预设」选择设计并应用。主播窗口与推流窗口使用同一套预设，原生连接设置独立保存。「导入页面预设」可安装包含 `manifest.json`、HTML 入口及相对路径资源的 ZIP。接入要点见[页面预设开发说明](docs/page-presets.md)。

打开推流窗口后，在 OBS 添加「窗口采集」，选择 **Milky弹幕姬 · 推流窗口**。实时弹幕、跨房弹幕、礼物、醒目留言及撤回、大航海、点赞、进场、开播、下播、互动结束和其他平台事件均由后端提供。译文和图片使用事件中的实际字段。断线回补的弹幕按同场序号归位。两个窗口共用本地屏蔽规则和置顶弹幕，默认分别显示日语、中文译文。OBS 单独展示轮换的 SC 和最近一次礼物或上舰。

默认快捷键为 F8 显隐推流窗口、F9 切换鼠标穿透、F10 显隐主窗口、F11 打开设置、F12 清屏。操作说明见[使用说明](docs/使用说明.md)。

## 开发与打包

源码入口为 `main.py`。使用项目的 `requirements.txt` 安装 Python 依赖，网页显示需要 PySide6 QtWebEngine。Windows 包使用 `milky_danmaku.spec` 和仓库的手动 GitHub Actions 工作流生成。见[打包说明](docs/打包说明.md)。

## ⚠️ 免责声明

本项目仅供个人学习、研究与直播辅助使用。请遵守 [哔哩哔哩社区规范](https://www.bilibili.com/blackboard/help.html) 与相关服务条款，不得用于商业采集、爬取或任何侵犯他人权益的用途。因使用本工具产生的一切后果由使用者自行承担。

## 📄 许可

MIT License
