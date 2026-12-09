"""Check offline Japanese synthesis in a packaged x64 Windows client (no audio device)."""

import argparse
from array import array
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import wave

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.services.voice_workspace import synthesis_workspace
from prepare_japanese_voice import MEMBERS, VOICE_RUNTIME_DLLS


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("exe", type=Path)
    args = parser.parse_args()
    if not args.exe.is_file():
        raise FileNotFoundError(args.exe)
    internal = args.exe.resolve().parent / "_internal"
    voice = internal / "assets" / "japanese_voice"
    for name in VOICE_RUNTIME_DLLS:
        runtime = voice / "bin" / name
        if not runtime.is_file() or runtime.stat().st_size == 0:
            raise FileNotFoundError(f"Missing app-local speech runtime: {runtime}")
    for name in MEMBERS:
        if not (voice / name).is_file():
            raise FileNotFoundError(voice / name)
    env = os.environ.copy()
    env["PATH"] = os.pathsep.join((str(internal), str(internal / "PySide6"), env.get("PATH", "")))
    check_voice(voice, env)
    # Exercise a user-selected installation path outside common Windows code pages.
    import _winapi

    with TemporaryDirectory() as folder:
        alias = Path(folder) / ("配信者🎙-" + "preset-" * 20)
        _winapi.CreateJunction(str(voice), str(alias))
        try:
            check_voice(alias, env)
        finally:
            alias.rmdir()


def check_voice(voice: Path, env: dict[str, str]) -> None:
    with synthesis_workspace(voice) as (folder, binary):
        sample = "こんにちは。日本語の読み上げを確認しています。\n"
        (folder / "speech.txt").write_bytes(sample.encode("utf-8-sig"))
        subprocess.run(
            [str(binary), "-v", "mei_normal", "-f", "speech.txt", "-o", "speech.wav"],
            cwd=folder, env=env, timeout=30, check=True,
        )
        with wave.open(str(Path(folder) / "speech.wav"), "rb") as wav:
            rate, frames = wav.getframerate(), wav.getnframes()
            if wav.getcomptype() != "NONE" or wav.getsampwidth() != 2 or wav.getnchannels() != 1:
                raise ValueError("Expected signed 16-bit mono PCM")
            if not 8_000 <= rate <= 96_000 or not 0.5 <= frames / rate <= 20:
                raise ValueError(f"Unexpected sample rate or duration: {rate} Hz, {frames} frames")
            samples = array("h", wav.readframes(frames))
        if len(samples) != frames or sum(abs(s) > 128 for s in samples) < rate // 10:
            raise ValueError("Japanese synthesis produced silent, truncated or inaudibly quiet PCM")
        print(f"Bundled Open JTalk Mei generated {frames / rate:.2f}s of non-silent audio at {rate} Hz")


if __name__ == "__main__":
    main()
