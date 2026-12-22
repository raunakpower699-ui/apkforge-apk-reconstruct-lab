"""Shared test fixtures.

Real APK/DEX/AXML samples are taken from the androguard test corpus and are
committed under ``tests/data`` in a checkout; when they are absent the tests that
need them are skipped rather than silently passing.
"""
from __future__ import annotations

import os
import shutil
import zipfile
from pathlib import Path

import pytest

DATA = Path(__file__).parent / "data"


@pytest.fixture(scope="session")
def apk_path() -> Path:
    candidate = DATA / "hello-world.apk"
    if not candidate.exists():
        pytest.skip("tests/data/hello-world.apk is not present")
    return candidate


@pytest.fixture(scope="session")
def small_apk_path() -> Path:
    candidate = DATA / "com.politedroid_4.apk"
    if not candidate.exists():
        pytest.skip("tests/data/com.politedroid_4.apk is not present")
    return candidate


@pytest.fixture(scope="session")
def dex_path() -> Path:
    candidate = DATA / "FieldsTest.dex"
    if not candidate.exists():
        pytest.skip("tests/data/FieldsTest.dex is not present")
    return candidate


@pytest.fixture(scope="session")
def axml_path() -> Path:
    candidate = DATA / "AndroidManifest.xml"
    if not candidate.exists():
        pytest.skip("tests/data/AndroidManifest.xml is not present")
    return candidate


@pytest.fixture(scope="session")
def apk_with_native(tmp_path_factory, small_apk_path: Path) -> Path:
    """A real APK with an extra native library and asset injected."""
    target = tmp_path_factory.mktemp("apk") / "with-native.apk"
    with zipfile.ZipFile(small_apk_path) as src, zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as dst:
        for item in src.infolist():
            dst.writestr(item, src.read(item.filename))
        dst.writestr("lib/arm64-v8a/libsample.so", b"\x7fELF" + b"\x00" * 64)
        dst.writestr("lib/armeabi-v7a/libsample.so", b"\x7fELF" + b"\x00" * 32)
        dst.writestr("assets/config.json", b'{"environment": "test"}\n')
    return target


@pytest.fixture()
def data_root(tmp_path, monkeypatch) -> Path:
    root = tmp_path / "data"
    root.mkdir()
    monkeypatch.setenv("DATA_ROOT", str(root))
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{root}/test.db")
    monkeypatch.setenv("JWT_SECRET", "unit-test-secret")
    return root
