"""Verify the Windows release can synthesize both the preview and a different Japanese sentence offline."""

import argparse
from array import array
from hashlib import file_digest, sha256
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import wave

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.services.kokoro_voice import PREVIEW_TEXT, REQUIRED_FILES, SAMPLE_RATE, VOICE_ID, speech_command
from prepare_japanese_voice import VOICE_FILES, VOICE_RUNTIME_DLLS


def check_voice(voice: Path, text: str, output: Path) -> bytes:
    subprocess.run(speech_command(voice, text, output), cwd=voice / "bin", timeout=90, check=True)
    with wave.open(str(output), "rb") as wav:
        rate, count = wav.getframerate(), wav.getnframes()
        if (wav.getcomptype(), wav.getsampwidth(), wav.getnchannels(), rate) != ("NONE", 2, 1, SAMPLE_RATE):
            raise ValueError(f"Expected 16-bit mono Kokoro PCM at {SAMPLE_RATE} Hz")
        if not 0.5 <= count / rate <= 20:
            raise ValueError(f"Unexpected audio duration: {count / rate:.2f}s")
        pcm = wav.readframes(count)
    samples = array("h", pcm)
    if len(samples) != count or sum(abs(value) > 128 for value in samples) < rate // 10:
        raise ValueError("Japanese synthesis produced silent or truncated audio")
    print(f"Kokoro {VOICE_ID}: {count / rate:.2f}s of non-silent audio at {rate} Hz", flush=True)
    return sha256(pcm).digest()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("exe", type=Path)
    args = parser.parse_args()
    executable = args.exe.resolve(strict=True)
    voice = executable.parent / "_internal" / "assets" / "kokoro_voice"
    if not set(REQUIRED_FILES).issubset(VOICE_FILES):
        raise ValueError("The packaging manifest is missing a runtime voice resource")
    for name, digest in VOICE_FILES.items():
        with (voice / name).open("rb") as source:
            if file_digest(source, "sha256").hexdigest() != digest:
                raise ValueError(f"Unexpected packaged resource: {name}")
    dependencies = [Path("bin", name) for name in VOICE_RUNTIME_DLLS]
    for name in dependencies:
        if (voice / name).stat().st_size == 0:
            raise ValueError(f"Empty speech runtime: {name}")

    # Exercise a real Unicode install path, including both the child program and
    # the model, without directory junctions. Keep test files on the release volume.
    with TemporaryDirectory(dir=executable.parent.parent) as scratch:
        folder = Path(scratch)
        normal = check_voice(voice, PREVIEW_TEXT, folder / "preview.wav")
        installed = folder / "配信者 🎙" / "音声モデル"
        for name in [*VOICE_FILES, *dependencies]:
            target = installed / name
            target.parent.mkdir(parents=True, exist_ok=True)
            os.link(voice / name, target)
        other = check_voice(installed, "次の試合も応援しています！", folder / "新着コメント.wav")
        if normal == other:
            raise ValueError("Different Japanese sentences produced identical audio")


if __name__ == "__main__":
    main()
