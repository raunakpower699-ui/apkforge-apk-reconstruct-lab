"""End-to-end API tests: auth, chunked resume, verification, job run, download."""
from __future__ import annotations

import hashlib
import os
import tempfile
import time
import zipfile
from pathlib import Path

import pytest

_TMP = Path(tempfile.mkdtemp(prefix="arxlab-test-"))
os.environ["DATA_ROOT"] = str(_TMP)
os.environ["DATABASE_URL"] = f"sqlite:///{_TMP}/test.db"
os.environ["JWT_SECRET"] = "integration-test-secret"
os.environ["DEFAULT_CHUNK_SIZE_BYTES"] = str(8192)
os.environ["MIN_CHUNK_SIZE_BYTES"] = str(1024)
os.environ["MAX_UPLOAD_SIZE_GB"] = "1"

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

DATA = Path(__file__).parent / "data"
CHUNK = 8192


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def _auth(client: TestClient, email: str = "tester@example.com", password: str = "correcthorse1") -> dict:
    r = client.post("/api/v1/auth/register", json={"email": email, "password": password})
    if r.status_code == 409:
        r = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert r.status_code in (200, 201), r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _apk() -> Path:
    path = DATA / "com.politedroid_4.apk"
    if not path.exists():
        pytest.skip("tests/data/com.politedroid_4.apk is not present")
    return path


def test_health_and_status(client: TestClient) -> None:
    health = client.get("/api/v1/health")
    assert health.status_code == 200
    assert health.json()["database"] == "ok"
    status = client.get("/api/v1/system/status")
    body = status.json()
    assert body["backend"] == "connected"
    assert body["storage"] in {"available", "low"}
    assert body["queue"] in {"idle", "processing"}
    assert body["max_upload_bytes"] > 0


def test_auth_flow(client: TestClient) -> None:
    email = "flow@example.com"
    r = client.post("/api/v1/auth/register", json={"email": email, "password": "anotherpass1"})
    assert r.status_code == 201
    tokens = r.json()
    assert tokens["token_type"] == "bearer"
    dup = client.post("/api/v1/auth/register", json={"email": email, "password": "anotherpass1"})
    assert dup.status_code == 409
    assert dup.json()["error"]["code"] == "EMAIL_ALREADY_REGISTERED"
    bad = client.post("/api/v1/auth/login", json={"email": email, "password": "wrong-password"})
    assert bad.status_code == 401
    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tokens['access_token']}"})
    assert me.status_code == 200 and me.json()["email"] == email
    refreshed = client.post("/api/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert refreshed.status_code == 200
    replay = client.post("/api/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert replay.status_code == 401, "refresh tokens must rotate"


def test_unauthenticated_access_is_denied(client: TestClient) -> None:
    assert client.get("/api/v1/jobs").status_code == 401
    assert client.post("/api/v1/uploads", json={"filename": "a.apk", "size": 10}).status_code == 401


def test_upload_rejects_oversized_declaration(client: TestClient) -> None:
    headers = _auth(client, "big@example.com")
    r = client.post("/api/v1/uploads", headers=headers,
                    json={"filename": "huge.apk", "size": 2 * 1024**3})
    assert r.status_code == 413
    assert r.json()["error"]["code"] == "UPLOAD_TOO_LARGE"


def test_chunked_upload_resume_and_verification(client: TestClient) -> None:
    headers = _auth(client, "chunks@example.com")
    blob = _apk().read_bytes()
    created = client.post("/api/v1/uploads", headers=headers, json={
        "filename": "sample.apk", "size": len(blob), "sha256": sha(blob), "chunk_size": CHUNK,
    })
    assert created.status_code == 201
    upload = created.json()
    total = upload["total_parts"]
    assert total >= 3

    parts = [blob[i * CHUNK:(i + 1) * CHUNK] for i in range(total)]

    # out-of-order upload: part 2 first, then 1 -- resume state must reflect it
    r2 = client.post(f"/api/v1/uploads/{upload['id']}/parts", headers=headers,
                     data={"part_number": "2", "sha256": sha(parts[1])},
                     files={"data": ("p2", parts[1], "application/octet-stream")})
    assert r2.status_code == 200
    detail = client.get(f"/api/v1/uploads/{upload['id']}", headers=headers).json()
    assert detail["received_part_numbers"] == [2]
    assert 1 in detail["missing_part_numbers"]
    assert 0 < detail["percent_complete"] < 100

    # completing early must fail with a machine-readable code
    early = client.post(f"/api/v1/uploads/{upload['id']}/complete", headers=headers, json={})
    assert early.status_code == 409
    assert early.json()["error"]["code"] == "UPLOAD_INCOMPLETE"

    # duplicate part is idempotent
    dup = client.post(f"/api/v1/uploads/{upload['id']}/parts", headers=headers,
                      data={"part_number": "2", "sha256": sha(parts[1])},
                      files={"data": ("p2", parts[1], "application/octet-stream")})
    assert dup.status_code == 200 and dup.json()["duplicate"] is True

    # a corrupted chunk is rejected and not stored
    bad = client.post(f"/api/v1/uploads/{upload['id']}/parts", headers=headers,
                      data={"part_number": "3", "sha256": sha(b"nope")},
                      files={"data": ("p3", parts[2], "application/octet-stream")})
    assert bad.status_code == 422
    assert bad.json()["error"]["code"] == "UPLOAD_PART_CHECKSUM_MISMATCH"

    # part number beyond the declared count is rejected
    beyond = client.post(f"/api/v1/uploads/{upload['id']}/parts", headers=headers,
                         data={"part_number": str(total + 5), "sha256": sha(parts[0])},
                         files={"data": ("px", parts[0], "application/octet-stream")})
    assert beyond.status_code == 422
    assert beyond.json()["error"]["code"] == "UPLOAD_INVALID_PART_NUMBER"

    for i in range(total):
        if i == 1:
            continue
        r = client.post(f"/api/v1/uploads/{upload['id']}/parts", headers=headers,
                        data={"part_number": str(i + 1), "sha256": sha(parts[i])},
                        files={"data": (f"p{i+1}", parts[i], "application/octet-stream")})
        assert r.status_code == 200, r.text

    done = client.post(f"/api/v1/uploads/{upload['id']}/complete", headers=headers,
                       json={"sha256": sha(blob), "create_job": True})
    assert done.status_code == 200, done.text
    assert done.json()["status"] == "COMPLETED"


def test_final_checksum_mismatch_fails_the_upload(client: TestClient) -> None:
    headers = _auth(client, "mismatch@example.com")
    blob = b"PK\x03\x04" + b"payload" * 2000
    upload = client.post("/api/v1/uploads", headers=headers, json={
        "filename": "bogus.apk", "size": len(blob), "chunk_size": CHUNK,
    }).json()
    for i in range(upload["total_parts"]):
        part = blob[i * CHUNK:(i + 1) * CHUNK]
        r = client.post(f"/api/v1/uploads/{upload['id']}/parts", headers=headers,
                        data={"part_number": str(i + 1), "sha256": sha(part)},
                        files={"data": (f"p{i+1}", part, "application/octet-stream")})
        assert r.status_code == 200
    r = client.post(f"/api/v1/uploads/{upload['id']}/complete", headers=headers,
                    json={"sha256": "0" * 64})
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "UPLOAD_FINAL_CHECKSUM_MISMATCH"
    detail = client.get(f"/api/v1/uploads/{upload['id']}", headers=headers).json()
    assert detail["status"] == "FAILED"


def test_job_pipeline_end_to_end(client: TestClient) -> None:
    headers = _auth(client, "pipeline@example.com")
    blob = _apk().read_bytes()
    upload = client.post("/api/v1/uploads", headers=headers, json={
        "filename": "politedroid.apk", "size": len(blob), "sha256": sha(blob), "chunk_size": CHUNK,
    }).json()
    for i in range(upload["total_parts"]):
        part = blob[i * CHUNK:(i + 1) * CHUNK]
        client.post(f"/api/v1/uploads/{upload['id']}/parts", headers=headers,
                    data={"part_number": str(i + 1), "sha256": sha(part)},
                    files={"data": (f"p{i+1}", part, "application/octet-stream")})
    assert client.post(f"/api/v1/uploads/{upload['id']}/complete", headers=headers,
                       json={"sha256": sha(blob)}).status_code == 200

    jobs = client.get("/api/v1/jobs", headers=headers).json()
    assert jobs, "a job should have been created by the completed upload"
    job_id = jobs[0]["id"]

    deadline = time.time() + 180
    while time.time() < deadline:
        status = client.get(f"/api/v1/jobs/{job_id}/status", headers=headers).json()
        if status["status"] in ("COMPLETED", "PARTIAL", "FAILED"):
            break
        time.sleep(0.2)
    final = client.get(f"/api/v1/jobs/{job_id}", headers=headers).json()
    assert final["status"] in ("COMPLETED", "PARTIAL"), final
    assert final["progress"] == 100
    assert final["package_name"] == "com.politedroid"
    assert final["rebuild_status"] in ("SUCCESS", "FAILED", "NOT_ATTEMPTED")

    logs = client.get(f"/api/v1/jobs/{job_id}/logs", headers=headers).json()
    assert len(logs) > 10
    assert any("VALIDATE_APK" in row["stage"] for row in logs)
    assert [row["seq"] for row in logs] == sorted(row["seq"] for row in logs)

    report = client.get(f"/api/v1/jobs/{job_id}/report", headers=headers)
    assert report.status_code == 200
    body = report.json()
    assert body["apk"]["sha256"] == sha(blob)
    assert body["counts"]["recovered_source_files"] > 0
    assert "Reconstructed Android Project" in body["disclaimer"]

    tree = client.get(f"/api/v1/jobs/{job_id}/tree", headers=headers).json()
    names = {e["name"] for e in tree}
    assert {"app", "analysis", "extracted", "resources", "README.md"} <= names

    summary = client.get(f"/api/v1/jobs/{job_id}/summary", headers=headers).json()
    assert summary["download_available"] is True
    assert summary["recovered_source_files"] > 0

    dl = client.get(f"/api/v1/jobs/{job_id}/download", headers=headers)
    assert dl.status_code == 200
    assert dl.headers["accept-ranges"] == "bytes"
    assert dl.headers["x-content-sha256"] == sha(dl.content)

    part = client.get(f"/api/v1/jobs/{job_id}/download", headers={**headers, "Range": "bytes=0-511"})
    assert part.status_code == 206
    assert len(part.content) == 512
    assert part.headers["content-range"].startswith("bytes 0-511/")

    tail = client.get(f"/api/v1/jobs/{job_id}/download", headers={**headers, "Range": "bytes=512-"})
    assert tail.status_code == 206
    assert len(tail.content) == len(dl.content) - 512

    out_of_range = client.get(f"/api/v1/jobs/{job_id}/download",
                             headers={**headers, "Range": "bytes=999999999-"})
    assert out_of_range.status_code == 416

    archive = Path(_TMP) / "download.zip"
    archive.write_bytes(dl.content)
    with zipfile.ZipFile(archive) as zf:
        inner = zf.namelist()
    assert "reconstruction-report.json" in inner
    assert "checksums.sha256" in inner
    assert any(n.startswith("app/src/main/java/") for n in inner)

    # isolation: another account cannot see or download this job
    other = _auth(client, "intruder@example.com")
    assert client.get(f"/api/v1/jobs/{job_id}", headers=other).status_code == 403
    assert client.get(f"/api/v1/jobs/{job_id}/download", headers=other).status_code == 403

    assert client.delete(f"/api/v1/jobs/{job_id}", headers=headers).status_code == 204
    assert client.get(f"/api/v1/jobs/{job_id}", headers=headers).status_code == 404
