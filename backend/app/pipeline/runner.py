"""The processing pipeline: one real, resumable-from-scratch job run.

Stages, weights and status transitions follow the product specification. Progress
is derived from work actually completed (bytes hashed, entries extracted, files
written), never from a timer.
"""
from __future__ import annotations

import os
import shutil
import time
import zipfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from .. import storage
from ..config import settings
from ..db import session_scope
from ..errors import ErrorCode, LabError
from ..models import Artifact, Job, JobLog, JobStatus, Upload
from . import apk as apk_mod
from . import certs as certs_mod
from . import deps as deps_mod
from . import report as report_mod
from . import toolchain as toolchain_mod
from .arsc import parse_arsc
from .axml import is_binary_xml, parse_axml
from .dex import parse_dex
from .manifest import analyse_manifest, resolve_refs_in_document
from .project import ProjectBuilder, write_checksums

# (stage name, weight, job status while the stage runs)
STAGES: list[tuple[str, int, str]] = [
    ("VALIDATE_APK", 2, JobStatus.ANALYZING),
    ("CHECKSUM", 5, JobStatus.ANALYZING),
    ("INSPECT_ARCHIVE", 3, JobStatus.ANALYZING),
    ("EXTRACT", 16, JobStatus.EXTRACTING),
    ("PARSE_MANIFEST", 4, JobStatus.EXTRACTING),
    ("DECODE_RESOURCES", 12, JobStatus.EXTRACTING),
    ("ANALYZE_DEX", 14, JobStatus.ANALYZING),
    ("EXTRACT_ASSETS", 4, JobStatus.EXTRACTING),
    ("EXTRACT_NATIVE", 4, JobStatus.EXTRACTING),
    ("EXTRACT_CERTIFICATES", 3, JobStatus.EXTRACTING),
    ("ANALYZE_METADATA", 3, JobStatus.ANALYZING),
    ("DECOMPILE", 10, JobStatus.DECOMPILING),
    ("RECONSTRUCT_PROJECT", 8, JobStatus.RECONSTRUCTING),
    ("GENERATE_REPORT", 3, JobStatus.RECONSTRUCTING),
    ("CHECKSUMS", 2, JobStatus.RECONSTRUCTING),
    ("PACKAGE", 3, JobStatus.PACKAGING),
    ("ZIP_CHECKSUM", 2, JobStatus.PACKAGING),
    ("VALIDATE_BUILD", 2, JobStatus.VALIDATING),
]
TOTAL_WEIGHT = sum(w for _n, w, _s in STAGES)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


@dataclass
class RunState:
    job_id: str
    apk_path: Path
    dirs: dict[str, Path]
    stage_index: int = 0
    progress: int = 0
    warnings: list[str] = field(default_factory=list)
    errors: list[dict] = field(default_factory=list)


class Pipeline:
    def __init__(self, job_id: str):
        self.job_id = job_id
        self.state: RunState | None = None
        self._last_commit = 0.0
        self._log_seq = 0
        self._log_fh = None

    # ------------------------------------------------------------------ plumbing
    def _db(self, fn: Callable[[object], object]):
        with session_scope() as db:
            return fn(db)

    def _update(self, force: bool = False, **fields) -> None:
        now = time.time()
        if not force and now - self._last_commit < 0.4:
            return
        self._last_commit = now

        def apply(db):
            job = db.get(Job, self.job_id)
            if job is None:
                return None
            for k, v in fields.items():
                setattr(job, k, v)
            job.updated_at = utcnow()
            return None

        self._db(apply)

    def log(self, message: str, level: str = "INFO", stage: str | None = None) -> None:
        stamp = utcnow().isoformat(timespec="seconds").replace("+00:00", "Z")
        stage_name = stage or (STAGES[self.state.stage_index][0] if self.state else "")
        line = f"{stamp} [{level}] {message}"
        if self._log_fh is not None:
            self._log_fh.write(line + "\n")
            self._log_fh.flush()
        self._log_seq += 1
        seq = self._log_seq

        def apply(db):
            db.add(JobLog(job_id=self.job_id, seq=seq, level=level, stage=stage_name, message=message[:8000]))
            job = db.get(Job, self.job_id)
            if job is not None:
                if level == "WARN":
                    job.warnings_count = (job.warnings_count or 0) + 1
                elif level == "ERROR":
                    job.errors_count = (job.errors_count or 0) + 1
            return None

        try:
            self._db(apply)
        except Exception:  # pragma: no cover - logging must never kill a job
            pass
        if level == "WARN":
            self.state and self.state.warnings.append(message)
        if level == "ERROR":
            self.state and self.state.errors.append({"code": ErrorCode.INTERNAL_ERROR, "message": message})

    def _stage(self, index: int) -> None:
        assert self.state is not None
        self.state.stage_index = index
        name, _weight, status = STAGES[index]
        base = sum(w for _n, w, _s in STAGES[:index])
        self.state.progress = int(base * 100 / TOTAL_WEIGHT)
        self._update(force=True, stage=name, stage_index=index, stage_total=len(STAGES),
                     status=status, progress=self.state.progress, progress_determinate=True)
        self.log(f"stage {index + 1}/{len(STAGES)}: {name}")

    def _within(self, fraction: float, determinate: bool = True) -> None:
        assert self.state is not None
        index = self.state.stage_index
        weight = STAGES[index][1]
        base = sum(w for _n, w, _s in STAGES[:index])
        fraction = max(0.0, min(1.0, fraction))
        value = int((base + weight * fraction) * 100 / TOTAL_WEIGHT)
        if value != self.state.progress:
            self.state.progress = value
            self._update(progress=value, progress_determinate=determinate)

    def _check_runtime(self, started: datetime) -> None:
        if (utcnow() - started).total_seconds() > settings.max_job_runtime_seconds:
            raise LabError(ErrorCode.JOB_RUNTIME_EXCEEDED,
                           f"Job exceeded {settings.max_job_runtime_seconds // 60} minutes.", status=408)

    # ---------------------------------------------------------------------- run
    def run(self) -> None:
        with session_scope() as db:
            job = db.get(Job, self.job_id)
            if job is None:
                return
            upload = db.get(Upload, job.upload_id)
            if upload is None or not upload.stored_path:
                job.status = JobStatus.FAILED
                job.error_code = ErrorCode.UPLOAD_NOT_FOUND
                job.error_message = "The source upload is missing."
                job.completed_at = utcnow()
                return
            apk_path = Path(upload.stored_path)
            started_at = utcnow()
            job.status = JobStatus.ANALYZING
            job.started_at = started_at
            job.completed_at = None
            job.error_code = None
            job.error_message = None
            job.progress = 0
            job.attempts = (job.attempts or 0) + 1
            job.worker_id = f"{os.uname().nodename}:{os.getpid()}"

        dirs = storage.create_job_tree(self.job_id)
        self.state = RunState(job_id=self.job_id, apk_path=apk_path, dirs=dirs)
        log_path = dirs["logs"] / "job.log"
        self._log_fh = open(log_path, "a", encoding="utf-8")
        self.log(f"job {self.job_id} started; source {apk_path.name}")

        try:
            self._execute(started_at)
        except LabError as exc:
            self._fail(exc.code, exc.message)
        except Exception as exc:  # noqa: BLE001 - a worker crash must be reported, not hidden
            self.log(f"unhandled exception: {exc!r}", "ERROR")
            self._fail(ErrorCode.WORKER_CRASH, f"Processing failed unexpectedly: {exc}")
        finally:
            if self._log_fh is not None:
                self._log_fh.close()
                self._log_fh = None

    def _fail(self, code: str, message: str) -> None:
        def apply(db):
            job = db.get(Job, self.job_id)
            if job is None:
                return
            job.status = JobStatus.FAILED
            job.error_code = code
            job.error_message = message
            job.completed_at = utcnow()
            job.progress_determinate = True

        self._db(apply)
        self.log(f"{code}: {message}", "ERROR")

    # ------------------------------------------------------------------ stages
    def _execute(self, started_at: datetime) -> None:
        assert self.state is not None
        st = self.state
        apk_path = st.apk_path

        # 1 -- validate
        self._stage(0)
        if not apk_path.exists():
            raise LabError(ErrorCode.INVALID_APK, "The uploaded file no longer exists on disk.")
        if apk_path.stat().st_size == 0:
            raise LabError(ErrorCode.INVALID_APK, "The uploaded file is empty.")
        if apk_path.stat().st_size > settings.max_upload_size_bytes:
            raise LabError(ErrorCode.APK_TOO_LARGE, "The APK is larger than the configured limit.")
        storage.require_workspace(apk_path.stat().st_size)
        if not apk_mod.verify_manifest_crc(apk_path):
            raise LabError(ErrorCode.CORRUPTED_ZIP, "The manifest entry fails its CRC check; the archive is damaged.")
        self.log("APK container opened and AndroidManifest.xml CRC verified")

        # 2 -- whole-file checksum
        self._stage(1)
        sha256 = storage.sha256_file(apk_path)
        self._within(1.0)
        self._update(apk_sha256=sha256, apk_size=apk_path.stat().st_size)
        self.log(f"APK SHA-256 {sha256}")

        # 3 -- inspect
        self._stage(2)
        archive = apk_mod.inspect_apk(apk_path)
        for w in archive.warnings:
            self.log(w, "WARN")
        self.log(
            f"archive has {archive.entry_count} entries, {archive.total_uncompressed} bytes uncompressed, "
            f"categories {archive.categories}"
        )

        # 4 -- extract
        self._stage(3)
        extract_root = st.dirs["working"] / "apk"
        total_entries = max(1, archive.entry_count)

        def on_entry(count: int, name: str, written: int) -> None:
            self._within(min(1.0, count / total_entries))
            self._check_runtime(started_at)

        entries, written_bytes = apk_mod.extract_archive(apk_path, extract_root, on_entry=on_entry)
        self._within(1.0)
        self.log(f"extracted {entries} entries ({written_bytes} bytes) into the job working directory")

        # 5 -- manifest (structure)
        self._stage(4)
        manifest_path = extract_root / "AndroidManifest.xml"
        if not manifest_path.exists():
            raise LabError(ErrorCode.MANIFEST_MISSING, "AndroidManifest.xml was not extracted.")
        raw = manifest_path.read_bytes()
        if is_binary_xml(raw):
            doc = parse_axml(raw)
            self.log(f"binary manifest decoded: root <{doc.root.tag}>, {len(doc.string_pool.strings) if doc.string_pool else 0} strings")
        else:
            from .axml import parse_axml as _p  # plain-text manifest: wrap for uniform handling

            raise LabError(ErrorCode.MANIFEST_UNPARSEABLE,
                           "AndroidManifest.xml is not in compiled binary form; this is not a standard APK.")
        self._within(1.0)

        # 6 -- resources
        self._stage(5)
        table = None
        arsc_path = extract_root / "resources.arsc"
        if arsc_path.exists():
            try:
                table = parse_arsc(arsc_path.read_bytes())
                self.log(
                    f"resource table decoded: {len(table.packages)} package(s), "
                    f"{sum(p.entry_count for p in table.packages)} entries"
                )
            except LabError as exc:
                self.log(f"{exc.code}: {exc.message}", "WARN")
                table = None
        else:
            self.log("APK has no resources.arsc", "WARN")
        resolve_refs_in_document(doc, table)
        manifest = analyse_manifest(doc, table)
        self._within(0.7)
        self._update(force=True, package_name=manifest.package or None,
                     version_name=manifest.version_name, version_code=manifest.version_code)
        self.log(
            f"package {manifest.package} version {manifest.version_name} ({manifest.version_code}), "
            f"{len(manifest.components)} components, {len(manifest.permissions)} permissions"
        )
        for w in manifest.warnings:
            self.log(w, "WARN")

        # 7 -- dex
        self._stage(6)
        dex_files = []
        for name in archive.dex_files:
            dex_path = extract_root / name
            if not dex_path.exists():
                continue
            try:
                parsed = parse_dex(dex_path.read_bytes(), name)
                dex_files.append(parsed)
                self.log(f"{name}: {parsed.class_count} classes, {parsed.method_count} methods, "
                         f"{len(parsed.strings)} strings")
            except LabError as exc:
                self.log(f"{name}: {exc.message}", "WARN")
            self._within(len(dex_files) / max(1, len(archive.dex_files)))
        if not dex_files and archive.dex_files:
            self.log("no DEX file could be parsed", "WARN")

        # 8 -- assets
        self._stage(7)
        self.log(f"{archive.assets_count} asset entries will be carried into app/src/main/assets")
        self._within(1.0)

        # 9 -- native
        self._stage(8)
        self.log(f"{len(archive.native_libs)} native libraries across ABIs {archive.abis or ['none']}")
        self._within(1.0)

        # 10 -- certificates
        self._stage(9)
        signing = certs_mod.read_signing_info(apk_path)
        signing_dict = signing.to_dict()
        self.log(f"signing schemes {signing.schemes or ['none']}; {len(signing.certificates)} certificate(s)")
        for w in signing.warnings:
            self.log(w, "WARN")
        self._within(1.0)

        # 11 -- metadata / dependency hints
        self._stage(10)
        dependencies = deps_mod.detect_dependencies(dex_files)
        self.log(f"{len(dependencies)} third-party library references detected")
        self._within(1.0)

        # 12 -- external decompiler (optional, configurable)
        self._stage(11)
        toolchain = toolchain_mod.detect_toolchain()
        toolchain_dict = toolchain.to_dict()
        for w in toolchain.warnings:
            self.log(w, "WARN")
        decompiled_dir = st.dirs["working"] / "decompiled"
        engine = settings.decompiler_engine
        runs: list[dict] = []
        sources_recovered = 0
        if engine in ("auto", "jadx"):
            run = toolchain_mod.run_jadx(apk_path, decompiled_dir, lambda m: self.log(m))
            runs.append(run.__dict__)
            if run.ok:
                sources_recovered = run.output_files
                self.log(f"jadx recovered {run.output_files} Java files in {run.duration_s:.1f}s")
            elif run.error_code == "TOOL_MISSING":
                self.log("jadx not installed: falling back to signature-level reconstruction", "WARN")
        if sources_recovered == 0 and engine in ("auto", "apktool"):
            run = toolchain_mod.run_apktool(apk_path, st.dirs["working"] / "apktool", lambda m: self.log(m))
            runs.append(run.__dict__)
            if run.ok:
                sources_recovered = run.output_files
                self.log(f"apktool produced {run.output_files} files")
            elif run.error_code == "TOOL_MISSING":
                self.log("apktool not installed: resource decoding uses the internal decoder", "WARN")
        if sources_recovered == 0:
            self.log("no decompiler engine available: method bodies are not recoverable", "WARN")
        self._within(1.0)

        # 13-15 -- reconstruct project (sources, resources, build metadata)
        self._stage(12)
        project_root = st.dirs["working"] / "reconstructed-project"
        builder = ProjectBuilder(
            root=project_root,
            apk=apk_path,
            archive=archive,
            manifest=manifest,
            table=table,
            dex_files=dex_files,
            signing=signing_dict,
            dependencies=dependencies,
            toolchain=toolchain_dict,
            job_id=self.job_id,
            log=lambda m: self.log(m),
        )
        stats = builder.build()
        for w in stats.warnings:
            self.log(w, "WARN")
        self._within(0.9)
        if sources_recovered:
            self._overlay_decompiled_sources(project_root, decompiled_dir, sources_recovered)
            self.log(f"decompiled sources overlaid on the reconstructed tree ({sources_recovered} files)")
        self._within(1.0)

        # 16 -- report
        self._stage(13)
        rebuild_status, rebuild_detail, gradle_run = toolchain_mod.validate_build(project_root, lambda m: self.log(m))
        if gradle_run is not None:
            runs.append(gradle_run.__dict__)
        self._update(force=True, rebuild_status=rebuild_status)
        completed_at = utcnow()
        dex_summary = {
            "file_count": len(dex_files),
            "class_count": sum(d.class_count for d in dex_files),
            "method_count": sum(d.method_count for d in dex_files),
        }
        gaps = list(stats.unrecoverable)
        if sources_recovered == 0:
            gaps.append("Java/Kotlin method bodies: no decompiler engine was available on the processing host.")
        status = JobStatus.COMPLETED if not gaps and not stats.copied_binary_xml else JobStatus.PARTIAL
        report = report_mod.build_report(
            job_id=self.job_id,
            apk_path=apk_path,
            apk_sha256=sha256,
            archive={
                "entry_count": archive.entry_count,
                "uncompressed_bytes": archive.total_uncompressed,
                "native_libraries": archive.native_libs,
                "abis": archive.abis,
            },
            manifest=manifest.to_dict(),
            signing=signing_dict,
            dex_summary=dex_summary,
            stats=stats.to_dict(),
            tool_versions=toolchain.version_map(),
            toolchain={"detected": toolchain_dict, "runs": runs},
            dependencies=dependencies,
            started_at=started_at,
            completed_at=completed_at,
            rebuild_status=rebuild_status,
            rebuild_detail=rebuild_detail,
            warnings=list(st.warnings),
            errors=list(st.errors),
            status=status,
        )
        in_tree_report = project_root / "reconstruction-report.json"
        report_mod.write_report(in_tree_report, report)
        # Keep a copy outside the (later cleaned) working tree so /report survives.
        report_path = st.dirs["artifacts"] / "reconstruction-report.json"
        shutil.copyfile(in_tree_report, report_path)
        self._within(1.0)

        # 17 -- checksums
        self._stage(14)
        checksums_path = write_checksums(project_root)
        generated = sum(1 for _ in open(checksums_path, encoding="utf-8"))
        self.log(f"checksums.sha256 written for {generated} generated files")
        self._within(1.0)

        # 18-19 -- zip
        self._stage(15)
        zip_name = _zip_name(manifest.package, manifest.version_name)
        output_zip = settings.output_root / f"{self.job_id}-{zip_name}"
        total_files = max(1, len(stats.written_paths) + 2)

        def on_zip(index: int, total: int, name: str) -> None:
            self._within(min(1.0, index / max(1, total)))
            self._check_runtime(started_at)

        zip_size, zip_sha = report_mod.create_zip(project_root, output_zip, on_zip)
        self._within(1.0)
        self.log(f"ZIP written: {output_zip.name} ({zip_size} bytes)")

        # 20 -- zip checksum is computed inside create_zip; re-verify from disk
        self._stage(16)
        disk_sha = storage.sha256_file(output_zip)
        if disk_sha != zip_sha:
            raise LabError(ErrorCode.PACKAGING_FAILED, "ZIP checksum changed after packaging.")
        self.log(f"ZIP SHA-256 {zip_sha}")
        self._within(1.0)

        # 21 -- build validation already ran; finalise
        self._stage(17)
        self._within(1.0)
        self._finalise(
            status=status,
            zip_path=output_zip,
            zip_size=zip_size,
            zip_sha=zip_sha,
            report_path=report_path,
            summary=report,
            completed_at=completed_at,
            rebuild_status=rebuild_status,
        )
        if not settings.keep_working_dir:
            shutil.rmtree(st.dirs["working"], ignore_errors=True)
            self.log("working directory cleaned")

    def _overlay_decompiled_sources(self, project_root: Path, decompiled_dir: Path, count: int) -> None:
        target = project_root / "app" / "src" / "main" / "java"
        if not decompiled_dir.exists() or count == 0:
            return
        for dirpath, _dirs, files in os.walk(decompiled_dir):
            for f in files:
                if not f.endswith(".java"):
                    continue
                src = Path(dirpath) / f
                rel = src.relative_to(decompiled_dir)
                dest = target / rel
                if dest.exists():
                    dest.unlink()
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(src, dest)

    def _finalise(self, *, status: str, zip_path: Path, zip_size: int, zip_sha: str,
                  report_path: Path, summary: dict, completed_at: datetime, rebuild_status: str) -> None:
        import json

        def apply(db):
            job = db.get(Job, self.job_id)
            if job is None:
                return
            job.status = status
            job.progress = 100
            job.progress_determinate = True
            job.stage = "COMPLETED"
            job.output_zip_path = str(zip_path)
            job.output_zip_size = zip_size
            job.output_zip_sha256 = zip_sha
            job.output_zip_created_at = completed_at
            job.report_path = str(report_path)
            job.summary_json = json.dumps(summary)
            job.rebuild_status = rebuild_status
            job.completed_at = completed_at
            job.error_code = None
            job.error_message = None
            db.add(Artifact(job_id=self.job_id, path=str(zip_path), size=zip_size,
                            sha256=zip_sha, type="zip"))
            db.add(Artifact(job_id=self.job_id, path=str(report_path),
                            size=report_path.stat().st_size if report_path.exists() else 0,
                            type="report"))
            user_upload = db.get(Upload, job.upload_id)
            if user_upload is not None:
                user_upload.status = "COMPLETED"
            return None

        self._db(apply)
        self.log(f"job finished with status {status}")


def _zip_name(package: str | None, version: str | None) -> str:
    pkg = (package or "unknown-package").replace("/", "_")
    ver = (version or "unknown").replace("/", "_").replace(" ", "-")
    return f"{pkg}-{ver}-reconstructed.zip"


def run_job(job_id: str) -> None:
    Pipeline(job_id).run()
