# APK Reconstruct Lab

Analyze an APK, reconstruct the recoverable project structure, export a ZIP.

Two halves:

| Part | Stack | Status |
| --- | --- | --- |
| `backend/` | Python 3.12, FastAPI, SQLAlchemy, PostgreSQL/SQLite, worker pool | **Runs and is tested.** 20 tests pass; the full pipeline was exercised end to end on real APKs. |
| `android/` | Kotlin, Jetpack Compose, WorkManager, Room, Retrofit | **Complete source, not compiled here.** This sandbox has no JDK, Android SDK or Gradle, so the APK was never built. |

Read `docs/ANDROID.md` before you rely on the app: it states exactly what was verified and what was not.

## What it actually does

The pipeline is real, not a simulation. For every uploaded APK the backend:

1. Validates the container and CRC-checks `AndroidManifest.xml`.
2. Streams a SHA-256 over the whole file.
3. Walks the ZIP central directory and classifies every entry.
4. Extracts to an isolated job directory, rejecting traversal, absolute paths and symlinks.
5. Decodes the **binary** `AndroidManifest.xml` with a from-scratch AXML parser.
6. Decodes `resources.arsc` and resolves `@0x7f...` references back to `@string/app_name` and its value.
7. Parses every `classes*.dex`: classes, supertypes, interfaces, fields, method signatures.
8. Carries assets across and reports native ABIs.
9. Extracts v1 certificates (PKCS#7) and detects v2/v3 APK Signing Blocks.
10. Detects third-party libraries from bytecode references.
11. Runs `jadx`/`apktool` **if they are installed**; otherwise reconstructs declarations from DEX metadata.
12. Writes a Gradle-shaped project, an analysis set, a report and `checksums.sha256`.
13. Packages a ZIP, hashes it, and serves it with HTTP Range support.

Every stage writes a timestamped log line, and progress comes from work completed
(bytes hashed, entries extracted, files written) — never from a timer.

## Quick start (backend)

```bash
cd backend
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
export DATA_ROOT=/tmp/arxlab
export DATABASE_URL=sqlite:////tmp/arxlab/arxlab.db
export JWT_SECRET="$(python -c 'import secrets;print(secrets.token_urlsafe(48))')"
uvicorn app.main:app --reload
```

Open <http://127.0.0.1:8000/docs>. Register, create an upload, send the parts,
complete it, poll the job, download the ZIP.

Full container deployment (PostgreSQL, separate worker, nginx, TLS) is in
`docs/DEPLOYMENT.md`:

```bash
cp .env.example .env       # set JWT_SECRET and POSTGRES_PASSWORD
docker compose up -d --build
```

## Verified here

Run in this sandbox against real APKs from the androguard test corpus
(`hello-world.apk`, `app-prod-debug.apk`, `com.politedroid_4.apk`):

```
$ python -m pytest tests -q
20 passed
```

| Check | Result |
| --- | --- |
| AXML decode | manifest root, package, attributes, namespaces, UTF-8 and UTF-16 pools |
| ARSC decode | 1340 resources in `hello-world.apk`, `@string/app_name` resolved to `HelloWorld` |
| DEX decode | 2119 classes / 17143 methods from `classes.dex`; 2-dex APK handled |
| Certificates | v1 + v2 detected, RSA-2048 subject and SHA-256 fingerprint extracted |
| Chunked upload | out-of-order parts, duplicate part idempotent, bad chunk rejected 422 |
| Final verification | wrong whole-file SHA-256 marks the upload FAILED |
| Job run | 18 stages, real progress, PARTIAL when no decompiler is installed |
| Download | 200 / 206 with `Content-Range`, `416` out of range, SHA-256 matches |
| Isolation | other account gets 403; unauthenticated gets 401 |

Reconstruction output for `hello-world.apk`: 2119 source files, 432 resource
files, 678 value resources, 174 binary XML files decoded, 3013 files in the ZIP.

## Known limits (by design, not by omission)

- **Method bodies need a decompiler.** Without `jadx` or `apktool` the backend writes
  declaration-level stubs and reports the job as `PARTIAL`. It never invents bodies.
- **Native code stays binary.** `.so` files are extracted, never turned into C/C++.
- **Dependency versions are not recoverable.** `app/build.gradle` lists detected
  libraries as comments.
- **Rebuild is a separate state.** `NOT_ATTEMPTED` / `FAILED` / `SUCCESS` is reported
  independently of reconstruction success; a green reconstruction can still not compile.
- The uploaded APK is never installed or executed on the server.

## Repository layout

```
backend/        FastAPI app, pipeline, worker, tests
android/        Kotlin + Compose client (source only)
deploy/         nginx TLS reverse proxy config
docs/           API, architecture, deployment, legal, Android notes
docker-compose.yml
```

## Specification note

The supplied brief was truncated at 20 KB, mid-sentence inside section 39
("TOOLCHAIN DETECTION — At "). Everything up to section 38 is implemented as
written. For the missing tail I implemented the obvious continuations and
documented each one in `docs/ARCHITECTURE.md` § "Inferred sections".

## Legal

Use only on APKs you own or are authorised to analyze. Output is a *reconstruction*
recovered from a compiled artefact, not the original source. See `docs/LEGAL.md`.
