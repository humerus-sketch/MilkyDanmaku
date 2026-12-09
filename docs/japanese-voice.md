# Windows 内置日语播报

Windows x64 客户端使用 Kokoro-82M 的日语女声 `jf_alpha`。神经语音模型、日语词典和音色随客户端分发。完整解压后，包括第一次试听在内，朗读都由本机 CPU 完成，并从 Windows 默认音频设备播放。

设置页的试听短句是「こんにちは。配信に来てくれて、ありがとうございます。」。也可用公开录音先了解音色。[同音色日语样例](https://huggingface.co/litert-community/Kokoro-82M/resolve/main/samples/ja_jf_alpha.wav)

## 试听和无声排查

1. 在「设置 → 窗口」点「试听日语播报」。即使尚未连接直播间或未勾选朗读，也可以试听。排障时也可运行 `MilkyDanmaku.exe --preview-japanese`，直接打开该设置页并试听。
2. 能听到短句后，开启主播日语播报并应用。用一条日语原文（如「初見です」）和一条已显示日译的中文或英文弹幕分别检查，两条应各朗读一次。回补、置顶和窗口重开保持静音。明确标为日语的全汉字弹幕（如「初見」）也能朗读。缺少语言标记且只有中日共用汉字时跳过，避免把中文当作日语。点「解释」可在该条弹幕旁阅读 Gemini 的日语问答。解释卡片始终静音。
3. 如果提示语音组件缺失，请完整解压客户端 ZIP，保留 EXE 旁的 `_internal` 文件夹。如果提示无法启动引擎，查看提示中的错误码和 Windows 安全中心的保护历史记录。如果提示临时目录不可用，检查该目录的写入权限和可用空间。
4. 如果提示音频输出不可用，请在 Windows 设置中确认默认扬声器或耳机，并在音量混合器中检查 MilkyDanmaku 的输出设备、静音和音量。
5. 如需报告问题，发试听按钮下的完整错误提示即可。还可从「打开配置目录 → userdata → app.log」找到同一时间的语音错误行。

## 资源来源与运行方式

模型采用 Kokoro-82M v1.0 的 int8 ONNX 版本。客户端只使用 `jf_alpha` 这一组原始音色向量。安装包中的模型和音色参数约 89 MiB，另有引擎、内嵌词典、Windows 运行库和许可声明。[Kokoro 模型卡](https://huggingface.co/hexgrad/Kokoro-82M) · [日语音色表](https://huggingface.co/hexgrad/Kokoro-82M/blob/main/VOICES.md#japanese)

Windows 引擎为 `rs-kokoro-ja` v0.1.0。引擎使用内嵌 UniDic 处理日语读音，通过 ONNX Runtime 在 CPU 上合成 24 kHz 单声道音频。主播窗口最多同时运行一个合成任务，每次使用两个推理线程；开始播放所需的时间会随句长与 CPU 性能变化。[引擎发行版](https://github.com/aon-co-jp/rs-kokoro-ja/releases/tag/v0.1.0) · [上游第三方声明](https://github.com/aon-co-jp/rs-kokoro-ja/blob/v0.1.0/NOTICE)

## 开发依赖与打包检查

开发者可执行 `python tools/prepare_japanese_voice.py` 准备源码运行所需的 `build/kokoro_voice/`。Windows 打包配置会从固定版本获取资源并核对 SHA-256，然后写入发布包的 `_internal/assets/kokoro_voice/`。主播使用成包时无需执行准备脚本。

Windows 验收覆盖两个入口。

1. `tools/check_bundled_voice.py` 核对包内模型和引擎，分别在普通路径和含空格、日文、emoji 的路径合成两条不同的日语句子，检查 24 kHz 非静音 PCM 与内容差异。
2. `tools/check_settings_voice.py` 在移除 Windows 恢复权限后启动发布版 EXE，通过真实设置页的试听按钮检查声音。有默认设备时等待 Qt 播放结束，无设备时检查固定试听生成的非静音音频。
