"""Command shared by the live Windows client and its packaged speech check."""

from pathlib import Path


VOICE_ID = "jf_alpha"
SAMPLE_RATE = 24_000
PREVIEW_TEXT = "こんにちは。配信に来てくれて、ありがとうございます。"
REQUIRED_FILES = (
    "bin/kokoro-ja.exe",
    "bin/DirectML.dll",
    "model/kokoro-v1.0.int8.onnx",
    "model/voices-v1.0.bin",
)


def speech_command(voice_root: Path, text: str, output: Path) -> list[str]:
    # v0.1.0 scans argv for options, including the text value. A leading space
    # keeps a literal option in a chat (e.g. "--phonemes") from changing modes.
    if text.startswith("--"):
        text = " " + text
    return [
        str(voice_root / "bin/kokoro-ja.exe"),
        "--model-dir", str(voice_root / "model"),
        "--voice", VOICE_ID,
        "--threads", "2",
        "--out", str(output),
        "--text", text,
    ]
