"""Prepare the pinned Windows x64 offline voice for PyInstaller or a source checkout."""

from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.request import urlopen
from zipfile import ZipFile

URL = "https://github.com/rosmarinus/jtalkdll/releases/download/v0.0.63/jtalkdllx64-0.0.63.zip"
SHA256 = "5a08ab0008016e7b2e1c9a133771c18a1e11a279068df3f8dd07729a73c54b8d"
VOICE_RUNTIME_DLLS = ("msvcp140.dll", "vcruntime140.dll", "vcruntime140_1.dll")
MEMBERS = (
    "bin/jsay.exe", "bin/jtalk.dll",
    "dic_utf_8/COPYING", "dic_utf_8/char.bin", "dic_utf_8/left-id.def",
    "dic_utf_8/matrix.bin", "dic_utf_8/pos-id.def", "dic_utf_8/rewrite.def",
    "dic_utf_8/right-id.def", "dic_utf_8/sys.dic", "dic_utf_8/unk.dic",
    "voice/mei/mei_normal.htsvoice", "voice/mei/COPYRIGHT.txt", "voice/mei/README.txt",
)


def _install(target: Path, content: bytes) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=target.parent, delete=False) as staging:
        staging.write(content)
    Path(staging.name).replace(target)


def prepare(root: Path) -> list[tuple[str, str]]:
    cache = root / "build" / "openjtalk-cache" / SHA256
    data = cache.read_bytes() if cache.is_file() else b""
    if sha256(data).hexdigest() != SHA256:
        with urlopen(URL, timeout=90) as response:
            data = response.read()
        if sha256(data).hexdigest() != SHA256:
            raise ValueError("Open JTalk distribution failed its SHA-256 check")
        _install(cache, data)

    output = root / "build" / "japanese_voice"
    files = []
    with ZipFile(BytesIO(data)) as archive:
        for name in MEMBERS:
            target = output / name
            _install(target, archive.read("open_jtalk/" + name))
            dest = Path("assets/japanese_voice") / Path(name).parent
            files.append((str(target), dest.as_posix()))
    return files


if __name__ == "__main__":
    prepare(Path(__file__).resolve().parents[1])
