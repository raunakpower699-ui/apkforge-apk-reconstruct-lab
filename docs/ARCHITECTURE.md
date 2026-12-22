# Architecture

```
Android client ──HTTPS──▶ nginx ──▶ FastAPI ──▶ PostgreSQL
                                     │
                                     ├── worker pool (or `python -m app.worker`)
                                     │      └── 18-stage pipeline
                                     └── storage volume
                                            uploads/  jobs/{id}/{input,working,artifacts,output,logs}
                                            output/   temporary/
```

No step loads a whole file into memory. Upload parts are streamed to disk while
hashed; assembly concatenates part files through a 1 MB buffer; extraction copies
member by member; the ZIP is written member by member and hashed while it is read
back for verification.

## Request path

1. `POST /uploads` records the declaration and computes part geometry.
2. Each part is streamed to `uploads/{id}/parts/{n}.part`, hashed on the way, and
   rejected if length or SHA-256 disagree with the declaration.
3. `POST /complete` concatenates in part order, verifies the whole-file SHA-256,
   moves the result to `uploads/{id}/assembled.apk`, deletes the parts and queues a job.
4. The worker claims a QUEUED job by flipping its status inside a transaction, so
   concurrent workers cannot double-run it.

## Pipeline stages

Weights are fixed and add up to 100, so `progress` is a real function of completed
work.

| # | Stage | Weight | Job status |
| --- | --- | --- | --- |
| 1 | VALIDATE_APK | 2 | ANALYZING |
| 2 | CHECKSUM | 5 | ANALYZING |
| 3 | INSPECT_ARCHIVE | 3 | ANALYZING |
| 4 | EXTRACT | 16 | EXTRACTING |
| 5 | PARSE_MANIFEST | 4 | EXTRACTING |
| 6 | DECODE_RESOURCES | 12 | EXTRACTING |
| 7 | ANALYZE_DEX | 14 | ANALYZING |
| 8 | EXTRACT_ASSETS | 4 | EXTRACTING |
| 9 | EXTRACT_NATIVE | 4 | EXTRACTING |
| 10 | EXTRACT_CERTIFICATES | 3 | EXTRACTING |
| 11 | ANALYZE_METADATA | 3 | ANALYZING |
| 12 | DECOMPILE | 10 | DECOMPILING |
| 13 | RECONSTRUCT_PROJECT | 8 | RECONSTRUCTING |
| 14 | GENERATE_REPORT | 3 | RECONSTRUCTING |
| 15 | CHECKSUMS | 2 | RECONSTRUCTING |
| 16 | PACKAGE | 3 | PACKAGING |
| 17 | ZIP_CHECKSUM | 2 | PACKAGING |
| 18 | VALIDATE_BUILD | 2 | VALIDATING |

`EXTRACT` advances per archive entry, `ANALYZE_DEX` per parsed DEX, `PACKAGE` per
50 files. A stage with no measurable fraction reports `progress_determinate: false`
and the client shows "Processing…" instead of a number.

## Decoders

`axml.py` implements the `ResChunk` format: string pool (UTF-8 and UTF-16, both
length encodings), resource map, namespace and element chunks, typed attribute
values (references, strings, ints, booleans, dimensions, colours). Declared chunk
sizes are clamped to the buffer, which is what lets it read the malformed manifests
that exist in the wild.

`arsc.py` walks the resource table: global pool, packages, type specs, type chunks
(including sparse and 16-bit-offset variants), entries (simple and complex/bag) and
config qualifiers. It handles both the canonical layout (empty string at pool index
0, so index == type id) and the apktool variant (one-based).

`dex.py` reads the header, string/type/proto/field/method tables and every
`class_def` with its `class_data_item`, decoding ULEB128 deltas and MUTF-8 strings.
Method bodies are not interpreted — signatures and structure only.

`certs.py` reads `META-INF/*.RSA|DSA|EC` as PKCS#7 with `cryptography`, and locates
the APK Signing Block by walking back from the end-of-central-directory record.

## Reconstruction output

```
reconstructed-project/
  README.md                     what was and was not recovered
  reconstruction-report.json    machine-readable report
  checksums.sha256              SHA-256 of every generated file
  app/build.gradle              from the decoded manifest; dependencies as comments
  app/proguard-rules.pro        empty by necessity: rules do not survive packaging
  app/src/main/AndroidManifest.xml   decoded, references rewritten to @type/name
  app/src/main/java/…           declarations from DEX, or jadx output when available
  app/src/main/res/…            binary XML decoded, binaries copied as-is
  app/src/main/assets/…         carried across
  app/src/main/jniLibs/<abi>/…  native binaries, never converted to source
  extracted/dex/                original classes*.dex
  extracted/native/<abi>/       original .so files
  extracted/certificates/       signature blocks
  extracted/original-metadata/  resources.arsc, MANIFEST.MF, apk-info.json
  resources/…                   resources mirrored outside the Gradle source set
  analysis/                     manifest, components, permissions, dependencies,
                                signing, dex, archive, resources, toolchain
```

## Data model

`users`, `uploads`, `upload_parts`, `jobs`, `job_logs`, `artifacts`, `downloads`,
plus `refresh_tokens` for rotation. `jobs.summary_json` holds the report snapshot so
the result screen needs one request.

## Isolation and limits

- Each job owns `storage/jobs/{id}/` and nothing outside it. Member names are
  resolved inside that root; `..`, absolute paths and NUL bytes raise
  `ZIP_ESCAPE_ATTEMPT`. Symlink members are written as inert `.symlink.txt` notes.
- Before processing, required workspace is `apk_size × WORKSPACE_MULTIPLIER +
  TEMP_STORAGE_MIN_GB`. Not enough free space → `INSUFFICIENT_STORAGE`, job never starts.
- Every stage boundary checks elapsed time against `MAX_JOB_RUNTIME_MINUTES`.
- Analysis subprocesses get a stripped environment (no proxy, no network), a
  timeout, and no privileges beyond the job directory.

## Inferred sections

The brief stopped mid-sentence at section 39. Implemented by inference, and
documented here so nothing is silently invented:

- **39 Toolchain detection** — `detect_toolchain()` probes `jadx`, `apktool`,
  `baksmali`, `gradle`, `java`; results are exposed in `/health`, `/system/status`,
  `analysis/toolchain.json` and the report's `tool_versions`.
- **Retry semantics** — FAILED, CANCELLED and PARTIAL jobs may be retried; the
  attempt counter increments and the previous logs are kept.
- **Queue position** — `GET /jobs/{id}/status` reports how many queued jobs are
  ahead, so the client can show "waiting, position 2".
- **Tree endpoint** — `GET /jobs/{id}/tree` serves the file browser from the ZIP
  itself, so it reflects exactly what was packaged.
