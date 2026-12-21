"""Optional reproducible setup for the Windows x64 offline build. The reader never runs this."""
from __future__ import annotations

import argparse
import hashlib
import os
import shutil

import time
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / ".runtime-cache"
MT = "https://huggingface.co/tencent/Hy-MT2-1.8B-GGUF/resolve/6c541cd9ceb0f6ae60efb2c29fb597a498203db1/"
MODEL = "Hy-MT2-1.8B-Q6_K.gguf"
ASSETS = {
    MODEL: (MT + MODEL, "d98fe604dec1f28f58f80d7d560f7177e584d3b8e5835862687660e5ff97cb40"),
    "llama.zip": ("https://github.com/ggml-org/llama.cpp/releases/download/b10015/llama-b10015-bin-win-vulkan-x64.zip",
                  "e2b63eba0fb124e51c93159540e11a861236f3701636d417b92504209a315210"),
    "python.zip": ("https://www.python.org/ftp/python/3.13.14/python-3.13.14-embed-amd64.zip",
                   "90b4e5b9898b72d744650524bff92377c367f44bd5fbd09e3148656c080ad907"),
    "mupdf.whl": ("https://files.pythonhosted.org/packages/9b/26/6456d1f90d0099b0ad6b058c0ccc6bc779fd2a1f6c7e0875028b50426554/pymupdf-2.3-cp311-abi3-win_amd64.whl",
                  "d6c767516bfe00c9b36edbd6f699f8a49638a1504bfeb07b46e248de15513bec"),
    "LICENSE.txt": (MT + "LICENSE.txt", "a1d52d448f81c584a47c583e19dfab2d3851c7c84431b07baee093c1113ed114"),
}


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def fetch(name):
    url, expected = ASSETS[name]
    parent = ROOT / "models" if name in (MODEL, "LICENSE.txt") else CACHE
    parent.mkdir(exist_ok=True, parents=True)
    path = parent / name
    if path.is_file() and (not expected or digest(path) == expected):
        print("Already verified", name, flush=True)
        return path
    part = path.with_suffix(path.suffix + ".part")
    for attempt in range(5):
        try:
            n = part.stat().st_size if part.exists() else 0
            if not n or not expected or digest(part) != expected:
                headers = {"User-Agent": "Modu-local-reader/1.0"}
                if n:
                    headers["Range"] = f"bytes={n}-"
                print("Fetching", name, n, flush=True)
                with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=60) as r:
                    if r.status == 206 and not r.headers.get("Content-Range", "").startswith(f"bytes {n}-"):
                        raise OSError("Unexpected range")
                    if not r.url.startswith("https://"):
                        raise OSError("HTTPS required")
                    if r.status == 200:
                        n = 0
                    with part.open("ab" if n else "wb") as f:
                        report = time.monotonic()
                        while chunk := r.read(1024**2):
                            n += f.write(chunk)
                            if time.monotonic() - report > 15:
                                print(name, n // 1024**2, "MiB", flush=True)
                                report = time.monotonic()
            actual = digest(part)
            if expected and actual != expected:
                if name == MODEL and part.stat().st_size < 1474785120:
                    raise OSError("Incomplete download, will resume")
                raise ValueError(f"Unexpected digest for {name}: {actual}")
            if name == "LICENSE.txt" and "Apache License" not in part.read_text(encoding="utf-8"):
                raise ValueError("Wrong license file")
            os.replace(part, path)
            print("Saved", name, path.stat().st_size, actual, flush=True)
            return path
        except OSError as e:
            if attempt == 4:
                raise
            print("Retrying", name, str(e)[:160], flush=True)
            time.sleep(2 ** attempt)


def unpack(name):
    path = fetch(name)
    if name.endswith((".gguf", ".txt")):
        return
    folder = ROOT / ("engine" if name == "llama.zip" else "python")
    folder.mkdir(exist_ok=True)
    with zipfile.ZipFile(path) as z:
        for item in z.infolist():
            if item.is_dir():
                continue
            dest = Path(item.filename)
            if name == "llama.zip":
                dest = Path(dest.name)
                if dest.suffix.lower() == ".exe" and dest.name != "llama-server.exe":
                    continue
            target = (folder / dest).resolve()
            if not target.is_relative_to(folder.resolve()):
                raise ValueError("Unsafe path")
            target.parent.mkdir(exist_ok=True, parents=True)
            with z.open(item) as src, target.open("wb") as output:
                shutil.copyfileobj(src, output)
    if name == "python.zip":
        (folder / "python313._pth").write_text("python313.zip\n.\n../app\n", encoding="ascii")


def main():
    parser = argparse.ArgumentParser(description="Prepare the Windows x64 runtime for Modu.")
    parser.add_argument("mode", choices=("api", "offline", "pdf"), nargs="?", default="api")
    mode = parser.parse_args().mode
    if os.name != "nt" or ROOT.drive.upper() != "D:":
        parser.exit(1, "Extract the project to drive D: on Windows before running setup.\n")
    scratch = ROOT / "temp"
    scratch.mkdir(exist_ok=True)
    for key in ("TEMP", "TMP", "TMPDIR"):
        os.environ[key] = str(scratch)
    if mode == "pdf":
        unpack("mupdf.whl")
        return
    for asset in ("python.zip", "mupdf.whl"):
        unpack(asset)
    if mode == "offline":
        for asset in ("llama.zip", MODEL, "LICENSE.txt"):
            unpack(asset)
    print("Ready. Run the launcher in the project folder.")


if __name__ == "__main__":
    main()
