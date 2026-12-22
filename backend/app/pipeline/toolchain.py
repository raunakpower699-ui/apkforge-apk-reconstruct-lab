"""External toolchain adapters: jadx, apktool, baksmali and Gradle validation.

Nothing here is hard-wired to one engine. Each adapter is resolved from the
environment (``JADX_PATH``, ``APKTOOL_PATH``, ``BAKSMALI_PATH``), falls back to
``PATH`` discovery, and degrades to an explicit ``TOOL_MISSING`` warning instead of
pretending work happened.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from ..config import settings


@dataclass
class ToolStatus:
    name: str
    configured: bool
    path: str | None
    available: bool
    version: str | None = None
    note: str | None = None

    def to_dict(self) -> dict:
        return self.__dict__


@dataclass
class ToolRun:
    tool: str
    ok: bool
    exit_code: int | None
    duration_s: float
    output_files: int = 0
    error_code: str | None = None
    message: str | None = None
    stdout_tail: str = ""
    stderr_tail: str = ""


@dataclass
class ToolchainReport:
    tools: list[ToolStatus] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"tools": [t.to_dict() for t in self.tools], "warnings": self.warnings}

    def version_map(self) -> dict[str, str]:
        return {t.name: (t.version or "unknown") for t in self.tools if t.available}


def _which(configured: str | None, binary: str) -> str | None:
    if configured:
        p = Path(configured)
        if p.exists() and os.access(p, os.X_OK):
            return str(p)
        if p.is_dir():
            candidate = p / binary
            if candidate.exists():
                return str(candidate)
    return shutil.which(binary)


def _version(path: str | None, args: list[str]) -> str | None:
    if not path:
        return None
    try:
        proc = subprocess.run(
            [path, *args], capture_output=True, timeout=30, text=True,
            env=_clean_env(), check=False,
        )
        blob = (proc.stdout or "") + (proc.stderr or "")
        first = next((ln.strip() for ln in blob.splitlines() if ln.strip()), None)
        return first[:120] if first else None
    except (OSError, subprocess.SubprocessError):
        return None


def _clean_env() -> dict[str, str]:
    env = {
        "PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"),
        "HOME": os.environ.get("HOME", "/tmp"),
        "LANG": "C.UTF-8",
        "LC_ALL": "C.UTF-8",
        "TMPDIR": os.environ.get("TMPDIR", "/tmp"),
    }
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        env["JAVA_HOME"] = java_home
    if not settings.worker_network_disabled:
        for key in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy"):
            if key in os.environ:
                env[key] = os.environ[key]
    return env


def detect_toolchain() -> ToolchainReport:
    report = ToolchainReport()
    jadx = _which(settings.jadx_path, "jadx")
    apktool = _which(settings.apktool_path, "apktool")
    baksmali = _which(settings.baksmali_path, "baksmali")
    gradle = shutil.which("gradle")
    java = shutil.which("java")

    for name, path, version_args in (
        ("jadx", jadx, ["--version"]),
        ("apktool", apktool, ["--version"]),
        ("baksmali", baksmali, ["--version"]),
        ("gradle", gradle, ["--version"]),
        ("java", java, ["-version"]),
    ):
        configured = bool(
            {"jadx": settings.jadx_path, "apktool": settings.apktool_path,
             "baksmali": settings.baksmali_path}.get(name)
        )
        available = path is not None
        version = _version(path, version_args) if available else None
        note = None
        if not available:
            note = (
                "Not installed on this host. Source-level reconstruction falls back to the "
                "internal DEX signature extractor."
            )
        report.tools.append(ToolStatus(name=name, configured=configured, path=path,
                                       available=available, version=version, note=note))
    if jadx is None:
        report.warnings.append("jadx not found: Java source bodies cannot be recovered, only signatures.")
    if apktool is None:
        report.warnings.append("apktool not found: resource decoding uses the internal AXML/ARSC decoder.")
    return report


def _count_files(root: Path, suffix: str | None = None) -> int:
    if not root.exists():
        return 0
    n = 0
    for _dirpath, _dirs, files in os.walk(root):
        for f in files:
            if suffix is None or f.endswith(suffix):
                n += 1
    return n


def _run(cmd: list[str], cwd: Path, timeout: int, log: Callable[[str], None], label: str) -> ToolRun:
    started = time.time()
    log(f"[INFO] {label}: {' '.join(cmd)}")
    try:
        proc = subprocess.run(
            cmd, cwd=str(cwd), capture_output=True, timeout=timeout, text=True,
            env=_clean_env(), check=False,
        )
    except subprocess.TimeoutExpired:
        return ToolRun(tool=label, ok=False, exit_code=None, duration_s=time.time() - started,
                       error_code="TOOL_TIMEOUT", message=f"{label} exceeded {timeout}s.")
    except OSError as exc:
        return ToolRun(tool=label, ok=False, exit_code=None, duration_s=time.time() - started,
                       error_code="TOOL_MISSING", message=f"{label} could not be started: {exc}")
    duration = time.time() - started
    stdout_tail = (proc.stdout or "")[-4000:]
    stderr_tail = (proc.stderr or "")[-4000:]
    ok = proc.returncode == 0
    if not ok:
        log(f"[ERROR] {label} exited {proc.returncode}")
    for line in (proc.stderr or "").splitlines()[-20:]:
        log(f"[WARN] {label}: {line}")
    return ToolRun(tool=label, ok=ok, exit_code=proc.returncode, duration_s=duration,
                   error_code=None if ok else "DECOMPILER_FAILED",
                   message=None if ok else f"{label} exited with code {proc.returncode}.",
                   stdout_tail=stdout_tail, stderr_tail=stderr_tail)


def run_jadx(apk: Path, out_dir: Path, log: Callable[[str], None], threads: int = 4) -> ToolRun:
    jadx = _which(settings.jadx_path, "jadx")
    if jadx is None:
        return ToolRun(tool="jadx", ok=False, exit_code=None, duration_s=0.0,
                       error_code="TOOL_MISSING", message="jadx is not installed on this host.")
    out_dir.mkdir(parents=True, exist_ok=True)
    cmd = [jadx, "--no-res", "--no-imports", "--threads-count", str(threads), "-d", str(out_dir), str(apk)]
    run = _run(cmd, apk.parent, settings.tool_timeout_seconds, log, "jadx")
    run.output_files = _count_files(out_dir, ".java")
    return run


def run_apktool(apk: Path, out_dir: Path, log: Callable[[str], None]) -> ToolRun:
    apktool = _which(settings.apktool_path, "apktool")
    if apktool is None:
        return ToolRun(tool="apktool", ok=False, exit_code=None, duration_s=0.0,
                       error_code="TOOL_MISSING", message="apktool is not installed on this host.")
    out_dir.mkdir(parents=True, exist_ok=True)
    cmd = [apktool, "d", "--force", "--no-src", "-o", str(out_dir), str(apk)]
    run = _run(cmd, apk.parent, settings.tool_timeout_seconds, log, "apktool")
    run.output_files = _count_files(out_dir)
    return run


def run_baksmali(apk: Path, out_dir: Path, log: Callable[[str], None]) -> ToolRun:
    baksmali = _which(settings.baksmali_path, "baksmali")
    if baksmali is None:
        return ToolRun(tool="baksmali", ok=False, exit_code=None, duration_s=0.0,
                       error_code="TOOL_MISSING", message="baksmali is not installed on this host.")
    out_dir.mkdir(parents=True, exist_ok=True)
    cmd = [baksmali, "d", str(apk), "-o", str(out_dir)]
    run = _run(cmd, apk.parent, settings.tool_timeout_seconds, log, "baksmali")
    run.output_files = _count_files(out_dir, ".smali")
    return run


def validate_build(project_dir: Path, log: Callable[[str], None]) -> tuple[str, str, ToolRun | None]:
    """Attempt a Gradle configuration check. Returns (status, detail, run).

    status is one of SUCCESS / FAILED / NOT_ATTEMPTED. A reconstruction that never
    reached a Gradle run must never be reported as a successful rebuild.
    """
    gradle = shutil.which("gradle")
    java = shutil.which("java")
    if gradle is None or java is None:
        missing = "gradle" if gradle is None else "java"
        log(f"[WARN] Rebuild validation skipped: {missing} is not installed.")
        return "NOT_ATTEMPTED", f"{missing} not installed on the processing host.", None
    run = _run([gradle, "--offline", "--no-daemon", "tasks"], project_dir,
               min(settings.tool_timeout_seconds, 900), log, "gradle")
    if run.ok:
        return "SUCCESS", "Gradle resolved the reconstructed project configuration.", run
    return "FAILED", run.message or "Gradle could not configure the reconstructed project.", run
