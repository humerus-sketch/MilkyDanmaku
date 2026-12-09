# Windows 内置日语播报

Windows x64 客户端使用 Open JTalk 和 Mei 标准音色在本机朗读。声音从 Windows 当前默认输出设备播放，整包解压即可使用。试听使用固定日语短句，直播播报沿用主播窗的中译日、英译日筛选。字幕和试听文本均在本机合成。

## 试听和无声排查

1. 在「设置 → 窗口」点「试听日语播报」。即使尚未连接直播间或未勾选朗读，也可以试听。
2. 能听到短句时，勾选「朗读主播窗口的日语译文」并点「应用」。用一条新的中文或英文弹幕确认主播窗已经显示日语译文。断线回补的旧消息和日语原文会跳过。
3. 如果提示缺少音色或词典，请完整解压客户端 ZIP，保留 EXE 旁的 `_internal` 文件夹。如果提示音频输出不可用，请在 Windows 设置中确认默认扬声器或耳机，并在音量混合器中检查 MilkyDanmaku 的输出设备、静音和音量，再点试听。

## 资源来源

采用 jtalkdll v0.0.63 的 Windows x64 发行文件。PyInstaller 配置从固定版本取得依赖并核验 SHA-256，只收录引擎、UTF-8 词典、Mei 标准音色和相应版权文件。上游压缩包 24,068,032 字节，选取的 14 个文件解压后共 68,734,869 字节。[Windows 发行文件](https://github.com/rosmarinus/jtalkdll/releases/tag/v0.0.63)

```text
jtalkdllx64-0.0.63.zip
SHA-256  5a08ab0008016e7b2e1c9a133771c18a1e11a279068df3f8dd07729a73c54b8d
```

- 引擎封装与 jsay 来自 takayan 的 jtalkdll，采用 MIT 许可证。Open JTalk、HTS Engine、MeCab、PortAudio 的原始声明位于安装包的 `_internal/assets/japanese_voice/licenses/`。[版本对应的源码与许可声明](https://github.com/rosmarinus/jtalkdll/tree/f33dd06d586cfd1335fceb7cb7dc7faa7b340258)
- 日语词典随附 `dic_utf_8/COPYING`。
- HTS Voice “Mei” 由 MMDAgent Project Team 发布，© 2009–2015 Nagoya Institute of Technology, Department of Computer Science。此版本使用未经修改的 `mei_normal.htsvoice`，音色作者声明位于 `voice/mei/COPYRIGHT.txt`。完整许可证也随包提供。[署名 3.0 通用许可](https://creativecommons.org/licenses/by/3.0/)

## 开发依赖与打包检查

源码运行时，从仓库根目录执行 `python tools/prepare_japanese_voice.py` 可准备语音依赖。首次需要访问上游发行文件，后续使用 `build/openjtalk-cache/` 中通过校验的本地缓存。语音资源位于 `build/japanese_voice/`，与启动客户端的 Python 环境分开。

Windows 打包时由 spec 自动准备相同依赖。已有发行包可由 `python tools/check_bundled_voice.py dist/MilkyDanmaku/MilkyDanmaku.exe` 检查。脚本调用包内引擎合成固定日语短句，读取 WAV 采样格式、帧数和振幅。实际扬声器输出可在客户端的「试听日语播报」中检查。
