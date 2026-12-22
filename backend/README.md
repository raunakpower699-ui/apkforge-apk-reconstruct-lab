# Backend — APK Reconstruct Lab

FastAPI service plus worker pool that turns an uploaded APK into a reconstructed
project ZIP.

## Layout

```
app/
  main.py           app factory, error handlers, lifespan (DB + worker pool)
  config.py         every limit is an environment variable
  db.py             engine, sessions, schema bootstrap
  models.py         users, uploads, upload_parts, jobs, job_logs, artifacts, downloads
  security.py       Argon2id hashing, JWT access tokens, refresh-token hashing
  storage.py        streaming I/O, safe archive extraction, quota pre-flight
  services.py       upload assembly, job creation, counters
  worker.py         WorkerPool + `python -m app.worker`
  routers/          auth, uploads, jobs, health
  pipeline/
    axml.py         binary XML decoder
    arsc.py         resource table decoder
    dex.py          DEX decoder
    certs.py        v1 certificates + v2/v3 signing block detection
    apk.py          container inspection and staged extraction
    manifest.py     manifest -> structured analysis
    deps.py         dependency hints from bytecode
    toolchain.py    jadx / apktool / baksmali / gradle adapters
    project.py      reconstructed project writer
    report.py       report + ZIP packaging
    runner.py       the 18-stage job pipeline
migrations/         PostgreSQL DDL and schema version
tests/              parser tests and a full API integration test
```

## Run

```bash
pip install -r requirements-dev.txt
export DATA_ROOT=/tmp/arxlab DATABASE_URL=sqlite:////tmp/arxlab/arxlab.db JWT_SECRET=dev-secret-change-me
uvicorn app.main:app --reload
```

## Test

```bash
python -m pytest tests -q
```

`tests/data` holds real APK/DEX/AXML samples. Tests that need a missing sample are
skipped rather than passing silently.

## Worker modes

- Embedded (default): the pool runs inside the API process, `MAX_CONCURRENT_JOBS` threads.
- Separate: `python -m app.worker` against the same database and storage volume
  (`EMBEDDED_WORKER=0` in compose). Jobs are claimed with an atomic status update, so
  two workers never take the same job. A restart requeues anything left mid-flight.

## Optional decompilers

```bash
DECOMPILER_ENGINE=auto      # auto | jadx | apktool | none
JADX_PATH=/usr/local/bin/jadx
APKTOOL_PATH=/usr/local/bin/apktool
TOOL_TIMEOUT_SECONDS=1800
```

Missing tools are reported as `TOOL_MISSING` warnings, the job still completes at
`PARTIAL`, and the report says method bodies were not recovered.
