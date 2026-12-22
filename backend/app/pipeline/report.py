"""Reconstruction report and ZIP packaging."""
from __future__ import annotations

import hashlib
import json
import os
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from ..errors import ErrorCode, LabError

REPORT_VERSION = "1.0"
TOOL_NAME = "APK Reconstruct Lab"


def build_report(
    *,
    job_id: str,
    apk_path: Path,
    apk_sha256: str,
    archive: dict,
    manifest: dict,
    signing: dict,
    dex_summary: dict,
    stats: dict,
    tool_versions: dict,
    toolchain: dict,
    dependencies: list[dict],
    started_at: datetime,
    completed_at: datetime,
    rebuild_status: str,
    rebuild_detail: str,
    warnings: list[str],
    errors: list[dict],
    status: str,
) -> dict:
    duration = (completed_at - started_at).total_seconds()
    return {
        "report_version": REPORT_VERSION,
        "generator": TOOL_NAME,
        "job_id": job_id,
        "status": status,
        "apk": {
            "filename": apk_path.name,
            "size_bytes": apk_path.stat().st_size if apk_path.exists() else None,
            "sha256": apk_sha256,
            "entry_count": archive.get("entry_count"),
            "uncompressed_bytes": archive.get("uncompressed_bytes"),
        },
        "application": {
            "package_name": manifest.get("package"),
            "version_name": manifest.get("versionName"),
            "version_code": manifest.get("versionCode"),
            "min_sdk": manifest.get("minSdkVersion"),
            "target_sdk": manifest.get("targetSdkVersion"),
            "label": (manifest.get("application") or {}).get("label"),
        },
        "processing": {
            "started_at": started_at.isoformat(),
            "completed_at": completed_at.isoformat(),
            "duration_seconds": round(duration, 3),
        },
        "tool_versions": tool_versions,
        "toolchain": toolchain,
        "counts": {
            "dex_files": dex_summary.get("file_count", 0),
            "dex_classes": dex_summary.get("class_count", 0),
            "dex_methods": dex_summary.get("method_count", 0),
            "native_libraries": len(archive.get("native_libraries") or []),
            "abis": archive.get("abis") or [],
            "resource_files": stats.get("resource_files", 0),
            "value_resources": stats.get("value_resources", 0),
            "assets": stats.get("asset_files", 0),
            "recovered_source_files": stats.get("source_files", 0),
            "recovered_resource_files": stats.get("resource_files", 0),
            "decoded_binary_xml": stats.get("decoded_xml", 0),
            "total_generated_files": stats.get("total_files", 0),
        },
        "signing": signing,
        "dependencies": dependencies,
        "unrecoverable": stats.get("unrecoverable", []),
        "warnings": warnings,
        "errors": errors,
        "rebuild": {"status": rebuild_status, "detail": rebuild_detail},
        "disclaimer": (
            "Reconstructed Android Project. Files were recovered from the compiled APK; this is not the "
            "original developer source code and byte-for-byte identity with it is not guaranteed."
        ),
    }


def write_report(path: Path, report: dict) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(report, fh, indent=2, ensure_ascii=False)
        fh.write("\n")
    return path


def create_zip(source_dir: Path, dest_zip: Path, on_progress=None) -> tuple[int, str]:
    """Stream every file under source_dir into dest_zip; returns (bytes, sha256)."""
    dest_zip.parent.mkdir(parents=True, exist_ok=True)
    files: list[tuple[Path, str]] = []
    for dirpath, _dirs, filenames in os.walk(source_dir):
        for f in filenames:
            p = Path(dirpath) / f
            if p == dest_zip:
                continue
            files.append((p, p.relative_to(source_dir).as_posix()))
    files.sort(key=lambda item: item[1])
    tmp = dest_zip.with_suffix(dest_zip.suffix + ".part")
    hasher = hashlib.sha256()
    try:
        with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED, allowZip64=True, compresslevel=6) as zf:
            for index, (path, arcname) in enumerate(files, start=1):
                try:
                    zf.write(path, arcname)
                except OSError as exc:
                    raise LabError(ErrorCode.PACKAGING_FAILED, f"Could not add {arcname}: {exc}") from exc
                if on_progress is not None and index % 50 == 0:
                    on_progress(index, len(files), arcname)
        with open(tmp, "rb") as fh:
            while True:
                block = fh.read(1024 * 1024)
                if not block:
                    break
                hasher.update(block)
        os.replace(tmp, dest_zip)
    except Exception:
        if tmp.exists():
            tmp.unlink(missing_ok=True)
        raise
    return dest_zip.stat().st_size, hasher.hexdigest()


def now_utc() -> datetime:
    return datetime.now(timezone.utc)
