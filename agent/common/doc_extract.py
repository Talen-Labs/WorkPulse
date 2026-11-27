"""Local-only document text & metadata extraction (never uploads original PPT/Word/Video files)."""
from pathlib import Path
import shutil
import subprocess
import xml.etree.ElementTree as ET
import zipfile

from .redaction import SENSITIVE_FILENAMES, redact_text

TEXT_EXTS = {
    ".md", ".txt", ".csv", ".tsv", ".json", ".jsonl", ".py", ".js", ".jsx", ".ts", ".tsx",
    ".html", ".css", ".swift", ".sh", ".ps1", ".yaml", ".yml", ".toml", ".xml", ".sql", ".svg",
}
DOC_EXTS = {".docx", ".xlsx", ".pptx", ".pdf"}
MEDIA_AND_ARCHIVE_EXTS = {
    ".mp4", ".mov", ".mkv", ".avi", ".mp3", ".wav", ".m4a",
    ".psd", ".ai", ".prproj", ".aep", ".fig",
    ".zip", ".7z", ".rar", ".tar", ".gz", ".dmg", ".pkg", ".exe", ".msi",
}
SKIP_DIRS = {
    ".git", ".svn", "node_modules", ".venv", "venv", "__pycache__", ".next",
    "DerivedData", "AppData", "Library", ".workpulse", "工作日志", "95 历史归档",
}

MAX_TEXT_UPLOAD = 6000


def is_trackable_file(path: Path) -> bool:
    if path.name in SENSITIVE_FILENAMES:
        return False
    if any(part in SKIP_DIRS or (part.startswith(".") and part not in {".", ".."}) for part in path.parts):
        return False
    ext = path.suffix.lower()
    return ext in (TEXT_EXTS | DOC_EXTS | MEDIA_AND_ARCHIVE_EXTS) or path.name in {"Dockerfile", "Makefile"}


def _extract_office_xml(path: Path) -> dict:
    suffix = path.suffix.lower()
    text_parts: list[str] = []
    meta: dict = {"extracted_ok": False}

    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        if suffix == ".pptx":
            selected = sorted(n for n in names if n.startswith("ppt/slides/slide") and n.endswith(".xml"))
            meta["slide_count"] = len(selected)
        elif suffix == ".docx":
            selected = sorted(
                n for n in names
                if (n == "word/document.xml" or n.startswith("word/header") or n.startswith("word/footer")) and n.endswith(".xml")
            )
        elif suffix == ".xlsx":
            selected = sorted(n for n in names if n.startswith("xl/worksheets/sheet") and n.endswith(".xml"))
            meta["sheet_count"] = len(selected)
        else:
            return meta

        if not selected or len(selected) > 200 or sum(archive.getinfo(n).file_size for n in selected) > 32 * 1024 * 1024:
            return meta

        shared: list[str] = []
        if suffix == ".xlsx" and "xl/sharedStrings.xml" in names:
            if archive.getinfo("xl/sharedStrings.xml").file_size <= 16 * 1024 * 1024:
                shared = ["".join(node.itertext()) for node in ET.fromstring(archive.read("xl/sharedStrings.xml"))]

        para_count = 0
        for name in selected:
            xml = ET.fromstring(archive.read(name))
            text_parts.append(f"[{Path(name).stem}]")
            if suffix == ".xlsx":
                for cell in xml.iter():
                    if cell.tag.rsplit("}", 1)[-1] != "c":
                        continue
                    parts = {n.tag.rsplit("}", 1)[-1]: n for n in cell}
                    val = parts["v"].text or "" if "v" in parts else ("".join(parts["is"].itertext()) if "is" in parts else "")
                    if cell.get("t") == "s" and val:
                        idx = int(val)
                        val = shared[idx] if 0 <= idx < len(shared) else val
                    if val:
                        text_parts.append(f"{cell.get('r', '?')}: {val}")
            else:
                for para in xml.iter():
                    if para.tag.rsplit("}", 1)[-1] == "p":
                        line = "".join(n.text or "" for n in para.iter() if n.tag.rsplit("}", 1)[-1] == "t")
                        if line.strip():
                            text_parts.append(line.strip())
                            para_count += 1
        if suffix == ".docx":
            meta["paragraph_count"] = para_count

    joined = redact_text("\n".join(text_parts))
    meta["text"] = joined[:MAX_TEXT_UPLOAD]
    meta["extracted_ok"] = bool(joined.strip())
    return meta


def inspect_file(path: Path) -> dict:
    """Return redacted text excerpt + metadata. Never returns raw binary file content."""
    stat = path.stat()
    ext = path.suffix.lower()
    info: dict = {
        "path": str(path),
        "name": path.name,
        "ext": ext,
        "size_bytes": stat.st_size,
        "mtime_ns": stat.st_mtime_ns,
        "is_media_or_archive": ext in MEDIA_AND_ARCHIVE_EXTS,
        "text": "",
        "extracted_ok": False,
    }
    if ext in MEDIA_AND_ARCHIVE_EXTS or path.name in SENSITIVE_FILENAMES:
        return info

    if ext in TEXT_EXTS or path.name in {"Dockerfile", "Makefile"}:
        if stat.st_size <= 512 * 1024:
            raw = path.read_bytes()
            if b"\x00" not in raw:
                text = raw.decode("utf-8", errors="replace")
                info["text"] = redact_text(text)[:MAX_TEXT_UPLOAD]
                info["extracted_ok"] = bool(info["text"].strip())
        return info

    if ext in {".docx", ".xlsx", ".pptx"} and stat.st_size <= 16 * 1024 * 1024:
        try:
            info.update(_extract_office_xml(path))
        except Exception as exc:
            info["extraction_error"] = str(exc)[:200]
        return info

    if ext == ".pdf" and stat.st_size <= 16 * 1024 * 1024 and shutil.which("pdftotext"):
        try:
            res = subprocess.run(["pdftotext", "-layout", "-enc", "UTF-8", str(path), "-"], capture_output=True, timeout=12)
            if res.returncode == 0:
                txt = redact_text(res.stdout.decode("utf-8", errors="replace"))
                info["text"] = txt[:MAX_TEXT_UPLOAD]
                info["extracted_ok"] = bool(info["text"].strip())
        except Exception as exc:
            info["extraction_error"] = str(exc)[:200]
    return info
