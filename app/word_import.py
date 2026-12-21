"""Use the installed Microsoft Word to preserve pagination on import."""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile
from io import BytesIO

from providers import ReaderError


def to_pdf(data: bytes, suffix: str, temp_root: Path) -> bytes:
    if suffix == ".docx":
        try:
            with ZipFile(BytesIO(data)) as package:
                package.getinfo("word/document.xml")
                package.getinfo("[Content_Types].xml")
                if "word/vbaProject.bin" in package.namelist():
                    raise ReaderError("请在 Word 中另存为不含宏的 .docx，再导入。")
        except (BadZipFile, KeyError):
            raise ReaderError("无法读取此 Word 文档。若文件加密，请解锁后另存为 .docx。") from None
    elif not data.startswith(bytes.fromhex("d0cf11e0a1b11ae1")):
        raise ReaderError("请打开有效的 .doc 文档，或在 Word 中将其另存为 .docx。")

    return convert_word(data, suffix, temp_root, ".pdf")


def convert_word(data: bytes, suffix: str, temp_root: Path, output_suffix: str) -> bytes:
    temp_root = temp_root.resolve()
    if temp_root.drive.upper() != "D:":
        raise ReaderError("Word 转换临时目录必须位于 D 盘。")
    temp_root.mkdir(parents=True, exist_ok=True)
    powershell = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    script = Path(__file__).with_suffix(".ps1")
    with TemporaryDirectory(prefix="word-", dir=temp_root, ignore_cleanup_errors=True) as folder:
        scratch = Path(folder)
        original = scratch / ("source" + suffix)
        converted = scratch / ("converted" + output_suffix)
        original.write_bytes(data)
        env = dict(os.environ, TEMP=folder, TMP=folder, TMPDIR=folder)
        try:
            result = subprocess.run(
                [str(powershell), "-NoProfile", "-NonInteractive", "-File", str(script),
                 "-Source", str(original), "-OutputFile", str(converted)],
                cwd=scratch, env=env, capture_output=True, timeout=120,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except subprocess.TimeoutExpired:
            raise ReaderError("Word 转换超时。请检查文件是否需要密码或确认提示，也可以先在 Word 中另存为 PDF。") from None
        except OSError:
            raise ReaderError("无法启动 Word 转换组件。请先在 Word 中另存为 PDF，再导入。") from None
        if result.returncode == 3:
            raise ReaderError("此格式转换需要本机安装 Microsoft Word 桌面版。")
        if result.returncode or not converted.is_file():
            raise ReaderError("Word 无法转换此文档，请检查权限、密码或文件是否损坏。也可以先另存为 PDF。")
        if converted.stat().st_size > 200 * 1024**2:
            raise ReaderError("转换结果超过 200 MB，请将文档拆分后重试。")
        return converted.read_bytes()
