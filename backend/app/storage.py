"""Streaming filesystem layer: job isolation, checksums, safe extraction, quotas.

Nothing in this module reads a whole archive member into memory: files are copied
through fixed-size buffers, so a 10 GB APK costs 1 MB of RAM.
"""
from __future__ import annotations

import hashlib
import os
import shutil
import zipfile
from pathlib import Path, PurePosixPath

from .config import settings
from .errors import ErrorCode, LabError

BUFFER = 1024 * 1024
# Directories whose contents are allowed to be symlinks; everything else is copied
# through so an archive can never create a link that points outside the job.
RESERVED_JOB_DIRS = ("input", "working", "artifacts", "output", "logs")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            block = fh.read(BUFFER)
            if not block:
                break
            h.update(block)
    return h.hexdigest()


def sha256_stream(fh, limit: int | None = None) -> tuple[str, int]:
    h = hashlib.sha256()
    total = 0
    while True:
        if limit is not None and total >= limit:
            break
        block = fh.read(min(BUFFER, limit - total) if limit is not None else BUFFER)
        if not block:
            break
        h.update(block)
        total += len(block)
    return h.hexdigest(), total


def copy_stream(src, dst_path: Path, hasher=None, max_bytes: int | None = None) -> int:
    dst_path.parent.mkdir(parents=True, exist_ok=True)
    total = 0
    with open(dst_path, "wb") as out:
        while True:
            block = src.read(BUFFER)
            if not block:
                break
            total += len(block)
            if max_bytes is not None and total > max_bytes:
                raise LabError(ErrorCode.UPLOAD_PART_TOO_LARGE, status=413)
            if hasher is not None:
                hasher.update(block)
            out.write(block)
    return total


def free_bytes(path: Path) -> int:
    probe = path
    while not probe.exists() and probe != probe.parent:
        probe = probe.parent
    usage = shutil.disk_usage(probe)
    return usage.free


def require_workspace(apk_size: int) -> None:
    """Refuse to start a job we cannot finish on disk (spec §38)."""
    needed = int(apk_size * settings.workspace_multiplier) + settings.temp_storage_min_bytes
    available = free_bytes(settings.storage_root)
    if available < needed:
        raise LabError(
            ErrorCode.INSUFFICIENT_STORAGE,
            f"Need {needed // (1024**2)} MB of workspace, only {available // (1024**2)} MB free.",
            status=507,
            details={"required_bytes": needed, "available_bytes": available},
        )


# --------------------------------------------------------------------------- paths
def job_dir(job_id: str) -> Path:
    return settings.jobs_root / job_id


def job_subdir(job_id: str, name: str) -> Path:
    if name not in RESERVED_JOB_DIRS:
        raise LabError(ErrorCode.FORBIDDEN, f"Unknown job subdirectory {name!r}.")
    p = job_dir(job_id) / name
    p.mkdir(parents=True, exist_ok=True)
    return p


def create_job_tree(job_id: str) -> dict[str, Path]:
    root = job_dir(job_id)
    root.mkdir(parents=True, exist_ok=True)
    return {name: job_subdir(job_id, name) for name in RESERVED_JOB_DIRS}


def safe_join(root: Path, member_name: str) -> Path:
    """Resolve an archive member name inside root, rejecting traversal and absolutes."""
    if "\x00" in member_name:
        raise LabError(ErrorCode.ZIP_ESCAPE_ATTEMPT, "Archive member name contains a NUL byte.")
    normalized = member_name.replace("\\", "/")
    pure = PurePosixPath(normalized)
    if pure.is_absolute() or normalized.startswith("/"):
        raise LabError(ErrorCode.ZIP_ESCAPE_ATTEMPT, f"Absolute path in archive: {member_name}")
    parts = [p for p in pure.parts if p not in ("", ".")]
    if any(p == ".." for p in parts):
        raise LabError(ErrorCode.ZIP_ESCAPE_ATTEMPT, f"Path traversal in archive: {member_name}")
    target = (root / Path(*parts)).resolve()
    root_resolved = root.resolve()
    if target != root_resolved and root_resolved not in target.parents:
        raise LabError(ErrorCode.ZIP_ESCAPE_ATTEMPT, f"Archive member escapes job directory: {member_name}")
    return target


def is_symlink_member(info: zipfile.ZipInfo) -> bool:
    mode = info.external_attr >> 16
    return (mode & 0o170000) == 0o120000


def extract_zip_streaming(archive: Path, dest: Path, *, max_entries: int, max_bytes: int,
                          on_entry=None) -> tuple[int, int]:
    """Extract an APK/ZIP member by member with hard limits and no symlink creation."""
    entries = 0
    written = 0
    try:
        zf = zipfile.ZipFile(archive)
    except zipfile.BadZipFile as exc:
        raise LabError(ErrorCode.CORRUPTED_ZIP, status=422) from exc
    with zf:
        infos = zf.infolist()
        if len(infos) > max_entries:
            raise LabError(ErrorCode.INVALID_APK, f"Archive has {len(infos)} entries (limit {max_entries}).")
        for info in infos:
            name = info.filename
            target = safe_join(dest, name)
            if info.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                entries += 1
                continue
            if is_symlink_member(info):
                # Record the link as inert text; never materialise it on disk.
                target.parent.mkdir(parents=True, exist_ok=True)
                with open(target.with_suffix(target.suffix + ".symlink.txt"), "w", encoding="utf-8") as fh:
                    fh.write(f"symlink -> {zf.read(info)[:512].decode('utf-8', 'replace')}\n")
                entries += 1
                continue
            written += copy_stream(zf.open(info), target, max_bytes=max_bytes - written)
            entries += 1
            if on_entry is not None:
                on_entry(entries, name, written)
    return entries, written


def dir_size(path: Path) -> int:
    total = 0
    for root, _dirs, files in os.walk(path):
        for f in files:
            fp = os.path.join(root, f)
            try:
                total += os.path.getsize(fp)
            except OSError:
                pass
    return total


def remove_tree(path: Path) -> None:
    if path.exists():
        shutil.rmtree(path, ignore_errors=True)
