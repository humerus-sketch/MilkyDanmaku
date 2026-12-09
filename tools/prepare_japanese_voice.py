"""Stage verified, offline Kokoro Japanese speech assets for a source checkout or PyInstaller."""

from hashlib import sha256
from io import BytesIO
from pathlib import Path
from shutil import copyfileobj
from tempfile import NamedTemporaryFile
from urllib.request import urlopen
from zipfile import ZipFile, ZipInfo

CLI_RELEASE = "https://github.com/aon-co-jp/rs-kokoro-ja/releases/download/v0.1.0"
MODEL_RELEASE = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0"
DIRECTML_PACKAGE = "https://api.nuget.org/v3-flatcontainer/microsoft.ai.directml/1.15.4/microsoft.ai.directml.1.15.4.nupkg"

# These four libraries are supplied by the Windows x64 PySide6 wheel.
VOICE_RUNTIME_DLLS = ("msvcp140.dll", "msvcp140_1.dll", "vcruntime140.dll", "vcruntime140_1.dll")
VOICE_FILES = {
    "bin/kokoro-ja.exe": "68d47b05bf17bae8701745559efcf436ecca2d98787062d32851a211085d5d82",
    "bin/DirectML.dll": "9c9e6d822561c6c41b90e6994b3e8857cf1d66dbfb1e0c4c799c7c89b4e92da1",
    "model/kokoro-v1.0.int8.onnx": "6e742170d309016e5891a994e1ce1559c702a2ccd0075e67ef7157974f6406cb",
    "model/voices-v1.0.bin": "fdb533e7a2ac43d56cac206f4b34889cea2cf0c2a9cd9d3a0bea71e9c4c90c41",
}
JAPANESE_STYLE_SHA256 = "30cba93110ce2341aa96bd88ef5eaf7a13d7b7438237c7b5e7cbc1d110ff1ce2"


def _digest(file: Path) -> str:
    digest = sha256()
    with file.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _write(target: Path, source, expected: str) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=target.parent, delete=False) as staging:
        temp = Path(staging.name)
    try:
        with temp.open("wb") as stream:
            copyfileobj(source, stream, 1024 * 1024)
        if _digest(temp) != expected:
            raise ValueError(f"SHA-256 mismatch for {target.name}")
        temp.replace(target)
    finally:
        temp.unlink(missing_ok=True)


def _fetch(cache: Path, url: str, expected: str) -> Path:
    local = cache / expected
    if not local.is_file() or _digest(local) != expected:
        with urlopen(url, timeout=120) as remote:
            _write(local, remote, expected)
    return local


def prepare(root: Path) -> list[tuple[str, str]]:
    cache = root / "build" / "kokoro-cache"
    output = root / "build" / "kokoro_voice"
    cli = _fetch(cache, f"{CLI_RELEASE}/kokoro-ja-windows-x86_64.zip",
                 "38798f17489504490c382f62b3da6f80d753b534fda97ed110f968997bb2ba7b")
    model = _fetch(cache, f"{MODEL_RELEASE}/kokoro-v1.0.int8.onnx", VOICE_FILES["model/kokoro-v1.0.int8.onnx"])
    voices = _fetch(cache, f"{MODEL_RELEASE}/voices-v1.0.bin",
                   "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d")
    directml = _fetch(cache, DIRECTML_PACKAGE, "4e7cb7ddce8cf837a7a75dc029209b520ca0101470fcdf275c1f49736a3615b9")

    for archive, member, name in (
        (cli, "kokoro-ja.exe", "bin/kokoro-ja.exe"),
        (directml, "bin/x64-win/DirectML.dll", "bin/DirectML.dll"),
    ):
        with ZipFile(archive) as bundle, bundle.open(member) as stream:
            _write(output / name, stream, VOICE_FILES[name])

    name = "model/kokoro-v1.0.int8.onnx"
    with model.open("rb") as stream:
        _write(output / name, stream, VOICE_FILES[name])

    # The runtime takes an NPZ collection, but we ship only this one, unmodified style.
    with ZipFile(voices) as collection:
        style = collection.read("jf_alpha.npy")
    if sha256(style).hexdigest() != JAPANESE_STYLE_SHA256:
        raise ValueError("Unexpected Kokoro jf_alpha voice")
    single_voice = BytesIO()
    with ZipFile(single_voice, "w") as archive:
        entry = ZipInfo("jf_alpha.npy")  # Fixed 1980 timestamp and stored NPY payload.
        entry.create_system = 0
        entry.external_attr = 0o600 << 16
        archive.writestr(entry, style)
    single_voice.seek(0)
    name = "model/voices-v1.0.bin"
    _write(output / name, single_voice, VOICE_FILES[name])

    return [(str(output / name), (Path("assets/kokoro_voice") / name).parent.as_posix())
            for name in VOICE_FILES]


if __name__ == "__main__":
    prepare(Path(__file__).resolve().parents[1])
