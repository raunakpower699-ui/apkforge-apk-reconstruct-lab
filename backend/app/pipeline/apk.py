"""APK container inspection and staged extraction."""
from __future__ import annotations

import zipfile
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from ..config import settings
from ..errors import ErrorCode, LabError
from .. import storage

NATIVE_ABIS = ("arm64-v8a", "armeabi-v7a", "armeabi", "x86", "x86_64", "mips", "mips64", "riscv64")

CATEGORY_PREFIXES = (
    ("dex", lambda n: n.startswith("classes") and n.endswith(".dex")),
    ("native", lambda n: n.startswith("lib/") and n.endswith(".so")),
    ("resource", lambda n: n.startswith("res/")),
    ("asset", lambda n: n.startswith("assets/")),
    ("signature", lambda n: n.upper().startswith("META-INF/")),
    ("kotlin_meta", lambda n: n.startswith("kotlin/")),
    ("arsc", lambda n: n == "resources.arsc"),
    ("manifest", lambda n: n == "AndroidManifest.xml"),
)


def categorise(name: str) -> str:
    for label, test in CATEGORY_PREFIXES:
        try:
            if test(name):
                return label
        except Exception:  # pragma: no cover
            continue
    return "other"


@dataclass
class Entry:
    name: str
    size: int
    compressed: int
    crc: int
    is_dir: bool
    category: str
    method: int = 0

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "size": self.size,
            "compressed_size": self.compressed,
            "crc32": f"{self.crc:08x}",
            "compression": "stored" if self.method == 0 else "deflated",
            "category": self.category,
        }


@dataclass
class ArchiveInfo:
    entry_count: int
    total_uncompressed: int
    total_compressed: int
    categories: dict[str, int] = field(default_factory=dict)
    dex_files: list[str] = field(default_factory=list)
    native_libs: list[str] = field(default_factory=list)
    abis: list[str] = field(default_factory=list)
    assets_count: int = 0
    res_count: int = 0
    has_manifest: bool = False
    has_arsc: bool = False
    entries: list[Entry] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def inspect_apk(path: Path, max_entries: int | None = None) -> ArchiveInfo:
    max_entries = max_entries or settings.max_apk_entries
    try:
        zf = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError) as exc:
        raise LabError(ErrorCode.INVALID_APK, "The file is not a readable ZIP/APK archive.") from exc
    info = ArchiveInfo(entry_count=0, total_uncompressed=0, total_compressed=0)
    cats: Counter[str] = Counter()
    with zf:
        infos = zf.infolist()
        info.entry_count = len(infos)
        if info.entry_count > max_entries:
            raise LabError(ErrorCode.INVALID_APK, f"Archive declares {info.entry_count} entries; limit is {max_entries}.")
        for zi in infos:
            category = categorise(zi.filename)
            entry = Entry(
                name=zi.filename,
                size=zi.file_size,
                compressed=zi.compress_size,
                crc=zi.CRC,
                is_dir=zi.is_dir(),
                category=category,
                method=zi.compress_type,
            )
            info.entries.append(entry)
            cats[category] += 1
            info.total_uncompressed += zi.file_size
            info.total_compressed += zi.compress_size
            if category == "dex":
                info.dex_files.append(zi.filename)
            elif category == "native":
                info.native_libs.append(zi.filename)
            elif category == "manifest":
                info.has_manifest = True
            elif category == "arsc":
                info.has_arsc = True
        info.categories = dict(cats)
        info.assets_count = cats.get("asset", 0)
        info.res_count = cats.get("resource", 0)
        abis = set()
        for lib in info.native_libs:
            parts = lib.split("/")
            if len(parts) > 2 and parts[1] in NATIVE_ABIS:
                abis.add(parts[1])
        info.abis = sorted(abis)
    if info.total_uncompressed > settings.max_uncompressed_bytes:
        raise LabError(
            ErrorCode.APK_TOO_LARGE,
            f"Archive expands to {info.total_uncompressed // (1024**3)} GB, above the configured limit.",
        )
    if not info.has_manifest:
        raise LabError(ErrorCode.MANIFEST_MISSING, "No AndroidManifest.xml at the archive root.")
    if not info.dex_files:
        info.warnings.append("No classes*.dex found: the APK may be a split/config APK or use an unusual layout.")
    return info


def verify_manifest_crc(path: Path) -> bool:
    """A cheap integrity probe: read and CRC-check the manifest only."""
    try:
        with zipfile.ZipFile(path) as zf:
            zf.read("AndroidManifest.xml")
        return True
    except (zipfile.BadZipFile, KeyError, OSError, zipfile.BadZipfile):
        return False


def extract_archive(apk: Path, dest: Path, *, on_entry=None) -> tuple[int, int]:
    return storage.extract_zip_streaming(
        apk,
        dest,
        max_entries=settings.max_apk_entries,
        max_bytes=settings.max_uncompressed_bytes,
        on_entry=on_entry,
    )


def copy_members(apk: Path, dest_root: Path, names: list[str], *, strip_prefix: str | None = None) -> list[Path]:
    """Stream specific members out of the archive into dest_root."""
    written: list[Path] = []
    with zipfile.ZipFile(apk) as zf:
        for name in names:
            try:
                info = zf.getinfo(name)
            except KeyError:
                continue
            target_name = name
            if strip_prefix and name.startswith(strip_prefix):
                target_name = name[len(strip_prefix):]
            target = storage.safe_join(dest_root, target_name)
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info) as src, open(target, "wb") as out:
                while True:
                    block = src.read(storage.BUFFER)
                    if not block:
                        break
                    out.write(block)
            written.append(target)
    return written


def find_abi_of(lib_path: str) -> str | None:
    parts = lib_path.split("/")
    if len(parts) > 2 and parts[0] == "lib":
        return parts[1]
    return None
