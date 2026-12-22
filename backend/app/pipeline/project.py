"""Writes the reconstructed project tree.

Every file here is produced from artefacts actually present in the APK. Anything
that cannot be recovered is reported as unrecoverable instead of being invented.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from .apk import ArchiveInfo
from .arsc import ResourceTable
from .axml import parse_axml, is_binary_xml
from .dex import DexClass, DexFile, java_type
from .manifest import ManifestAnalysis

SOURCE_HEADER = (
    "// Reconstructed by APK Reconstruct Lab.\n"
    "// This file lists declarations recovered from bytecode. Method bodies are only\n"
    "// present when a decompiler engine (jadx/apktool) was available for the job.\n"
)


@dataclass
class ReconstructionStats:
    source_files: int = 0
    resource_files: int = 0
    value_resources: int = 0
    asset_files: int = 0
    native_files: int = 0
    decoded_xml: int = 0
    copied_binary_xml: int = 0
    classes_written: int = 0
    packages_written: int = 0
    unrecoverable: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    written_paths: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        d = {k: v for k, v in self.__dict__.items() if k != "written_paths"}
        d["total_files"] = len(self.written_paths)
        return d


class ProjectBuilder:
    def __init__(self, root: Path, apk: Path, archive: ArchiveInfo, manifest: ManifestAnalysis,
                 table: ResourceTable | None, dex_files: list[DexFile], signing: dict,
                 dependencies: list[dict], toolchain: dict, job_id: str,
                 log: Callable[[str], None]):
        self.root = root
        self.apk = apk
        self.archive = archive
        self.manifest = manifest
        self.table = table
        self.dex_files = dex_files
        self.signing = signing
        self.dependencies = dependencies
        self.toolchain = toolchain
        self.job_id = job_id
        self.log = log
        self.stats = ReconstructionStats()
        self.app_main = root / "app" / "src" / "main"

    # ------------------------------------------------------------------ helpers
    def _write(self, path: Path, text: str) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        self.stats.written_paths.append(str(path.relative_to(self.root)))
        return path

    def _write_json(self, path: Path, payload) -> Path:
        return self._write(path, json.dumps(payload, indent=2, ensure_ascii=False) + "\n")

    def _copy_member(self, zf: zipfile.ZipFile, name: str, dest: Path) -> bool:
        try:
            info = zf.getinfo(name)
        except KeyError:
            return False
        dest.parent.mkdir(parents=True, exist_ok=True)
        with zf.open(info) as src, open(dest, "wb") as out:
            while True:
                block = src.read(1024 * 1024)
                if not block:
                    break
                out.write(block)
        self.stats.written_paths.append(str(dest.relative_to(self.root)))
        return True

    # -------------------------------------------------------------------- build
    def build(self) -> ReconstructionStats:
        self.root.mkdir(parents=True, exist_ok=True)
        self.log("writing reconstructed project tree")
        self._write_manifest()
        self._write_gradle()
        self._write_sources()
        self._write_resources()
        self._write_values()
        self._write_native_and_assets()
        self._write_extracted()
        self._write_analysis()
        self._write_readme()
        return self.stats

    # ---------------------------------------------------------------- sections
    def _write_manifest(self) -> None:
        from .axml import AxmlDocument

        with zipfile.ZipFile(self.apk) as zf:
            blob = zf.read("AndroidManifest.xml")
        if is_binary_xml(blob):
            doc: AxmlDocument = parse_axml(blob)
            from .manifest import resolve_refs_in_document

            resolve_refs_in_document(doc, self.table)
            xml = doc.to_xml()
            self.stats.decoded_xml += 1
        else:
            xml = blob.decode("utf-8", "replace")
        self._write(self.app_main / "AndroidManifest.xml", xml)

    def _write_gradle(self) -> None:
        m = self.manifest
        min_sdk = m.min_sdk or 21
        target_sdk = m.target_sdk or max(min_sdk, 34)
        deps = []
        for dep in self.dependencies:
            coord = dep["coordinate"]
            if coord.startswith("unknown:"):
                deps.append(f"    // {dep['name']}: {dep['note']}")
            else:
                deps.append(f"    // {coord}  ({dep['name']}; version not recoverable)")
        deps_block = "\n".join(deps) if deps else "    // No third-party libraries detected in bytecode."
        build_gradle = f"""// Reconstructed build file. Values come from the decoded AndroidManifest.
// Dependency versions are NOT recoverable from an APK; every entry below is a
// detected reference that you must pin to a version yourself.
plugins {{
    id 'com.android.application'
}}

android {{
    namespace '{m.package}'
    compileSdk 34

    defaultConfig {{
        applicationId "{m.package}"
        minSdk {min_sdk}
        targetSdk {target_sdk}
        versionCode {m.version_code or 1}
        versionName "{m.version_name or '1.0'}"
    }}

    buildTypes {{
        release {{
            minifyEnabled false
            proguardFiles getDefaultProguardFile('proguard-android-optimize.txt'), 'proguard-rules.pro'
        }}
    }}

    compileOptions {{
        sourceCompatibility JavaVersion.VERSION_17
        targetCompatibility JavaVersion.VERSION_17
    }}
}}

dependencies {{
{deps_block}
}}
"""
        self._write(self.root / "app" / "build.gradle", build_gradle)
        self._write(
            self.root / "app" / "proguard-rules.pro",
            "# Reconstructed project: no original ProGuard/R8 rules survive in an APK.\n"
            "# Add keep rules as you re-enable shrinking.\n",
        )
        self._write(
            self.root / "settings.gradle",
            "pluginManagement {\n"
            "    repositories {\n"
            "        google()\n"
            "        mavenCentral()\n"
            "        gradlePluginPortal()\n"
            "    }\n"
            "}\n"
            "dependencyResolutionManagement {\n"
            "    repositories {\n"
            "        google()\n"
            "        mavenCentral()\n"
            "    }\n"
            "}\n"
            "rootProject.name = \"reconstructed-project\"\n"
            "include ':app'\n",
        )
        self._write(
            self.root / "gradle.properties",
            "android.useAndroidX=true\norg.gradle.jvmargs=-Xmx2048m\n",
        )
        self._write(
            self.root / "build.gradle",
            "// Root build file for the reconstructed project.\n"
            "buildscript {\n"
            "    repositories { google(); mavenCentral() }\n"
            "    dependencies { classpath 'com.android.tools.build:gradle:8.5.0' }\n"
            "}\n",
        )

    # ------------------------------------------------------------------ sources
    def _write_sources(self) -> None:
        java_root = self.app_main / "java"
        if not self.dex_files:
            self.stats.unrecoverable.append("Java/Kotlin source: no DEX container present in the APK.")
            java_root.mkdir(parents=True, exist_ok=True)
            self._write(
                java_root / "README.md",
                "# Source not recoverable\n\n"
                "The APK contains no `classes*.dex`, so no Java/Kotlin declarations can be recovered.\n",
            )
            return
        packages: set[str] = set()
        for dex in self.dex_files:
            for cls in dex.classes:
                if cls.descriptor.startswith("["):
                    continue
                path = self._class_path(cls)
                self._write(path, self._render_class(cls, dex))
                self.stats.source_files += 1
                self.stats.classes_written += 1
                packages.add(cls.package)
        self.stats.packages_written = len(packages)
        self.log(f"wrote {self.stats.source_files} reconstructed source files across {len(packages)} packages")

    def _class_path(self, cls: DexClass) -> Path:
        binary = cls.binary_name  # com.example.Foo$Bar
        parts = binary.split(".")
        simple = parts[-1].replace("$", "_")
        pkg = parts[:-1]
        return self.app_main / "java" / Path(*pkg) / f"{simple}.java"

    def _render_class(self, cls: DexClass, dex: DexFile) -> str:
        lines = [SOURCE_HEADER, f"// origin: {dex.path}", f"package {cls.package};" if cls.package else "", ""]
        if cls.source_file:
            lines.append(f"// original source file: {cls.source_file}")
        decl = f"{cls.modifiers} {cls.kind} {cls.simple_name.replace('$', '_')}"
        if cls.superclass and cls.superclass != "java.lang.Object":
            decl += f" extends {cls.superclass}"
        if cls.interfaces:
            decl += " implements " + ", ".join(cls.interfaces)
        lines.append(decl + " {")
        for f in cls.fields:
            mods = f.modifiers
            prefix = f"{mods} " if mods else ""
            lines.append(f"    {prefix}{f.type} {f.name};")
        if cls.fields:
            lines.append("")
        simple = cls.simple_name.replace("$", "_")
        for m in cls.methods:
            mods = m.modifiers
            prefix = f"{mods} " if mods else ""
            params = ", ".join(f"{java_type(p)} p{i}" for i, p in enumerate(m.parameters))
            if m.name == "<init>":
                lines.append(f"    {prefix}{simple}({params}) {{ }}")
                continue
            if m.name == "<clinit>":
                lines.append("    static { }")
                continue
            ret = java_type(m.return_type)
            if ret == "void":
                lines.append(f"    {prefix}void {m.name}({params}) {{ }}")
            else:
                lines.append(
                    f'    {prefix}{ret} {m.name}({params}) '
                    '{ throw new UnsupportedOperationException("Reconstructed declaration only"); }'
                )
        lines.append("}")
        lines.append("")
        return "\n".join(line for line in lines if line is not None)

    # ---------------------------------------------------------------- resources
    def _write_resources(self) -> None:
        res_root = self.app_main / "res"
        mirror_root = self.root / "resources"
        if not self.archive.res_count:
            self.stats.unrecoverable.append("Resource files: the APK has no res/ directory.")
            return
        with zipfile.ZipFile(self.apk) as zf:
            for entry in self.archive.entries:
                if entry.category != "resource" or entry.is_dir:
                    continue
                rel = entry.name[4:] if entry.name.startswith("res/") else entry.name
                dest = res_root / rel
                mirror = mirror_root / rel
                if entry.name.endswith(".xml"):
                    try:
                        blob = zf.read(entry.name)
                    except (KeyError, OSError):
                        self.stats.warnings.append(f"Could not read {entry.name}")
                        continue
                    if is_binary_xml(blob):
                        try:
                            doc = parse_axml(blob)
                            from .manifest import resolve_refs_in_document

                            resolve_refs_in_document(doc, self.table)
                            text = doc.to_xml()
                            self._write(dest, text)
                            self._write(mirror, text)
                            self.stats.decoded_xml += 1
                            self.stats.resource_files += 1
                            continue
                        except Exception as exc:
                            self.stats.warnings.append(f"{entry.name}: binary XML not decodable ({exc})")
                            self.stats.copied_binary_xml += 1
                    else:
                        self._write(dest, blob.decode("utf-8", "replace"))
                        self._write(mirror, blob.decode("utf-8", "replace"))
                        self.stats.resource_files += 1
                        continue
                if self._copy_member(zf, entry.name, dest):
                    mirror.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(dest, mirror)
                    self.stats.resource_files += 1
        if self.stats.copied_binary_xml:
            self.stats.warnings.append(
                f"{self.stats.copied_binary_xml} binary XML resources kept as original bytes (not decodable)."
            )

    def _write_values(self) -> None:
        if self.table is None:
            self.stats.unrecoverable.append("values/ resources: no resources.arsc table present.")
            return
        buckets: dict[str, list[tuple[str, str]]] = {
            "string": [], "color": [], "dimen": [], "bool": [], "integer": [],
        }
        styles: dict[str, list[tuple[str, str]]] = {}
        for pkg in self.table.packages:
            for entry in pkg.entries.values():
                value = entry.default_value
                if value is None:
                    continue
                if entry.type_name in buckets:
                    buckets[entry.type_name].append((entry.name, value))
                elif entry.type_name == "style":
                    items: list[tuple[str, str]] = []
                    for res_value in entry.values:
                        items.extend(res_value.children)
                    styles[entry.name] = items
        written = 0
        if buckets["string"]:
            body = "".join(
                f'    <string name="{_escape(n)}">{_escape(v)}</string>\n' for n, v in sorted(set(buckets["string"]))
            )
            self._write(self.app_main / "res" / "values" / "strings.xml",
                        '<?xml version="1.0" encoding="utf-8"?>\n<resources>\n' + body + "</resources>\n")
            written += len(buckets["string"])
        if buckets["color"]:
            body = "".join(
                f'    <color name="{_escape(n)}">{_escape(v)}</color>\n' for n, v in sorted(set(buckets["color"]))
            )
            self._write(self.app_main / "res" / "values" / "colors.xml",
                        '<?xml version="1.0" encoding="utf-8"?>\n<resources>\n' + body + "</resources>\n")
            written += len(buckets["color"])
        if buckets["dimen"]:
            body = "".join(
                f'    <dimen name="{_escape(n)}">{_escape(v)}</dimen>\n' for n, v in sorted(set(buckets["dimen"]))
            )
            self._write(self.app_main / "res" / "values" / "dimens.xml",
                        '<?xml version="1.0" encoding="utf-8"?>\n<resources>\n' + body + "</resources>\n")
            written += len(buckets["dimen"])
        misc = buckets["bool"] + buckets["integer"]
        if misc:
            body = ""
            for n, v in sorted(set(misc)):
                tag = "bool" if v in ("true", "false") else "integer"
                body += f'    <{tag} name="{_escape(n)}">{_escape(v)}</{tag}>\n'
            self._write(self.app_main / "res" / "values" / "values.xml",
                        '<?xml version="1.0" encoding="utf-8"?>\n<resources>\n' + body + "</resources>\n")
            written += len(misc)
        if styles:
            body = ""
            for name, items in sorted(styles.items()):
                parent = next((v for k, v in items if k.endswith("parent")), None)
                parent_attr = f' parent="{_escape(parent)}"' if parent else ""
                body += f'    <style name="{_escape(name)}"{parent_attr}>\n'
                for child_name, child_value in items:
                    if child_name.endswith("parent"):
                        continue
                    body += f'        <item name="{_escape(child_name)}">{_escape(child_value)}</item>\n'
                body += "    </style>\n"
            self._write(self.app_main / "res" / "values" / "styles.xml",
                        '<?xml version="1.0" encoding="utf-8"?>\n<resources>\n' + body + "</resources>\n")
            written += len(styles)
        self.stats.value_resources = written
        if not written:
            self.stats.unrecoverable.append("values/ resources: resource table has no recoverable simple values.")

    def _write_native_and_assets(self) -> None:
        with zipfile.ZipFile(self.apk) as zf:
            for entry in self.archive.entries:
                if entry.is_dir:
                    continue
                if entry.category == "native":
                    parts = entry.name.split("/")
                    abi = parts[1] if len(parts) > 2 else "unknown"
                    dest = self.app_main / "jniLibs" / abi / parts[-1]
                    if self._copy_member(zf, entry.name, dest):
                        self.stats.native_files += 1
                elif entry.category == "asset":
                    rel = entry.name[len("assets/"):] if entry.name.startswith("assets/") else entry.name
                    dest = self.app_main / "assets" / rel
                    if self._copy_member(zf, entry.name, dest):
                        self.stats.asset_files += 1
        if self.archive.native_libs:
            self.stats.unrecoverable.append(
                "Native C/C++ source: the APK ships prebuilt .so binaries only; machine code is not converted to source."
            )

    def _write_extracted(self) -> None:
        with zipfile.ZipFile(self.apk) as zf:
            for name in self.archive.dex_files:
                self._copy_member(zf, name, self.root / "extracted" / "dex" / Path(name).name)
            for name in self.archive.native_libs:
                parts = name.split("/")
                abi = parts[1] if len(parts) > 2 else "unknown"
                self._copy_member(zf, name, self.root / "extracted" / "native" / abi / parts[-1])
            for name in zf.namelist():
                upper = name.upper()
                if upper.startswith("META-INF/") and upper.endswith((".RSA", ".DSA", ".EC", ".SF", ".MF")):
                    self._copy_member(zf, name, self.root / "extracted" / "certificates" / Path(name).name)
            meta_dir = self.root / "extracted" / "original-metadata"
            for name in ("resources.arsc", "META-INF/MANIFEST.MF"):
                if name in zf.namelist():
                    self._copy_member(zf, name, meta_dir / Path(name).name)
        self._write_json(
            self.root / "extracted" / "original-metadata" / "apk-info.json",
            {
                "filename": self.apk.name,
                "size_bytes": self.apk.stat().st_size,
                "sha256": _sha256(self.apk),
                "entry_count": self.archive.entry_count,
                "uncompressed_bytes": self.archive.total_uncompressed,
                "abis": self.archive.abis,
                "dex_files": self.archive.dex_files,
                "job_id": self.job_id,
            },
        )

    def _write_analysis(self) -> None:
        analysis = self.root / "analysis"
        self._write_json(analysis / "manifest.json", self.manifest.to_dict())
        self._write_json(analysis / "components.json", self.manifest.components_dict())
        self._write_json(
            analysis / "permissions.json",
            {
                "requested": self.manifest.permissions,
                "declared": self.manifest.declared_permissions,
                "count": len(self.manifest.permissions),
                "dangerous": [p for p in self.manifest.permissions if p in DANGEROUS_PERMISSIONS],
            },
        )
        self._write_json(analysis / "dependencies.json", {"dependencies": self.dependencies})
        self._write_json(analysis / "signing.json", self.signing)
        self._write_json(analysis / "toolchain.json", self.toolchain)
        self._write_json(
            analysis / "archive.json",
            {
                "entry_count": self.archive.entry_count,
                "uncompressed_bytes": self.archive.total_uncompressed,
                "compressed_bytes": self.archive.total_compressed,
                "categories": self.archive.categories,
                "abis": self.archive.abis,
                "dex_files": self.archive.dex_files,
                "native_libraries": self.archive.native_libs,
                "entries": [e.to_dict() for e in self.archive.entries[:20000]],
            },
        )
        if self.table is not None:
            self._write_json(analysis / "resources.json", self.table.to_dict())
        self._write_json(
            analysis / "dex.json",
            {
                "files": [
                    {
                        "path": d.path,
                        "sha256": d.sha256,
                        "version": d.version,
                        "size": d.size,
                        "string_count": len(d.strings),
                        "class_count": d.class_count,
                        "method_count": d.method_count,
                        "field_count": d.field_count,
                        "packages": dict(sorted(d.packages().items(), key=lambda kv: -kv[1])[:200]),
                    }
                    for d in self.dex_files
                ]
            },
        )

    def _write_readme(self) -> None:
        m = self.manifest
        stats = self.stats
        deps = "\n".join(f"- `{d['coordinate']}` ({d['name']})" for d in self.dependencies[:40]) or "- none detected"
        unrecoverable = "\n".join(f"- {u}" for u in stats.unrecoverable) or "- none"
        readme = f"""# Reconstructed Android Project

**This is a reconstruction, not the original source code.**
It was recovered from the compiled APK `{self.apk.name}`. Method bodies are only
present where a decompiler engine was available; everything else is a declaration
recovered from DEX metadata.

## Package

| Field | Value |
| --- | --- |
| Package | `{m.package}` |
| Version | `{m.version_name or 'unknown'}` ({m.version_code if m.version_code is not None else 'unknown'}) |
| minSdk | {m.min_sdk if m.min_sdk is not None else 'unknown'} |
| targetSdk | {m.target_sdk if m.target_sdk is not None else 'unknown'} |
| Job | `{self.job_id}` |
| APK SHA-256 | `{_sha256(self.apk)}` |

## Contents

| Directory | What is in it |
| --- | --- |
| `app/src/main/java/` | {stats.source_files} reconstructed source files |
| `app/src/main/res/` | {stats.resource_files} resource files, {stats.value_resources} values |
| `app/src/main/assets/` | {stats.asset_files} asset files |
| `app/src/main/jniLibs/` | {stats.native_files} native libraries (binaries, not source) |
| `extracted/` | raw DEX, native binaries, certificates, original metadata |
| `resources/` | resource files mirrored outside the Gradle source set |
| `analysis/` | manifest, components, permissions, dependencies, DEX and signing JSON |

## Dependency hints

These libraries are referenced by the bytecode. Versions are not recoverable from
an APK, so they are listed as comments in `app/build.gradle`:

{deps}

## Not recoverable from the supplied APK artifact

{unrecoverable}

## Building

The reconstructed tree is laid out as a standard Gradle Android project. You will
need to pin dependency versions and restore any missing resources before it will
compile; a clean build is not guaranteed and is reported separately as the
rebuild status.
"""
        self._write(self.root / "README.md", readme)


DANGEROUS_PERMISSIONS = {
    "android.permission.READ_SMS", "android.permission.SEND_SMS", "android.permission.RECEIVE_SMS",
    "android.permission.READ_CONTACTS", "android.permission.WRITE_CONTACTS",
    "android.permission.ACCESS_FINE_LOCATION", "android.permission.ACCESS_COARSE_LOCATION",
    "android.permission.CAMERA", "android.permission.RECORD_AUDIO",
    "android.permission.READ_CALL_LOG", "android.permission.WRITE_CALL_LOG",
    "android.permission.CALL_PHONE", "android.permission.READ_PHONE_STATE",
    "android.permission.READ_EXTERNAL_STORAGE", "android.permission.WRITE_EXTERNAL_STORAGE",
    "android.permission.BODY_SENSORS", "android.permission.READ_CALENDAR",
    "android.permission.WRITE_CALENDAR", "android.permission.GET_ACCOUNTS",
}


def _escape(value: str) -> str:
    return (
        str(value)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            block = fh.read(1024 * 1024)
            if not block:
                break
            h.update(block)
    return h.hexdigest()


def write_checksums(root: Path) -> Path:
    """Write checksums.sha256 covering every generated file, excluding itself."""
    out = root / "checksums.sha256"
    rows: list[str] = []
    for dirpath, _dirs, files in os.walk(root):
        for f in sorted(files):
            p = Path(dirpath) / f
            if p == out:
                continue
            rel = p.relative_to(root).as_posix()
            rows.append(f"{_sha256(p)}  {rel}")
    with open(out, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(sorted(rows)) + "\n")
    return out
