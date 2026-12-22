"""Parser tests against real compiled Android artefacts."""
from __future__ import annotations

import zipfile
from pathlib import Path

import pytest

from app.pipeline.apk import inspect_apk
from app.pipeline.arsc import parse_arsc
from app.pipeline.axml import parse_axml, parse_axml_file
from app.pipeline.certs import read_signing_info
from app.pipeline.dex import parse_dex, parse_dex_file
from app.pipeline.manifest import analyse_manifest


def test_axml_decodes_manifest_structure(axml_path: Path) -> None:
    doc = parse_axml_file(axml_path)
    assert doc.root is not None
    assert doc.root.tag == "manifest"
    assert doc.root.attr("package", None) == "org.t0t0.androguard.TC"
    assert doc.root.attr("versionName") == "1.0"
    assert doc.string_pool is not None and len(doc.string_pool.strings) > 5
    activity = doc.root.find("application").find("activity")
    assert activity.attr("name", None) == "TCActivity"


def test_axml_renders_readable_xml(axml_path: Path) -> None:
    xml = parse_axml_file(axml_path).to_xml()
    assert xml.startswith("<?xml")
    assert "<manifest" in xml and "</manifest>" in xml
    assert "android:name=\"android.intent.action.MAIN\"" in xml


def test_axml_rejects_garbage() -> None:
    from app.errors import LabError

    with pytest.raises(LabError):
        parse_axml(b"not a binary xml document")


def test_arsc_resolves_resource_names_and_values(apk_path: Path) -> None:
    with zipfile.ZipFile(apk_path) as zf:
        table = parse_arsc(zf.read("resources.arsc"))
        manifest = parse_axml(zf.read("AndroidManifest.xml"))
    assert table.packages
    label_attr = manifest.root.find("application").attr_obj("label")
    assert label_attr is not None
    assert table.resolve_name(label_attr.data) == "string/app_name"
    assert table.resolve_value(label_attr.data) == "HelloWorld"


def test_manifest_analysis(apk_path: Path) -> None:
    with zipfile.ZipFile(apk_path) as zf:
        doc = parse_axml(zf.read("AndroidManifest.xml"))
        table = parse_arsc(zf.read("resources.arsc"))
    analysis = analyse_manifest(doc, table)
    assert analysis.package == "de.rhab.helloworld"
    assert analysis.min_sdk == 21
    assert analysis.application_label == "HelloWorld"
    assert analysis.launcher_activities == ["de.rhab.helloworld.MainActivity"]
    assert any(c.kind == "activity" for c in analysis.components)
    assert analysis.to_dict()["package"] == "de.rhab.helloworld"


def test_dex_parses_classes_methods_fields(dex_path: Path) -> None:
    dex = parse_dex_file(dex_path)
    assert dex.version in {"035", "037", "038", "039"}
    assert dex.class_count >= 1
    cls = dex.classes[0]
    assert cls.binary_name == "FieldsTest"
    assert cls.superclass == "java.lang.Object"
    assert any(m.name == "<init>" for m in cls.methods)
    assert any(f.name == "afield" for f in cls.fields)
    assert dex.method_count >= 2


def test_dex_rejects_non_dex() -> None:
    from app.errors import LabError

    with pytest.raises(LabError):
        parse_dex(b"\x00" * 200)


def test_signing_information(apk_path: Path) -> None:
    info = read_signing_info(apk_path)
    assert "v1" in info.schemes
    assert info.signature_files
    assert info.certificates
    cert = info.certificates[0]
    assert len(cert.sha256_fingerprint) == 64
    assert cert.public_key_algorithm in {"RSA", "EC (secp256r1)", "EC (secp384r1)", "Ed25519"}


def test_archive_inspection(apk_path: Path) -> None:
    info = inspect_apk(apk_path)
    assert info.has_manifest and info.has_arsc
    assert info.dex_files == ["classes.dex"]
    assert info.entry_count > 10
    assert info.categories["resource"] > 0


def test_archive_rejects_non_apk(tmp_path: Path) -> None:
    from app.errors import LabError

    junk = tmp_path / "junk.apk"
    junk.write_bytes(b"not a zip at all")
    with pytest.raises(LabError):
        inspect_apk(junk)


def test_apk_with_native_and_assets(apk_with_native: Path) -> None:
    info = inspect_apk(apk_with_native)
    assert sorted(info.abis) == ["arm64-v8a", "armeabi-v7a"]
    assert len(info.native_libs) == 2
    assert info.assets_count == 1
